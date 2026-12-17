"""Dataset endpoints.

A request names its dataset in one of three ways:

* `file`        - an upload. It is parsed once and kept under a random
                  `dataset_id`, returned in the /analyze response: the
                  parsed data in memory, the file itself on disk.
* `dataset_id`  - that id, for every follow-up (cleaning toggles, questions,
                  export). No re-upload; no re-parse either while the
                  parsed data is in memory. After a restart or an eviction
                  the stored file is read again. If the id has expired the
                  answer is 410 and the client sends the file again.
* `use_sample`  - one of the bundled demo datasets.

All heavy work runs in worker threads behind `concurrency.gate`, so one
visitor's large file never stalls anyone else's request.
"""

from __future__ import annotations

import json
import math
import re
from typing import Any, BinaryIO, Iterator

import numpy as np
import pandas as pd
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from starlette.concurrency import run_in_threadpool

from app.config import settings
from app.schemas.data import AnalyzeResponse, AskResponse, LimitsInfo, SampleInfo
from app.services import ai_service, cleaning, ingest, pipeline, rate_limiter
from app.services import data_analysis_service as das
from app.services.blob_store import BlobRecord
from app.services.concurrency import Busy, gate
from app.services.dataset_store import Entry, estimate_mb, store
from app.utils.security import client_identifier

router = APIRouter(prefix="/data", tags=["data"])

_EXPIRED = "That dataset is no longer held on the server. Please upload the file again."


def _parse_cleaning(raw: str | None) -> dict[str, bool]:
    if not raw:
        return {}
    try:
        return cleaning.normalize_options(json.loads(raw))
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="The cleaning options were not valid.") from None


def _check_upload(file: UploadFile | None, use_sample: bool, dataset_id: str | None) -> None:
    """Cheap checks done before a request is allowed to queue for a worker."""
    if use_sample or dataset_id:
        return
    if file is None or not file.filename:
        raise HTTPException(status_code=400, detail="Please upload a file or try the sample dataset.")
    if file.size is not None and file.size > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail=f"That file is larger than the {settings.MAX_UPLOAD_MB} MB limit.")


def _entry(raw: ingest.LoadResult, name: str, content_key: str) -> Entry:
    # x1.25: the cleaned copy shares every column it didn't rewrite.
    return Entry(name=name, content_key=content_key, raw=raw, size_mb=estimate_mb(raw.df) * 1.25)


def _reload(stored: BinaryIO, record: BlobRecord) -> Entry:
    """A dataset read back from its stored file - the same file, the same
    sheet, so the same data the visitor was looking at."""
    raw = ingest.load(stored, record.name, record.sheet)
    raw.meta["size_bytes"] = record.size_bytes
    return _entry(raw, record.name, record.content_key)


def _resolve(
    file: UploadFile | None,
    use_sample: bool,
    sample_id: str | None,
    dataset_id: str | None,
    options: dict[str, bool],
    sheet: str | None,
) -> tuple[pipeline.Prepared, str | None, str]:
    """(cleaned dataset, dataset id if cached, key identifying the data).
    Runs in a worker thread."""
    sheet = sheet or None
    try:
        if use_sample:
            sid = das.resolve_sample_id(sample_id)
            prepared = pipeline.prepare(pipeline.sample_load_result(sid), das.sample_label(sid), options, das.sample_date_column(sid))
            return prepared, None, f"sample:{sid}:{prepared.cleaning_key}"

        entry = None
        if dataset_id:
            entry = store.get(dataset_id) or store.recover(dataset_id, _reload)
            # Another sheet is a different dataset: the client uploads again.
            if entry is None or (sheet and sheet != entry.raw.meta.get("sheet")):
                raise HTTPException(status_code=410, detail=_EXPIRED)
        else:
            digest, size = ingest.file_digest(file.file)
            if size == 0:
                raise HTTPException(status_code=400, detail="That file is empty.")
            if size > settings.max_upload_bytes:
                raise HTTPException(status_code=413, detail=f"That file is larger than the {settings.MAX_UPLOAD_MB} MB limit.")
            raw = ingest.load(file.file, file.filename, sheet)
            raw.meta["size_bytes"] = size
            entry = _entry(raw, file.filename, f"{digest}:{raw.meta.get('sheet') or ''}")
            # Stored only now, once it has parsed: an unreadable file is
            # never kept.
            dataset_id = store.put(entry, file.file)

        key = cleaning.options_key(options)
        with entry.lock:  # two requests for the same dataset clean it once
            if entry.prepared_key != key:
                entry.prepared = pipeline.prepare(entry.raw, entry.name, options)
                entry.prepared_key = key
            prepared = entry.prepared
        return prepared, dataset_id, f"{entry.content_key}:{key}"
    except das.DatasetError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except MemoryError as exc:
        raise HTTPException(status_code=413, detail="That file is too large to analyse on this server.") from exc


