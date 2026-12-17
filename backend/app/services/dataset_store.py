"""Store of uploaded datasets, so one visitor's follow-up requests
(questions, cleaning toggles, exports) don't re-upload and re-parse the file.

Two layers behind one id:

* **memory** - the parsed DataFrame. Fast, bounded, gone on restart.
* **disk** (`blob_store`) - the file as uploaded. When an id is no longer
  in memory (evicted, idle too long, the server restarted), `recover()`
  reads the file back and parses it again; the visitor notices nothing but
  a slower response. With no disk layer the store works as memory only.

How it keeps many users apart and the server alive:

* **Isolation** - each upload gets a random, unguessable id; a dataset can
  only be reached by the browser that was handed that id. Nothing is keyed
  by file name or IP address, and ids are never listed.
* **Bounded memory** - a total budget in MB. The least recently used
  datasets are evicted to make room, and a dataset too large for the budget
  is simply not stored (the client falls back to re-sending the file).
* **Expiry** - a parsed dataset leaves memory after `ttl_seconds` idle;
  the file leaves disk after its own idle limit, or at its maximum age
  whatever its use (see `blob_store`). Past that the id answers "expired"
  and the client re-uploads.

Memory is per-process; the disk layer can be shared. With several workers
on one directory, a request landing on a process that hasn't parsed the id
recovers it from disk - slower, never wrong.
"""

from __future__ import annotations

import contextlib
import logging
import secrets
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, BinaryIO, Callable, Iterator

import pandas as pd

from app.config import settings
from app.services.blob_store import BlobRecord, BlobStore

logger = logging.getLogger("orbit.datasets")

# A dataset in use is marked as used on disk at most this often.
_DISK_TOUCH_SECONDS = 60


def estimate_mb(df: pd.DataFrame) -> float:
    """In-memory size of a frame. Text columns hold one pointer per row plus
    one string per *distinct* value (ingest shares repeats), so they are
    sized that way rather than as if every cell owned its own string."""
    total = float(df.memory_usage(index=True, deep=False).sum())
    for col in df.columns:
        if pd.api.types.is_object_dtype(df[col]):
            total += float(df[col].drop_duplicates().memory_usage(index=False, deep=True))
    return total / (1024 * 1024)


@dataclass
class Entry:
    name: str
    content_key: str  # hash of the file bytes (+ sheet): identifies the data, not the visitor
    raw: Any  # ingest.LoadResult
    size_mb: float
    touched: float = field(default_factory=time.monotonic)
    # Wall-clock time of the upload (monotonic time doesn't survive a
    # restart), and of the last "still in use" note written to disk.
    created: float = field(default_factory=time.time)
    disk_touched: float = field(default_factory=time.monotonic)
    # The most recent cleaned version, keyed by its cleaning options.
    prepared_key: str | None = None
    prepared: Any = None
    lock: threading.Lock = field(default_factory=threading.Lock)


