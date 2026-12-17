"""Dataset endpoints. How a request names its dataset (an upload, a
`dataset_id` or a bundled sample) is in `app/api/dataset_request.py`.

All heavy work runs in worker threads behind `concurrency.gate`, so one
visitor's large file never stalls anyone else's request.
"""

from __future__ import annotations

import json
import math
import re
from typing import Any, Iterator

import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from starlette.concurrency import run_in_threadpool

from app.api.dataset_request import DatasetRequest, client_key, dataset_request, run_gated, validated_question
from app.config import settings
from app.schemas.data import AnalyzeResponse, AskResponse, LimitsInfo, SampleInfo
from app.services import ai_service, pipeline, rate_limiter
from app.services import data_analysis_service as das
from app.services.dataset_store import store

router = APIRouter(prefix="/data", tags=["data"])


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
async def analyze(request: Request, req: DatasetRequest = Depends(dataset_request)):
    req.validate()

    def work() -> bytes:
        prepared, token, _ = req.resolve()
        result = pipeline.build_analysis(prepared)
        result["dataset_id"] = token
        return _to_json(result)

    return Response(content=await run_gated(request, work), media_type="application/json")


@router.post("/ask", response_model=AskResponse)
async def ask(request: Request, question: str = Form(...), req: DatasetRequest = Depends(dataset_request)):
    question = validated_question(question)
    req.validate()
    client = client_key(request)

    # Step 1, inside the analysis gate: load the dataset and compute the
    # numbers - the CPU- and memory-heavy part.
    def prepare() -> tuple[str, dict[str, Any] | None, dict[str, Any] | None, str | None]:
        prepared, token, data_key = req.resolve()
        question_hash = rate_limiter.hash_question(data_key, question)
        cached = rate_limiter.get_cached_answer(question_hash)
        if cached is not None:
            return question_hash, cached, None, token
        # The cleaned frame is shared with other requests; work on a shallow
        # copy so nothing done while answering can leak back into it.
        return question_hash, None, ai_service.build(prepared.df.copy(deep=False), prepared.schema, question), token

    question_hash, cached, built, token = await run_gated(request, prepare)
    fresh = req.fresh_id(token)
    fresh_id = {"dataset_id": fresh} if fresh else {}
    if cached is not None:
        return {**cached, **fresh_id, "source": "cache"}

    # Step 2, outside the gate: the AI provider call is a network wait and
    # must not hold an analysis slot other visitors' uploads need.
    reservation = rate_limiter.reserve_hit(client)
    if reservation is None:
        raise HTTPException(
            status_code=429,
            detail=f"You've reached today's free question limit ({settings.AI_DAILY_LIMIT}/day). Try again tomorrow.",
        )
    try:
        result = await run_in_threadpool(ai_service.answer, built, question)
    except Exception:
        rate_limiter.release_hit(client, reservation)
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
async def export_cleaned(request: Request, req: DatasetRequest = Depends(dataset_request)):
    """The full cleaned dataset as CSV - every row, not the dashboard sample."""
    req.validate()
    prepared, token, _ = await run_gated(request, req.resolve)
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", prepared.name.rsplit(".", 1)[0]).strip("_") or "dataset"
    headers = {"Content-Disposition": f'attachment; filename="{stem}-cleaned.csv"'}
    fresh = req.fresh_id(token)
    if fresh:
        headers["X-Dataset-Id"] = fresh
    return StreamingResponse(_csv_chunks(prepared.df), media_type="text/csv; charset=utf-8", headers=headers)
