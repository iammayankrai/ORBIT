"""Persistent storage end to end: a dataset id keeps working after the
parsed data has left memory - which is exactly what a restart does - and
stops working, cleanly, once it has expired or its file is damaged.

The disk layer on its own is covered in test_blob_store.py."""

import io
import json
import threading
import time

from app.services import blob_store
from app.services.blob_store import BlobStore
from app.services.dataset_store import DatasetStore, Entry, store
from conftest import messy_csv_bytes


def _upload(client, data=None, name="export.csv", **form):
    return client.post("/api/data/analyze", files={"file": (name, data or messy_csv_bytes(), "text/csv")}, data=form)


def test_a_dataset_id_survives_a_restart(client):
    first = _upload(client).json()
    dataset_id = first["dataset_id"]
    store.drop_memory()  # the server restarted: nothing parsed is left

    res = client.post("/api/data/analyze", data={"dataset_id": dataset_id})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["dataset_id"] == dataset_id  # the same id, no re-upload
    assert body["rows"] == first["rows"]
    assert body["validation"]["measures"] == first["validation"]["measures"]
    assert body["ingest"]["delimiter"] == "semicolon" and body["ingest"]["size_bytes"] == first["ingest"]["size_bytes"]
    assert store.stats()["datasets"] == 1  # ...and it is back in memory

    store.drop_memory()
    res = client.post("/api/data/ask", data={"dataset_id": dataset_id, "question": "Which region performs best?"})
    assert res.status_code == 200 and res.json().get("dataset_id") is None  # no new id: nothing was re-uploaded
    store.drop_memory()
    res = client.post("/api/data/export", data={"dataset_id": dataset_id})
    assert res.status_code == 200 and "X-Dataset-Id" not in res.headers
    store.drop_memory()
    res = client.post("/api/data/analyze", data={"dataset_id": dataset_id, "cleaning": json.dumps({"drop_duplicates": False})})
    assert res.status_code == 200 and res.json()["rows"] > first["rows"]


def test_a_workbook_is_recovered_from_the_sheet_that_was_read(client):
    import pandas as pd

    from conftest import messy_frame

    buf = io.BytesIO()
    with pd.ExcelWriter(buf) as writer:
        pd.DataFrame({"About": ["A cover sheet"]}).to_excel(writer, sheet_name="Cover", index=False)
        messy_frame(120).to_excel(writer, sheet_name="Orders", index=False)
    first = _upload(client, buf.getvalue(), name="book.xlsx").json()
    assert first["ingest"]["sheet"] == "Orders"

    store.drop_memory()
    body = client.post("/api/data/analyze", data={"dataset_id": first["dataset_id"]}).json()
    assert body["ingest"]["sheet"] == "Orders" and body["rows"] == first["rows"]


def test_an_expired_or_deleted_dataset_asks_for_the_file_again(client):
    dataset_id = _upload(client).json()["dataset_id"]
    store.drop_memory()
    assert store.blobs.delete(dataset_id)
    assert client.post("/api/data/analyze", data={"dataset_id": dataset_id}).status_code == 410
    assert client.post("/api/data/ask", data={"dataset_id": dataset_id, "question": "top products?"}).status_code == 410


def test_a_damaged_file_is_refused_and_removed(client):
    dataset_id = _upload(client).json()["dataset_id"]
    store.drop_memory()
    path = store.blobs._blobs / blob_store._key(dataset_id)
    path.write_bytes(path.read_bytes()[:-10])
    assert client.post("/api/data/analyze", data={"dataset_id": dataset_id}).status_code == 410
    assert not path.exists() and store.blobs.stats()["datasets"] == 0


def test_an_unreadable_upload_is_not_kept(client):
    assert _upload(client, b"\x00\x01\x02", name="notes.pdf").status_code == 400
    assert store.blobs.stats()["datasets"] == 0


def test_users_stay_separate_after_a_restart(client):
    a = _upload(client, messy_csv_bytes(n=200, total_row=False, duplicates=0), name="a.csv").json()
    b = _upload(client, messy_csv_bytes(n=300, total_row=False, duplicates=0), name="b.csv").json()
    store.drop_memory()
    assert client.post("/api/data/analyze", data={"dataset_id": b["dataset_id"]}).json()["rows"] == 300
    assert client.post("/api/data/analyze", data={"dataset_id": a["dataset_id"]}).json()["rows"] == 200


# ---------------------------------------------------------------- store ----


def _store(tmp_path, memory_mb=100, **blob) -> DatasetStore:
    return DatasetStore(memory_mb, 60, BlobStore(tmp_path, blob.pop("disk_mb", 10), blob.pop("idle", 3600), blob.pop("max_age", 86400), **blob))


def _entry(mb: float = 1) -> Entry:
    return Entry(name="f.csv", content_key="k", raw=None, size_mb=mb)


def test_a_dataset_too_big_for_memory_is_still_reachable_from_disk(tmp_path):
    s = _store(tmp_path)
    token = s.put(_entry(90), io.BytesIO(b"a,b\n1,2\n"))  # 90 of 100 MB: not cached
    assert token and s.get(token) is None
    seen = []
    assert s.recover(token, lambda handle, record: seen.append(handle.read()) or _entry(90)) is not None
    assert seen == [b"a,b\n1,2\n"]
    assert _store(tmp_path / "no-disk", disk_mb=0).put(_entry(90), io.BytesIO(b"x")) is None


def test_simultaneous_requests_for_an_evicted_dataset_parse_it_once(tmp_path):
    s = _store(tmp_path)
    token = s.put(_entry(), io.BytesIO(b"a,b\n1,2\n"))
    s.drop_memory()
    parses, results = [], []

    def load(handle, record):
        parses.append(1)
        time.sleep(0.2)  # a slow parse, so the requests overlap
        return _entry()

    threads = [threading.Thread(target=lambda: results.append(s.recover(token, load))) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(parses) == 1 and len(results) == 6 and all(r is results[0] for r in results)
    assert s._recovering == {}


def test_a_file_that_no_longer_parses_is_removed_not_retried(tmp_path):
    s = _store(tmp_path)
    token = s.put(_entry(), io.BytesIO(b"a,b\n1,2\n"))
    s.drop_memory()

    def load(handle, record):
        raise ValueError("can't read this any more")

    assert s.recover(token, load) is None
    assert s.blobs.stats()["datasets"] == 0
    assert s.recover("never-issued", load) is None


def test_the_maximum_age_applies_in_memory_too(tmp_path):
    s = _store(tmp_path, max_age=0.2)
    token = s.put(_entry(), io.BytesIO(b"a,b\n1,2\n"))
    assert s.get(token) is not None
    time.sleep(0.3)
    assert s.get(token) is None and s.recover(token, lambda h, r: _entry()) is None
    assert s.sweep()["expired"] == 0  # recover() already removed it