async def _run(request: Request, fn, *args):
    try:
        return await gate.run(rate_limiter.hash_client(client_identifier(request)), fn, *args)
    except Busy as busy:
        raise HTTPException(status_code=busy.status_code, detail=busy.message, headers={"Retry-After": str(busy.retry_after)}) from None


def _json_default(value: Any) -> Any:
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return float(value)
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    raise TypeError(f"Not JSON serialisable: {type(value).__name__}")


def _finite(value: Any) -> Any:
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: _finite(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_finite(v) for v in value]
    return value


def _to_json(payload: dict[str, Any]) -> bytes:
    """Serialised in the worker thread: the payload carries the dataset's
    rows, and encoding it on the event loop would pause every other request."""
    try:
        text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False, default=_json_default)
    except ValueError:  # an infinity or NaN somewhere in the data
        text = json.dumps(_finite(payload), ensure_ascii=False, separators=(",", ":"), allow_nan=False, default=_json_default)
    return text.encode("utf-8")


@router.get("/samples", response_model=list[SampleInfo])
async def samples():
    """The bundled demo datasets shown in the landing page's Demos gallery."""
    return [
        {"id": sid, "title": spec["title"], "label": spec["label"], "blurb": spec["blurb"]}
        for sid, spec in das.SAMPLE_DATASETS.items()
    ]


@router.get("/limits", response_model=LimitsInfo)
async def limits():
    """What this server accepts, so the upload box can say so up front."""
    return {
        "max_upload_mb": settings.MAX_UPLOAD_MB,
        "max_rows": settings.MAX_ROWS,
        "max_dashboard_rows": settings.MAX_DASHBOARD_ROWS,
        "formats": [".csv", ".xlsx", ".xls"],
    }


@router.post("/analyze", response_model=AnalyzeResponse)
async def analyze(
    request: Request,
    file: UploadFile | None = File(None),
    use_sample: bool = Form(False),
    sample_id: str | None = Form(None),
    dataset_id: str | None = Form(None),
    cleaning_options: str | None = Form(None, alias="cleaning"),
    sheet: str | None = Form(None),
):
    _check_upload(file, use_sample, dataset_id)
    options = _parse_cleaning(cleaning_options)

    def work() -> bytes:
        prepared, token, _ = _resolve(file, use_sample, sample_id, dataset_id, options, sheet)
        result = pipeline.build_analysis(prepared)
        result["dataset_id"] = token
        return _to_json(result)

    return Response(content=await _run(request, work), media_type="application/json")


