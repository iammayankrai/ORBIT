import asyncio
import io
import json
import time

import pandas as pd
import pytest

from app.config import settings
from app.schemas.data import AnalyzeResponse, AskResponse
from app.services.concurrency import AnalysisGate, Busy
from app.services.dataset_store import DatasetStore, Entry
from conftest import messy_csv_bytes


def _upload(client, data=None, name="export.csv", **form):
    return client.post("/api/data/analyze", files={"file": (name, data or messy_csv_bytes(), "text/csv")}, data=form)


def test_upload_returns_the_full_report_and_a_dataset_id(client):
    res = _upload(client)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["dataset_id"]
    assert body["rows"] == 600
    assert body["ingest"]["delimiter"] == "semicolon"
    assert body["health"]["score"] > body["health"]["score_before"]
    assert {s["id"] for s in body["cleaning"]["steps"]} >= {"parse_numbers", "drop_duplicates"}
    assert body["validation"]["measures"]
    assert not any(k.startswith("_") for k in body["cleaning"])
    assert {m["name"] for m in body["dataset"]["measures"]} >= {"Revenue", "Profit"}


def test_follow_ups_use_the_id_instead_of_the_file(client):
    dataset_id = _upload(client).json()["dataset_id"]

    res = client.post("/api/data/analyze", data={"dataset_id": dataset_id, "cleaning": json.dumps({"drop_duplicates": False})})
    assert res.status_code == 200
    assert res.json()["rows"] == 605
    assert res.json()["dataset_id"] == dataset_id

    res = client.post("/api/data/ask", data={"dataset_id": dataset_id, "question": "Which region performs best?"})
    assert res.status_code == 200, res.text
    assert res.json()["answer"]
    again = client.post("/api/data/ask", data={"dataset_id": dataset_id, "question": "Which region performs best?"})
    assert again.json()["source"] == "cache"

    res = client.post("/api/data/export", data={"dataset_id": dataset_id})
    assert res.status_code == 200
    assert "export-cleaned.csv" in res.headers["content-disposition"]
    cleaned = pd.read_csv(io.BytesIO(res.content))
    assert len(cleaned) == 600
    assert cleaned["Revenue"].dtype == float
    assert cleaned["Order Date"].iloc[0] == "2024-09-21"


def test_unknown_or_expired_id_asks_for_the_file_again(client):
    res = client.post("/api/data/analyze", data={"dataset_id": "not-a-real-id"})
    assert res.status_code == 410
    res = client.post("/api/data/ask", data={"dataset_id": "not-a-real-id", "question": "top products?"})
    assert res.status_code == 410


def test_two_users_get_separate_datasets(client):
    a = _upload(client, messy_csv_bytes(n=200, total_row=False, duplicates=0), name="a.csv").json()
    b = _upload(client, messy_csv_bytes(n=300, total_row=False, duplicates=0), name="b.csv").json()
    assert a["dataset_id"] != b["dataset_id"]
    assert client.post("/api/data/analyze", data={"dataset_id": a["dataset_id"]}).json()["rows"] == 200
    assert client.post("/api/data/analyze", data={"dataset_id": b["dataset_id"]}).json()["rows"] == 300
    # The same file uploaded by someone else gets its own id too.
    assert _upload(client, messy_csv_bytes(n=200, total_row=False, duplicates=0), name="a.csv").json()["dataset_id"] != a["dataset_id"]


def test_responses_match_their_declared_schemas(client):
    # /analyze serialises its own JSON (for speed), which skips FastAPI's
    # response validation - so the contract is checked here instead.
    upload = _upload(client).json()
    AnalyzeResponse.model_validate(upload)
    sample = client.post("/api/data/analyze", data={"use_sample": "true", "sample_id": "sales"}).json()
    AnalyzeResponse.model_validate(sample)
    # Nothing is sent that the schema doesn't declare.
    assert set(upload) <= set(AnalyzeResponse.model_fields)
    assert set(sample) <= set(AnalyzeResponse.model_fields)

    answer = client.post("/api/data/ask", data={"dataset_id": upload["dataset_id"], "question": "Which region performs best?"}).json()
    AskResponse.model_validate(answer)


