"""The on-disk half of the dataset store: the uploaded files themselves.

`dataset_store` keeps *parsed* uploads in memory, which is fast but dies
with the process. This module keeps the *file as uploaded* on disk, with a
small SQLite index beside it, so a dataset id survives a restart: the file
is simply read again. Only the original bytes are stored - never a pickled
or otherwise executable representation of the parsed data.

Requirements this module is built to, and how each is met:

* **Persistence** - a blob is written to a temporary file, flushed to disk
  and renamed into place before its index row is committed. A reader sees a
  whole file or no file, never half of one.
* **Concurrent uploads** - every upload writes its own temporary file, so
  writers never share a file. The index is changed only inside SQLite
  write transactions, so the disk budget holds even when several threads -
  or several server processes sharing the directory - store at once.
* **Expiry** - a dataset dies after `idle_seconds` without use, and after
  `max_age_seconds` no matter how often it is used. Expired rows are refused
  on read and removed by `sweep()`. When the budget is full, the least
  recently used datasets make room.
* **Recovery** - `sweep()` (run at start-up and periodically) removes what
  a crash can leave behind: half-written temporary files, files with no
  index row, rows with no file. A file whose size or SHA-256 no longer
  matches its row is dropped on read, never served.

Ids are bearer secrets, so the index and the file names hold only their
SHA-256: reading the directory does not reveal a usable id.

Standard library only, and no dependency on the rest of the app.
"""

from __future__ import annotations

import contextlib
import hashlib
import logging
import os
import secrets
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Callable, Iterator

logger = logging.getLogger("orbit.blobs")

_CHUNK = 1024 * 1024
# How long a file with no index row is left alone. An upload renames its
# file into place just before it commits the row, so a young orphan may
# belong to an upload still in flight (possibly in another process).
ORPHAN_GRACE_SECONDS = 15 * 60

_SCHEMA = """
CREATE TABLE IF NOT EXISTS datasets (
    key         TEXT PRIMARY KEY,   -- sha256 of the dataset id
    name        TEXT NOT NULL,      -- file name as uploaded
    sheet       TEXT,               -- the sheet that was read (workbooks)
    content_key TEXT NOT NULL,      -- identifies the data, not the visitor
    size_bytes  INTEGER NOT NULL,
    sha256      TEXT NOT NULL,      -- of the file, checked on every recovery
    created     REAL NOT NULL,      -- wall-clock seconds
    touched     REAL NOT NULL
)
"""


@dataclass(frozen=True)
class BlobRecord:
    name: str
    sheet: str | None
    content_key: str
    size_bytes: int
    sha256: str
    created: float
    touched: float


