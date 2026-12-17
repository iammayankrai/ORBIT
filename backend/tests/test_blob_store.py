"""The on-disk dataset store: persistence, concurrent uploads, expiry and
crash recovery. Standard library only (see app/services/blob_store.py)."""

import hashlib
import io
import os
import sqlite3
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

from app.services import blob_store
from app.services.blob_store import BlobStore

MB = 1024 * 1024


class Clock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


def make(root: Path, budget_mb: float = 10, idle: float = 3600, max_age: float = 86400, clock=time.time) -> BlobStore:
    return BlobStore(root, budget_mb, idle, max_age, clock=clock)


def put(store: BlobStore, token: str, data: bytes, name: str = "sales.csv", sheet: str | None = None) -> bool:
    return store.put(token, io.BytesIO(data), name=name, sheet=sheet, content_key=f"ck-{token}")


def read(store: BlobStore, token: str) -> bytes | None:
    found = store.open(token)
    if found is None:
        return None
    handle, _ = found
    with handle:
        return handle.read()


def files(root: Path, folder: str) -> list[str]:
    return sorted(p.name for p in (root / folder).iterdir())


# --------------------------------------------------------- persistence ----


def test_a_stored_file_survives_a_restart(tmp_path):
    data = os.urandom(300_000)
    source = io.BytesIO(data)
    assert make(tmp_path).put("token-1", source, name="Q3 sales.xlsx", sheet="Data", content_key="abc:Data")
    assert source.tell() == 0  # handed back rewound, ready for the caller

    # A new object on the same directory is what a restarted server has.
    handle, record = make(tmp_path).open("token-1")
    with handle:
        assert handle.read() == data
    assert (record.name, record.sheet, record.content_key, record.size_bytes) == ("Q3 sales.xlsx", "Data", "abc:Data", len(data))
    assert record.sha256 == hashlib.sha256(data).hexdigest()
    assert make(tmp_path).open("some-other-token") is None


def test_the_id_itself_is_never_written_to_disk(tmp_path):
    store = make(tmp_path)
    token = "s3cret-bearer-token"
    assert store.put(token, io.BytesIO(b"a,b\n1,2\n"), name="f.csv", sheet=None, content_key="0f3a:")
    assert all(token not in name for name in files(tmp_path, "blobs"))
    with sqlite3.connect(tmp_path / "index.sqlite3") as db:
        assert all(token not in str(cell) for row in db.execute("SELECT * FROM datasets") for cell in row)
    assert oct((tmp_path / "blobs" / files(tmp_path, "blobs")[0]).stat().st_mode & 0o777) == "0o600" or os.name == "nt"


def test_persistence_can_be_off_and_a_bad_directory_never_raises(tmp_path):
    off = make(tmp_path / "off", budget_mb=0)
    assert not off.enabled and not put(off, "t", b"x") and off.open("t") is None
    assert off.sweep() == {"expired": 0, "missing_files": 0, "orphan_files": 0, "temp_files": 0}
    assert not (tmp_path / "off").exists()

    blocker = tmp_path / "a-file"
    blocker.write_bytes(b"")
    broken = make(blocker / "store")  # can't create a directory under a file
    assert not broken.enabled and not put(broken, "t", b"x") and broken.open("t") is None


def test_a_failed_write_leaves_nothing_behind(tmp_path):
    class Dies(io.BytesIO):
        def read(self, n=-1):
            if self.tell() >= 2 * MB:
                raise OSError("connection reset")
            return super().read(n)

    store = make(tmp_path)
    assert not store.put("t", Dies(os.urandom(3 * MB)), name="f.csv", sheet=None, content_key="k")
    assert files(tmp_path, "tmp") == [] and files(tmp_path, "blobs") == []
    assert store.stats()["datasets"] == 0


# -------------------------------------------------------------- expiry ----


def test_idle_datasets_expire_and_use_keeps_them_alive(tmp_path):
    clock = Clock()
    store = make(tmp_path, idle=100, max_age=10_000, clock=clock)
    put(store, "used", b"1")
    put(store, "idle", b"2")
    clock.now += 80
    assert store.touch("used")
    clock.now += 80  # "idle" is now 160s untouched; "used" only 80s
    assert read(store, "used") == b"1"
    assert read(store, "idle") is None
    assert not store.touch("idle")
    assert len(files(tmp_path, "blobs")) == 1  # the expired file is gone too


def test_nothing_outlives_the_maximum_age_however_often_it_is_used(tmp_path):
    clock = Clock()
    store = make(tmp_path, idle=100, max_age=250, clock=clock)
    put(store, "t", b"1")
    for _ in range(4):
        clock.now += 60
        assert store.touch("t")
    clock.now += 60  # 300s old, last used 60s ago
    assert not store.touch("t")
    assert read(store, "t") is None
    assert store.stats()["datasets"] == 0


def test_sweep_removes_expired_datasets(tmp_path):
    clock = Clock()
    store = make(tmp_path, idle=100, clock=clock)
    put(store, "old", b"1")
    clock.now += 150
    put(store, "new", b"2")  # storing also clears out the expired one
    assert store.stats()["datasets"] == 1
    put(store, "old2", b"3")
    clock.now += 150
    assert store.sweep()["expired"] == 2
    assert files(tmp_path, "blobs") == [] and store.stats()["datasets"] == 0


def test_the_disk_budget_evicts_least_recently_used(tmp_path):
    clock = Clock()
    store = make(tmp_path, budget_mb=1, clock=clock)
    chunk = os.urandom(400_000)
    for token in ("a", "b"):
        clock.now += 1
        assert put(store, token, chunk)
    clock.now += 1
    assert store.touch("a")  # so "b" is now the least recently used
    clock.now += 1
    assert put(store, "c", chunk)
    assert read(store, "b") is None and read(store, "a") == chunk and read(store, "c") == chunk
    assert store.stats()["used_mb"] <= 1 and len(files(tmp_path, "blobs")) == 2

    assert not put(store, "huge", os.urandom(MB + 1))  # bigger than the whole budget
    assert read(store, "a") == chunk  # ...and nothing was evicted for it
    assert files(tmp_path, "tmp") == []