def test_every_response_names_its_request_and_a_crash_can_be_traced(monkeypatch, caplog):
    from fastapi.testclient import TestClient

    from app.main import app
    from app.services import pipeline
    from app.utils.security import general_limiter

    general_limiter._hits.clear()
    with TestClient(app, raise_server_exceptions=False) as client:
        first = client.get("/api/data/limits").headers["x-request-id"]
        second = client.get("/api/data/limits", headers={"X-Request-ID": "chosen-by-caller"}).headers["x-request-id"]
        assert first and second and first != second and second != "chosen-by-caller"

        def crash(_):
            raise RuntimeError("boom")

        monkeypatch.setattr(pipeline, "build_analysis", crash)
        res = client.post("/api/data/analyze", data={"use_sample": "true", "sample_id": "sales"})
        assert res.status_code == 500
        reference = res.json()["reference"]
        assert reference == res.headers["x-request-id"]
        assert "boom" not in res.text  # the cause stays in the log...
        assert reference in caplog.text  # ...under the reference the visitor was given


def test_samples_limits_and_bad_requests(client):
    res = client.post("/api/data/analyze", data={"use_sample": "true", "sample_id": "sales"})
    assert res.status_code == 200
    body = res.json()
    assert body["dataset_id"] is None and body["validation"]["checks"]

    assert client.get("/api/data/limits").json()["max_upload_mb"] == settings.MAX_UPLOAD_MB
    assert client.post("/api/data/analyze").status_code == 400
    assert _upload(client, b"%PDF-1.4", name="x.pdf").status_code == 400
    assert _upload(client, cleaning="{not json").status_code == 400
    assert client.post("/api/data/analyze", data={"use_sample": "true", "sample_id": "nope"}).status_code == 400


def test_oversized_upload_is_rejected(client, monkeypatch):
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 0)
    assert _upload(client).status_code == 413


# ---------------------------------------------------------------- store ----


def _entry(mb: float) -> Entry:
    return Entry(name="f.csv", content_key="k", raw=None, size_mb=mb)


def test_store_evicts_least_recently_used_within_budget():
    s = DatasetStore(budget_mb=100, ttl_seconds=60)
    a, b = s.put(_entry(40)), s.put(_entry(40))
    assert s.get(a) is not None  # touch a, so b is now the oldest
    c = s.put(_entry(40))
    assert s.get(b) is None and s.get(a) is not None and s.get(c) is not None
    assert s.put(_entry(90)) is None  # too big a share of the budget to hold
    assert s.stats()["used_mb"] <= 100


def test_store_expires_idle_entries_and_can_be_disabled():
    s = DatasetStore(budget_mb=100, ttl_seconds=0.05)
    token = s.put(_entry(1))
    assert s.get(token) is not None
    time.sleep(0.1)
    assert s.get(token) is None
    assert DatasetStore(budget_mb=0, ttl_seconds=60).put(_entry(1)) is None


# ----------------------------------------------------------------- gate ----


def test_gate_limits_concurrency_queues_and_sheds_load():
    async def scenario():
        gate = AnalysisGate(max_concurrent=2, max_queued=1, per_client=2, queue_timeout=5)
        running = peak = 0

        def work():
            nonlocal running, peak
            running += 1
            peak = max(peak, running)
            time.sleep(0.15)
            running -= 1
            return "ok"

        tasks = [asyncio.create_task(gate.run(f"client-{i}", work)) for i in range(3)]
        await asyncio.sleep(0.05)  # two running, one queued
        with pytest.raises(Busy) as busy:
            await gate.run("client-9", work)
        assert busy.value.status_code == 503
        assert await asyncio.gather(*tasks) == ["ok"] * 3
        assert peak == 2
        assert gate.stats()["running"] == 0 and gate.stats()["waiting"] == 0

    asyncio.run(scenario())


def test_gate_caps_one_client_and_times_out_the_queue():
    async def scenario():
        gate = AnalysisGate(max_concurrent=1, max_queued=5, per_client=1, queue_timeout=0.05)
        slow = asyncio.create_task(gate.run("alice", time.sleep, 0.3))
        await asyncio.sleep(0.02)
        with pytest.raises(Busy) as mine:
            await gate.run("alice", time.sleep, 0)
        assert mine.value.status_code == 429
        with pytest.raises(Busy) as queued:
            await gate.run("bob", time.sleep, 0)
        assert queued.value.status_code == 503
        await slow
        assert await gate.run("bob", lambda: "ok") == "ok"  # recovers once the slot frees

    asyncio.run(scenario())


def test_event_loop_stays_responsive_during_an_analysis(client):
    """A health check must not wait behind someone else's upload."""
    import threading

    timings = {}

    def big_upload():
        timings["analyze"] = _upload(client, messy_csv_bytes(n=40_000, duplicates=0), name="big.csv").elapsed.total_seconds()

    t = threading.Thread(target=big_upload)
    t.start()
    time.sleep(0.05)
    start = time.perf_counter()
    assert client.get("/health").status_code == 200
    timings["health"] = time.perf_counter() - start
    t.join()
    assert timings["health"] < timings["analyze"] / 2, timings