def _key(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8", "surrogatepass")).hexdigest()


def _unlink(path: Path) -> bool:
    try:
        path.unlink()
        return True
    except FileNotFoundError:
        return False
    except OSError:
        logger.warning("Could not remove %s", path.name, exc_info=True)
        return False


class BlobStore:
    def __init__(
        self,
        root: str | os.PathLike[str],
        budget_mb: float,
        idle_seconds: float,
        max_age_seconds: float,
        clock: Callable[[], float] = time.time,
        orphan_grace_seconds: float = ORPHAN_GRACE_SECONDS,
    ) -> None:
        self.root = Path(root)
        self.budget_bytes = int(budget_mb * 1024 * 1024)
        self.idle_seconds = idle_seconds
        self.max_age_seconds = max_age_seconds
        self.orphan_grace_seconds = orphan_grace_seconds
        self._clock = clock
        self._blobs = self.root / "blobs"
        self._tmp = self.root / "tmp"
        self._index = self.root / "index.sqlite3"
        self.enabled = self.budget_bytes > 0
        if self.enabled:
            try:
                for folder in (self.root, self._blobs, self._tmp):
                    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
                with self._connect() as db:
                    # WAL lets readers proceed while one writer commits.
                    db.execute("PRAGMA journal_mode=WAL")
                    db.execute(_SCHEMA)
            except (OSError, sqlite3.Error):
                # A read-only or missing disk must not stop the server: it
                # runs as before, in memory only.
                logger.warning("Dataset persistence is off: %s is not usable.", self.root, exc_info=True)
                self.enabled = False

    # ------------------------------------------------------------ plumbing --

    @contextlib.contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        # A connection per operation: cheap at this volume, and safe from
        # any thread. `timeout` is how long a writer waits for another.
        db = sqlite3.connect(self._index, timeout=30, isolation_level=None)
        try:
            yield db
        finally:
            db.close()

    @contextlib.contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        """One write transaction. BEGIN IMMEDIATE takes the write lock up
        front, so the read-then-write inside it can't interleave with
        another writer's."""
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
            except BaseException:
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")

    def _expired(self, created: float, touched: float, now: float) -> bool:
        return now - touched > self.idle_seconds or now - created > self.max_age_seconds

    def _expired_keys(self, db: sqlite3.Connection, now: float) -> list[str]:
        rows = db.execute(
            "SELECT key FROM datasets WHERE touched < ? OR created < ?",
            (now - self.idle_seconds, now - self.max_age_seconds),
        ).fetchall()
        return [r[0] for r in rows]

    @staticmethod
    def _delete_rows(db: sqlite3.Connection, keys: list[str]) -> None:
        db.executemany("DELETE FROM datasets WHERE key = ?", [(k,) for k in keys])

    def _remove_files(self, keys: list[str]) -> None:
        for key in keys:
            _unlink(self._blobs / key)

    def _sync_dir(self, folder: Path) -> None:
        """Make a rename durable. Not possible on every platform."""
        try:
            fd = os.open(folder, os.O_RDONLY)
        except OSError:
            return
        try:
            os.fsync(fd)
        except OSError:
            pass
        finally:
            os.close(fd)

    # ----------------------------------------------------------------- API --

    def put(self, token: str, source: BinaryIO, *, name: str, sheet: str | None, content_key: str) -> bool:
        """Stores `source` under `token`. False if it wasn't stored (off,
        larger than the whole budget, or the disk failed) - never raises
        for a storage problem, because the upload itself has succeeded."""
        if not self.enabled:
            return False
        key = _key(token)
        tmp = self._tmp / f"{secrets.token_hex(12)}.part"
        final = self._blobs / key
        placed = False
        try:
            digest, size = hashlib.sha256(), 0
            source.seek(0)
            with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
                while chunk := source.read(_CHUNK):
                    size += len(chunk)
                    if size > self.budget_bytes:
                        return False
                    digest.update(chunk)
                    out.write(chunk)
                out.flush()
                os.fsync(out.fileno())
            os.replace(tmp, final)
            placed = True
            self._sync_dir(self._blobs)

            now = self._clock()
            with self._write() as db:
                doomed = self._expired_keys(db, now)
                self._delete_rows(db, doomed)
                # Least recently used first, until the new file fits.
                used = db.execute("SELECT COALESCE(SUM(size_bytes), 0) FROM datasets").fetchone()[0]
                for old_key, old_size in db.execute("SELECT key, size_bytes FROM datasets ORDER BY touched, created").fetchall():
                    if used + size <= self.budget_bytes:
                        break
                    db.execute("DELETE FROM datasets WHERE key = ?", (old_key,))
                    doomed.append(old_key)
                    used -= old_size
                db.execute(
                    "INSERT OR REPLACE INTO datasets VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (key, name, sheet, content_key, size, digest.hexdigest(), now, now),
                )
            # Files go after the commit: a crash here leaves orphans, which
            # sweep() removes - never a row pointing at a missing file.
            self._remove_files([k for k in doomed if k != key])
            return True
        except (OSError, sqlite3.Error):
            logger.warning("Could not persist an uploaded dataset.", exc_info=True)
            if placed:
                _unlink(final)
            return False
        finally:
            _unlink(tmp)
            with contextlib.suppress(OSError, ValueError):
                source.seek(0)

    def open(self, token: str) -> tuple[BinaryIO, BlobRecord] | None:
        """The stored file, opened for reading, and its record - or None if
        there is none, it has expired, or it is damaged. Counts as a use.
        The caller closes the file."""
        if not self.enabled or not token:
            return None
        key = _key(token)
        try:
            now = self._clock()
            with self._write() as db:
                row = db.execute(
                    "SELECT name, sheet, content_key, size_bytes, sha256, created, touched FROM datasets WHERE key = ?", (key,)
                ).fetchone()
                if row is None:
                    return None
                expired = self._expired(row[5], row[6], now)
                if expired:
                    db.execute("DELETE FROM datasets WHERE key = ?", (key,))
                else:
                    db.execute("UPDATE datasets SET touched = ? WHERE key = ?", (now, key))
            if expired:
                _unlink(self._blobs / key)
                return None
            record = BlobRecord(row[0], row[1], row[2], row[3], row[4], row[5], now)

            try:
                handle = open(self._blobs / key, "rb")
            except FileNotFoundError:
                self._drop(key, "its file is missing")
                return None
            # Never hand back bytes that differ from what was uploaded.
            digest, size = hashlib.sha256(), 0
            while chunk := handle.read(_CHUNK):
                digest.update(chunk)
                size += len(chunk)
            if size != record.size_bytes or digest.hexdigest() != record.sha256:
                handle.close()
                self._drop(key, "its file does not match its checksum")
                return None
            handle.seek(0)
            return handle, record
        except (OSError, sqlite3.Error):
            logger.warning("Could not read a persisted dataset.", exc_info=True)
            return None

    def _drop(self, key: str, why: str) -> None:
        logger.warning("Dropping a persisted dataset: %s.", why)
        with self._write() as db:
            db.execute("DELETE FROM datasets WHERE key = ?", (key,))
        _unlink(self._blobs / key)

    def touch(self, token: str) -> bool:
        """Marks a dataset as just used. False if it is gone or expired."""
        if not self.enabled or not token:
            return False
        try:
            now = self._clock()
            with self._write() as db:
                done = db.execute(
                    "UPDATE datasets SET touched = ? WHERE key = ? AND touched >= ? AND created >= ?",
                    (now, _key(token), now - self.idle_seconds, now - self.max_age_seconds),
                ).rowcount
            return bool(done)
        except sqlite3.Error:
            logger.warning("Could not update a persisted dataset.", exc_info=True)
            return False

    def delete(self, token: str) -> bool:
        if not self.enabled or not token:
            return False
        key = _key(token)
        try:
            with self._write() as db:
                done = db.execute("DELETE FROM datasets WHERE key = ?", (key,)).rowcount
        except sqlite3.Error:
            logger.warning("Could not delete a persisted dataset.", exc_info=True)
            return False
        _unlink(self._blobs / key)
        return bool(done)

    def sweep(self) -> dict[str, int]:
        """Expiry and crash recovery in one pass. Safe to run at any time,
        from any process sharing the directory."""
        report = {"expired": 0, "missing_files": 0, "orphan_files": 0, "temp_files": 0}
        if not self.enabled:
            return report
        try:
            now = self._clock()
            with self._write() as db:
                expired = self._expired_keys(db, now)
                self._delete_rows(db, expired)
                # A row whose file is gone can never be recovered.
                lost = [k for (k,) in db.execute("SELECT key FROM datasets").fetchall() if not (self._blobs / k).exists()]
                self._delete_rows(db, lost)
                known = {k for (k,) in db.execute("SELECT key FROM datasets").fetchall()}
            self._remove_files(expired)
            report["expired"], report["missing_files"] = len(expired), len(lost)

            # File ages are judged by the real clock: mtimes are real time.
            cutoff = time.time() - self.orphan_grace_seconds
            for folder, counter, keep in ((self._blobs, "orphan_files", known), (self._tmp, "temp_files", set())):
                for path in folder.iterdir():
                    try:
                        if path.name not in keep and path.stat().st_mtime < cutoff and _unlink(path):
                            report[counter] += 1
                    except FileNotFoundError:
                        continue  # removed by someone else meanwhile
        except (OSError, sqlite3.Error):
            logger.warning("Dataset store sweep failed.", exc_info=True)
        return report

    def stats(self) -> dict[str, float]:
        if not self.enabled:
            return {"datasets": 0, "used_mb": 0.0, "budget_mb": 0.0}
        try:
            with self._connect() as db:
                count, used = db.execute("SELECT COUNT(*), COALESCE(SUM(size_bytes), 0) FROM datasets").fetchone()
        except sqlite3.Error:
            count, used = 0, 0
        return {"datasets": count, "used_mb": round(used / (1024 * 1024), 1), "budget_mb": round(self.budget_bytes / (1024 * 1024), 1)}

    def clear(self) -> None:
        if not self.enabled:
            return
        with contextlib.suppress(sqlite3.Error):
            with self._write() as db:
                db.execute("DELETE FROM datasets")
        for folder in (self._blobs, self._tmp):
            with contextlib.suppress(OSError):
                for path in folder.iterdir():
                    _unlink(path)
