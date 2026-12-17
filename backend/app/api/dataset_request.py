"""How a request names the dataset it is about - shared by every endpoint
that works on one (/data/analyze, /data/ask, /data/export, /arena/battle).

A request names its dataset in one of three ways:

* `file`        - an upload. It is parsed once and kept under a random
                  `dataset_id`, returned in the response: the parsed data in
                  memory, the file itself on disk.
* `dataset_id`  - that id, for every follow-up (cleaning toggles, questions,
                  export). No re-upload; no re-parse either while the parsed
                  data is in memory. After a restart or an eviction the
                  stored file is read again. If the id has expired the answer
                  is 410 and the client sends the file again.
* `use_sample`  - one of the bundled demo datasets.

An endpoint declares `req: DatasetRequest = Depends(dataset_request)`, calls
`req.validate()` for the cheap checks, then runs `req.resolve` - the heavy
part - in a worker thread through `run_gated`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, BinaryIO, Callable

from fastapi import File, Form, HTTPException, Request, UploadFile

from app.config import settings
from app.services import cleaning, ingest, pipeline, rate_limiter
from app.services import data_analysis_service as das
from app.services.blob_store import BlobRecord
from app.services.concurrency import Busy, gate
from app.services.dataset_store import Entry, estimate_mb, store
from app.utils.security import client_identifier

_EXPIRED = "That dataset is no longer held on the server. Please upload the file again."


def _too_large() -> HTTPException:
    return HTTPException(status_code=413, detail=f"That file is larger than the {settings.MAX_UPLOAD_MB} MB limit.")


def _entry(raw: ingest.LoadResult, name: str, content_key: str) -> Entry:
    # x1.25: the cleaned copy shares every column it didn't rewrite.
    return Entry(name=name, content_key=content_key, raw=raw, size_mb=estimate_mb(raw.df) * 1.25)


def _reload(stored: BinaryIO, record: BlobRecord) -> Entry:
    """A dataset read back from its stored file - the same file, the same
    sheet, so the same data the visitor was looking at."""
    raw = ingest.load(stored, record.name, record.sheet)
    raw.meta["size_bytes"] = record.size_bytes
    return _entry(raw, record.name, record.content_key)


@dataclass
class DatasetRequest:
    file: UploadFile | None
    use_sample: bool
    sample_id: str | None
    dataset_id: str | None
    cleaning_raw: str | None
    sheet: str | None
    # Set by validate(): the cleaning steps switched on or off.
    options: dict[str, bool] = field(default_factory=dict)

    def validate(self) -> None:
        """Cheap checks done before a request is allowed to queue for a worker."""
        if not (self.use_sample or self.dataset_id):
            if self.file is None or not self.file.filename:
                raise HTTPException(status_code=400, detail="Please upload a file or try the sample dataset.")
            if self.file.size is not None and self.file.size > settings.max_upload_bytes:
                raise _too_large()
        self.options = self._parse_cleaning()

    def _parse_cleaning(self) -> dict[str, bool]:
        if not self.cleaning_raw:
            return {}
        try:
            return cleaning.normalize_options(json.loads(self.cleaning_raw))
        except (ValueError, TypeError):
            raise HTTPException(status_code=400, detail="The cleaning options were not valid.") from None

    def resolve(self) -> tuple[pipeline.Prepared, str | None, str]:
        """(cleaned dataset, dataset id if cached, key identifying the data).
        Runs in a worker thread."""
        sheet = self.sheet or None
        dataset_id = self.dataset_id
        try:
            if self.use_sample:
                sid = das.resolve_sample_id(self.sample_id)
                prepared = pipeline.prepare(pipeline.sample_load_result(sid), das.sample_label(sid), self.options, das.sample_date_column(sid))
                return prepared, None, f"sample:{sid}:{prepared.cleaning_key}"

            entry = None
            if dataset_id:
                entry = store.get(dataset_id) or store.recover(dataset_id, _reload)
                # Another sheet is a different dataset: the client uploads again.
                if entry is None or (sheet and sheet != entry.raw.meta.get("sheet")):
                    raise HTTPException(status_code=410, detail=_EXPIRED)
            else:
                file = self.file
                digest, size = ingest.file_digest(file.file)
                if size == 0:
                    raise HTTPException(status_code=400, detail="That file is empty.")
                if size > settings.max_upload_bytes:
                    raise _too_large()
                raw = ingest.load(file.file, file.filename, sheet)
                raw.meta["size_bytes"] = size
                entry = _entry(raw, file.filename, f"{digest}:{raw.meta.get('sheet') or ''}")
                # Stored only now, once it has parsed: an unreadable file is
                # never kept.
                dataset_id = store.put(entry, file.file)

            key = cleaning.options_key(self.options)
            with entry.lock:  # two requests for the same dataset clean it once
                if entry.prepared_key != key:
                    entry.prepared = pipeline.prepare(entry.raw, entry.name, self.options)
                    entry.prepared_key = key
                prepared = entry.prepared
            return prepared, dataset_id, f"{entry.content_key}:{key}"
        except das.DatasetError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except MemoryError as exc:
            raise HTTPException(status_code=413, detail="That file is too large to analyse on this server.") from exc

    def fresh_id(self, token: str | None) -> str | None:
        """`token` if it is news to the client: a re-uploaded file has a new
        id, handed back so the next request can skip the upload."""
        return token if token and token != self.dataset_id else None


async def dataset_request(
    file: UploadFile | None = File(None),
    use_sample: bool = Form(False),
    sample_id: str | None = Form(None),
    dataset_id: str | None = Form(None),
    cleaning_options: str | None = Form(None, alias="cleaning"),
    sheet: str | None = Form(None),
) -> DatasetRequest:
    """FastAPI dependency: the form fields that name a dataset."""
    return DatasetRequest(file, use_sample, sample_id, dataset_id, cleaning_options, sheet)


def client_key(request: Request) -> str:
    """The hashed client identity that rate limits are counted against."""
    return rate_limiter.hash_client(client_identifier(request))


async def run_gated(request: Request, fn: Callable[..., Any], *args: Any) -> Any:
    """Runs CPU- and memory-heavy work in a worker thread behind the
    analysis gate; overload becomes a 429/503 with Retry-After."""
    try:
        return await gate.run(client_key(request), fn, *args)
    except Busy as busy:
        raise HTTPException(status_code=busy.status_code, detail=busy.message, headers={"Retry-After": str(busy.retry_after)}) from None


def validated_question(question: str) -> str:
    question = question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")
    if len(question) > settings.AI_MAX_PROMPT_LENGTH:
        raise HTTPException(status_code=400, detail=f"Questions are limited to {settings.AI_MAX_PROMPT_LENGTH} characters.")
    return question