class DatasetStore:
    def __init__(self, budget_mb: float, ttl_seconds: float, blobs: BlobStore | None = None) -> None:
        self.budget_mb = budget_mb
        self.ttl_seconds = ttl_seconds
        self.blobs = blobs if blobs is not None and blobs.enabled else None
        self._entries: OrderedDict[str, Entry] = OrderedDict()
        self._lock = threading.Lock()
        self._recovering: dict[str, threading.Lock] = {}

    def _purge_expired(self, now: float) -> None:
        # The maximum age applies in memory too: a dataset kept busy must
        # not outlive the limit just because it never left the cache.
        oldest = time.time() - self.blobs.max_age_seconds if self.blobs else None
        for key in [k for k, e in self._entries.items() if now - e.touched > self.ttl_seconds or (oldest is not None and e.created < oldest)]:
            del self._entries[key]

    def _remember(self, token: str, entry: Entry) -> bool:
        """Holds the parsed dataset in memory if the budget allows."""
        if self.budget_mb <= 0 or entry.size_mb > self.budget_mb * 0.75:
            return False
        with self._lock:
            self._purge_expired(time.monotonic())
            self._entries.pop(token, None)
            while self._entries and self.used_mb() + entry.size_mb > self.budget_mb:
                self._entries.popitem(last=False)
            self._entries[token] = entry
        return True

    def put(self, entry: Entry, source: BinaryIO | None = None) -> str | None:
        """Stores the entry and returns its id, or None if it can't be held.

        `source` is the uploaded file; given one, it is also written to
        disk, so the id outlives this process and its memory budget."""
        token = secrets.token_urlsafe(24)
        held = self._remember(token, entry)
        persisted = False
        if source is not None and self.blobs is not None:
            sheet = getattr(entry.raw, "meta", {}).get("sheet")
            persisted = self.blobs.put(token, source, name=entry.name, sheet=sheet, content_key=entry.content_key)
        return token if held or persisted else None

    def get(self, token: str | None) -> Entry | None:
        """The dataset if it is in memory. See `recover()` for the rest."""
        if not token:
            return None
        with self._lock:
            now = time.monotonic()
            self._purge_expired(now)
            entry = self._entries.get(token)
            if entry is None:
                return None
            entry.touched = now
            self._entries.move_to_end(token)
            note_use = self.blobs is not None and now - entry.disk_touched > _DISK_TOUCH_SECONDS
            if note_use:
                entry.disk_touched = now
        if note_use:
            self.blobs.touch(token)  # outside the lock: it writes to disk
        return entry

    @contextlib.contextmanager
    def _recovery_of(self, token: str) -> Iterator[None]:
        """Two requests for the same evicted dataset parse its file once."""
        with self._lock:
            lock = self._recovering.setdefault(token, threading.Lock())
        try:
            with lock:
                yield
        finally:
            with self._lock:
                if not lock.locked():
                    self._recovering.pop(token, None)

    def recover(self, token: str | None, load: Callable[[BinaryIO, BlobRecord], Entry]) -> Entry | None:
        """Brings a dataset back from disk after it has left memory - or
        after a restart. `load` parses the stored file into an Entry.

        None if there is nothing to recover: the id is unknown, expired, or
        its file is damaged or no longer readable (it is then deleted)."""
        if not token or self.blobs is None:
            return None
        with self._recovery_of(token):
            entry = self.get(token)  # another request may just have done it
            if entry is not None:
                return entry
            found = self.blobs.open(token)
            if found is None:
                return None
            handle, record = found
            try:
                entry = load(handle, record)
            except MemoryError:
                raise
            except Exception:  # noqa: BLE001 - whatever went wrong, the file is of no further use
                logger.warning("A persisted dataset could not be read back and was removed.", exc_info=True)
                self.blobs.delete(token)
                return None
            finally:
                handle.close()
            entry.created = record.created
            self._remember(token, entry)
            return entry

    def delete(self, token: str | None) -> bool:
        """Removes a dataset from memory and from disk, at its owner's
        request. True if there was anything to remove."""
        if not token:
            return False
        with self._lock:
            held = self._entries.pop(token, None) is not None
        persisted = self.blobs.delete(token) if self.blobs else False
        return held or persisted

    def sweep(self) -> dict[str, int]:
        """Expiry and crash clean-up, in memory and on disk. Run at
        start-up and then periodically."""
        with self._lock:
            self._purge_expired(time.monotonic())
        return self.blobs.sweep() if self.blobs else {}

    def used_mb(self) -> float:
        return sum(e.size_mb for e in self._entries.values())

    def stats(self) -> dict[str, Any]:
        with self._lock:
            self._purge_expired(time.monotonic())
            out: dict[str, Any] = {"datasets": len(self._entries), "used_mb": round(self.used_mb(), 1), "budget_mb": self.budget_mb}
        if self.blobs:
            out["disk"] = self.blobs.stats()
        return out

    def drop_memory(self) -> None:
        """Forgets every parsed dataset, as a restart does. Files stay."""
        with self._lock:
            self._entries.clear()

    def clear(self) -> None:
        self.drop_memory()
        if self.blobs:
            self.blobs.clear()


store = DatasetStore(
    settings.DATASET_CACHE_MB,
    settings.DATASET_TTL_SECONDS,
    BlobStore(settings.DATASET_DIR, settings.DATASET_DISK_MB, settings.DATASET_RETENTION_SECONDS, settings.DATASET_MAX_AGE_SECONDS),
)