# ------------------------------------------------------------ recovery ----


def test_a_damaged_or_missing_file_is_dropped_not_served(tmp_path):
    store = make(tmp_path)
    put(store, "flipped", b"hello world")
    put(store, "truncated", b"hello world")
    put(store, "deleted", b"hello world")
    by_token = {t: tmp_path / "blobs" / blob_store._key(t) for t in ("flipped", "truncated", "deleted")}
    by_token["flipped"].write_bytes(b"hello_world")  # same length, different bytes
    by_token["truncated"].write_bytes(b"hello")
    by_token["deleted"].unlink()

    for token in by_token:
        assert read(store, token) is None
    assert store.stats()["datasets"] == 0 and files(tmp_path, "blobs") == []


def test_start_up_sweep_cleans_what_a_crash_leaves_behind(tmp_path):
    store = make(tmp_path)
    put(store, "good", b"good data")
    put(store, "row-only", b"its file will vanish")
    (tmp_path / "blobs" / blob_store._key("row-only")).unlink()

    long_ago = time.time() - 2 * blob_store.ORPHAN_GRACE_SECONDS
    stale_part = tmp_path / "tmp" / "crashed-upload.part"
    old_orphan = tmp_path / "blobs" / ("f" * 64)
    young_orphan = tmp_path / "blobs" / ("e" * 64)  # an upload about to commit its row
    for path in (stale_part, old_orphan, young_orphan):
        path.write_bytes(b"leftover")
    os.utime(stale_part, (long_ago, long_ago))
    os.utime(old_orphan, (long_ago, long_ago))

    report = make(tmp_path).sweep()  # a fresh process, as after a restart
    assert report == {"expired": 0, "missing_files": 1, "orphan_files": 1, "temp_files": 1}
    assert files(tmp_path, "tmp") == []
    assert files(tmp_path, "blobs") == sorted([blob_store._key("good"), "e" * 64])
    assert read(store, "good") == b"good data" and read(store, "row-only") is None
    assert make(tmp_path).sweep() == {"expired": 0, "missing_files": 0, "orphan_files": 0, "temp_files": 0}


# ---------------------------------------------------------- concurrency ----


def _check_consistent(root: Path, budget_bytes: int) -> int:
    """Every row has an intact file, every file has a row, the budget
    holds and no temporary file is left. Returns the number of datasets."""
    with sqlite3.connect(root / "index.sqlite3") as db:
        rows = db.execute("SELECT key, size_bytes, sha256 FROM datasets").fetchall()
    assert sum(r[1] for r in rows) <= budget_bytes
    assert files(root, "blobs") == sorted(r[0] for r in rows)
    for key, size, sha in rows:
        data = (root / "blobs" / key).read_bytes()
        assert len(data) == size and hashlib.sha256(data).hexdigest() == sha
    assert files(root, "tmp") == []
    return len(rows)


def test_many_threads_uploading_at_once_stay_consistent_and_within_budget(tmp_path):
    store = make(tmp_path, budget_mb=2)
    payloads = {f"user-{i}": os.urandom(150_000 + i * 1000) for i in range(40)}
    start = threading.Barrier(len(payloads))
    errors: list[BaseException] = []

    def upload(token: str) -> None:
        try:
            start.wait()
            assert put(store, token, payloads[token])
            got = read(store, token)  # may already have been evicted - never wrong
            assert got is None or got == payloads[token]
        except BaseException as exc:  # noqa: BLE001 - reported below
            errors.append(exc)

    threads = [threading.Thread(target=upload, args=(t,)) for t in payloads]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == []
    kept = _check_consistent(tmp_path, 2 * MB)
    assert 8 <= kept < len(payloads)  # the budget forced evictions, and holds about 13
    assert sum(read(store, t) == payloads[t] for t in payloads) == kept


_WORKER = """
import hashlib, importlib.util, io, os, sys
spec = importlib.util.spec_from_file_location("blob_store", sys.argv[1])
mod = importlib.util.module_from_spec(spec)
sys.modules["blob_store"] = mod
spec.loader.exec_module(mod)
store = mod.BlobStore(sys.argv[2], 2, 3600, 86400)
for i in range(25):
    token = f"{sys.argv[3]}-{i}"
    data = hashlib.sha256(token.encode()).digest() * 4000   # 128 kB, derivable from the token
    assert store.put(token, io.BytesIO(data), name="f.csv", sheet=None, content_key=token)
    found = store.open(token)
    if found:
        with found[0] as handle:
            assert handle.read() == data
    store.sweep()
"""


def test_several_server_processes_can_share_one_directory(tmp_path):
    script = tmp_path / "worker.py"
    script.write_text(textwrap.dedent(_WORKER))
    root = tmp_path / "store"
    workers = [subprocess.Popen([sys.executable, str(script), blob_store.__file__, str(root), f"proc{i}"], stderr=subprocess.PIPE) for i in range(4)]
    for w in workers:
        _, err = w.communicate(timeout=120)
        assert w.returncode == 0, err.decode()

    kept = _check_consistent(root, 2 * MB)
    assert kept >= 8
    store = make(root)
    survivors = 0
    for p in range(4):
        for i in range(25):
            token = f"proc{p}-{i}"
            got = read(store, token)
            assert got is None or got == hashlib.sha256(token.encode()).digest() * 4000
            survivors += got is not None
    assert survivors == kept