@router.post("/ask", response_model=AskResponse)
async def ask(
    request: Request,
    question: str = Form(...),
    file: UploadFile | None = File(None),
    use_sample: bool = Form(False),
    sample_id: str | None = Form(None),
    dataset_id: str | None = Form(None),
    cleaning_options: str | None = Form(None, alias="cleaning"),
    sheet: str | None = Form(None),
):
    question = question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")
    if len(question) > settings.AI_MAX_PROMPT_LENGTH:
        raise HTTPException(status_code=400, detail=f"Questions are limited to {settings.AI_MAX_PROMPT_LENGTH} characters.")
    _check_upload(file, use_sample, dataset_id)
    options = _parse_cleaning(cleaning_options)
    client_key = rate_limiter.hash_client(client_identifier(request))

    # Step 1, inside the analysis gate: load the dataset and compute the
    # numbers - the CPU- and memory-heavy part.
    def prepare() -> tuple[str, dict[str, Any] | None, dict[str, Any] | None, str | None]:
        prepared, token, data_key = _resolve(file, use_sample, sample_id, dataset_id, options, sheet)
        question_hash = rate_limiter.hash_question(data_key, question)
        cached = rate_limiter.get_cached_answer(question_hash)
        if cached is not None:
            return question_hash, cached, None, token
        # The cleaned frame is shared with other requests; work on a shallow
        # copy so nothing done while answering can leak back into it.
        return question_hash, None, ai_service.build(prepared.df.copy(deep=False), prepared.schema, question), token

    question_hash, cached, built, token = await _run(request, prepare)
    # A re-uploaded file has a new id; hand it back so the next request
    # can skip the upload.
    fresh_id = {"dataset_id": token} if token and token != dataset_id else {}
    if cached is not None:
        return {**cached, **fresh_id, "source": "cache"}

    # Step 2, outside the gate: the AI provider call is a network wait and
    # must not hold an analysis slot other visitors' uploads need.
    reservation = rate_limiter.reserve_hit(client_key)
    if reservation is None:
        raise HTTPException(
            status_code=429,
            detail=f"You've reached today's free question limit ({settings.AI_DAILY_LIMIT}/day). Try again tomorrow.",
        )
    try:
        result = await run_in_threadpool(ai_service.answer, built, question)
    except Exception:
        rate_limiter.release_hit(client_key, reservation)
        raise
    rate_limiter.cache_answer(question_hash, result)
    return {**result, **fresh_id, "source": "live" if settings.is_live_ai else "demo"}


@router.post("/forget")
async def forget(dataset_id: str = Form(..., max_length=200)) -> dict[str, bool]:
    """Deletes an uploaded dataset now - the parsed copy in memory and the
    file on disk - instead of waiting for it to expire. A POST with the id in
    the body, like every other endpoint: the id is a bearer secret and must
    not appear in a URL, where access logs would record it.

    Answers the same whether or not the id existed, so it can't be used to
    test ids."""
    await run_in_threadpool(store.delete, dataset_id)
    return {"deleted": True}


def _csv_chunks(df: pd.DataFrame, chunk_rows: int = 20_000) -> Iterator[bytes]:
    date_cols = [c for c in df.columns if pd.api.types.is_datetime64_any_dtype(df[c])]
    formats = {}
    for col in date_cols:
        valid = df[col].dropna()
        formats[col] = "%Y-%m-%d %H:%M:%S" if (valid != valid.dt.normalize()).any() else "%Y-%m-%d"
    yield b"\xef\xbb\xbf"  # BOM, so Excel opens the UTF-8 file correctly
    for start in range(0, max(len(df), 1), chunk_rows):
        chunk = df.iloc[start : start + chunk_rows].copy()
        for col in date_cols:
            chunk[col] = chunk[col].dt.strftime(formats[col])
        yield chunk.to_csv(index=False, header=start == 0).encode("utf-8")


@router.post("/export")
async def export_cleaned(
    request: Request,
    file: UploadFile | None = File(None),
    use_sample: bool = Form(False),
    sample_id: str | None = Form(None),
    dataset_id: str | None = Form(None),
    cleaning_options: str | None = Form(None, alias="cleaning"),
    sheet: str | None = Form(None),
):
    """The full cleaned dataset as CSV - every row, not the dashboard sample."""
    _check_upload(file, use_sample, dataset_id)
    options = _parse_cleaning(cleaning_options)
    prepared, token, _ = await _run(request, _resolve, file, use_sample, sample_id, dataset_id, options, sheet)
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", prepared.name.rsplit(".", 1)[0]).strip("_") or "dataset"
    headers = {"Content-Disposition": f'attachment; filename="{stem}-cleaned.csv"'}
    if token and token != dataset_id:
        headers["X-Dataset-Id"] = token
    return StreamingResponse(_csv_chunks(prepared.df), media_type="text/csv; charset=utf-8", headers=headers)
