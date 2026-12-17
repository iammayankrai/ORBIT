"""Abuse safeguards: who a request is counted against, how long that is
remembered, and deleting an upload on request."""

import time
from collections import deque

from app.config import settings
from app.services import rate_limiter
from app.services.dataset_store import store
from app.utils.security import SlidingWindowLimiter, client_ip
from conftest import messy_csv_bytes


def test_client_ip_is_the_hop_the_proxy_wrote_not_the_one_the_caller_sent():
    # One proxy: it appended the address it saw. Anything before is forged.
    assert client_ip("203.0.113.7", "10.0.0.1", 1) == "203.0.113.7"
    assert client_ip("1.2.3.4, 203.0.113.7", "10.0.0.1", 1) == "203.0.113.7"
    assert client_ip("1.2.3.4, 5.6.7.8, 203.0.113.7", "10.0.0.1", 1) == "203.0.113.7"
    # Two proxies (a CDN in front of the platform's load balancer).
    assert client_ip("1.2.3.4, 203.0.113.7, 172.70.0.9", "10.0.0.1", 2) == "203.0.113.7"
    assert client_ip("203.0.113.7", "10.0.0.1", 2) == "203.0.113.7"  # shorter than expected
    # No proxy: the header is ignored altogether.
    assert client_ip("1.2.3.4", "198.51.100.3", 0) == "198.51.100.3"
    assert client_ip(None, "198.51.100.3", 1) == "198.51.100.3"
    assert client_ip(" , ", None, 1) == "unknown"
    # A header the platform overwrites wins over anything in X-Forwarded-For.
    assert client_ip("1.2.3.4, 203.0.113.7", "10.0.0.1", 1, " 198.51.100.9 ") == "198.51.100.9"
    assert client_ip("1.2.3.4, 203.0.113.7", "10.0.0.1", 1, "  ") == "203.0.113.7"


def test_forged_forwarded_header_does_not_reset_the_daily_question_limit(client, monkeypatch):
    monkeypatch.setattr(settings, "AI_DAILY_LIMIT", 2)
    monkeypatch.setattr(settings, "TRUSTED_PROXY_HOPS", 1)
    monkeypatch.setattr(settings, "CLIENT_IP_HEADER", "")
    rate_limiter._daily_hits.clear()
    questions = ["Which region performs best?", "What are the top products?", "Why did sales decline?"]
    codes = []
    for i, question in enumerate(questions):
        # The proxy appends the real address; the caller rotates what precedes it.
        headers = {"X-Forwarded-For": f"198.51.100.{i}, 203.0.113.7"}
        res = client.post("/api/data/ask", data={"use_sample": "true", "sample_id": "sales", "question": question}, headers=headers)
        codes.append(res.status_code)
    assert codes == [200, 200, 429]
    # Someone else is not affected.
    other = client.post(
        "/api/data/ask",
        data={"use_sample": "true", "sample_id": "sales", "question": questions[2]},
        headers={"X-Forwarded-For": "203.0.113.99"},
    )
    assert other.status_code == 200
    rate_limiter._daily_hits.clear()


def test_request_limiter_forgets_idle_clients():
    limiter = SlidingWindowLimiter(max_requests=2, window_seconds=60)
    assert limiter.allow("a") and limiter.allow("a") and not limiter.allow("a")
    assert limiter.allow("b")
    assert limiter.sweep() == 0  # both still inside the window
    limiter._hits["a"] = deque([time.monotonic() - 120])
    assert limiter.sweep() == 1
    assert set(limiter._hits) == {"b"}
    assert limiter.allow("a")


def test_daily_limit_table_forgets_clients_after_a_day(monkeypatch):
    monkeypatch.setattr(settings, "AI_DAILY_LIMIT", 1)
    rate_limiter._daily_hits.clear()
    assert not rate_limiter.is_rate_limited("never-seen")
    assert "never-seen" not in rate_limiter._daily_hits  # asking must not create an entry

    token = rate_limiter.reserve_hit("x")
    assert token is not None and rate_limiter.reserve_hit("x") is None
    rate_limiter.release_hit("x", token)
    assert "x" not in rate_limiter._daily_hits

    rate_limiter._daily_hits["old"] = deque([time.time() - 90_000])
    rate_limiter._daily_hits["recent"] = deque([time.time()])
    rate_limiter.sweep()
    assert set(rate_limiter._daily_hits) == {"recent"}
    assert rate_limiter.reserve_hit("old") is not None  # a day later the allowance is back
    rate_limiter._daily_hits.clear()


def test_a_zero_daily_limit_allows_nothing(monkeypatch):
    monkeypatch.setattr(settings, "AI_DAILY_LIMIT", 0)
    rate_limiter._daily_hits.clear()
    assert rate_limiter.reserve_hit("anyone") is None
    assert not rate_limiter._daily_hits


def test_forget_deletes_the_upload_from_memory_and_disk(client):
    res = client.post("/api/data/analyze", files={"file": ("export.csv", messy_csv_bytes(), "text/csv")})
    dataset_id = res.json()["dataset_id"]
    assert store.blobs.stats()["datasets"] == 1

    assert client.post("/api/data/forget", data={"dataset_id": dataset_id}).json() == {"deleted": True}
    assert store.get(dataset_id) is None
    assert store.blobs.stats()["datasets"] == 0
    assert not any(store.blobs._blobs.iterdir())
    assert client.post("/api/data/analyze", data={"dataset_id": dataset_id}).status_code == 410

    # Unknown ids get the same answer: nothing to learn by probing.
    assert client.post("/api/data/forget", data={"dataset_id": "not-a-real-id"}).json() == {"deleted": True}
    assert client.post("/api/data/forget").status_code == 422
