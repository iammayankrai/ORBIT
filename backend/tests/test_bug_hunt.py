"""Regression tests for bugs found by fuzzing uploads and by code review."""

import io
import threading

import numpy as np
import pandas as pd
import pytest

from app.config import settings
from app.services import ai_service, cleaning, ingest, periods, pipeline, rate_limiter
from app.services import data_analysis_service as das


def _prepare(data: bytes, name: str = "f.csv", options=None) -> pipeline.Prepared:
    return pipeline.prepare(ingest.load(io.BytesIO(data), name), name, options)


def _check(result, check_id):
    return next((c for c in result["validation"]["checks"] if c["id"] == check_id), None)


# ---- silent wrong numbers -----------------------------------------------------------


def test_european_decimal_commas_are_read_as_decimals():
    data = "Datum;Region;Umsatz\n01.02.2024;Nord;1.234,50\n02.02.2024;Süd;2.000,00\n03.02.2024;Ost;3,25\n".encode("cp1252")
    p = _prepare(data)
    assert p.df["Umsatz"].tolist() == [1234.5, 2000.0, 3.25]
    step = next(s for s in p.cleaning["steps"] if s["id"] == "parse_numbers")
    assert "comma as the decimal separator" in step["details"][0]["note"]


def test_us_and_ambiguous_numbers_are_unchanged():
    p = _prepare(b'Region,Amount,Rate\nA,"1,234",1.5\nB,"12,345.50",2.25\nC,"1,234,567",3\nD,3.25,4\n')
    assert p.df["Amount"].tolist() == [1234.0, 12345.5, 1234567.0, 3.25]
    assert cleaning.uses_decimal_comma(["1,234", "12,345"]) is False  # could be either: left as thousands


@pytest.mark.parametrize("freq,col", [("QE", "Quarter"), ("YE", "Year Date")])
def test_quarterly_and_yearly_data_is_not_reported_as_having_gaps(freq, col):
    d = pd.date_range("2016-03-31", "2025-12-31", freq=freq)
    df = pd.DataFrame({col: d.strftime("%Y-%m-%d"), "Revenue": np.arange(len(d)) + 1.0, "Region": "A"})
    result = pipeline.build_analysis(_prepare(df.to_csv(index=False).encode()))
    assert _check(result, "gaps")["status"] == "pass"
    # ...but a genuinely missing quarter still is.
    d = d.delete(5)
    df = pd.DataFrame({col: d.strftime("%Y-%m-%d"), "Revenue": np.arange(len(d)) + 1.0, "Region": "A"})
    if freq == "QE":
        result = pipeline.build_analysis(_prepare(df.to_csv(index=False).encode()))
        assert _check(result, "gaps")["status"] == "warn" and "quarter" in _check(result, "gaps")["detail"]


# ---- crashes ------------------------------------------------------------------------


def test_true_false_column_is_a_category():
    df = pd.DataFrame({"Region": ["A", "B"] * 20, "Active": [True, False] * 20, "Sales": np.arange(40.0)})
    p = _prepare(df.to_csv(index=False).encode())
    assert "Active" in [d.name for d in p.schema.dimensions]
    pipeline.build_analysis(p)


def test_infinite_values_are_treated_as_blank():
    raw = ingest.load(io.BytesIO(b"Date,Region,Sales\n2024-01-01,N,inf\n2024-02-01,S,1e308\n2024-03-01,E,-1e308\n2024-04-01,W,5\n"), "i.csv")
    assert raw.df["Sales"].isna().sum() == 1 and any("infinite" in n for n in raw.meta["notes"])
    pipeline.build_analysis(pipeline.prepare(raw, "i.csv"))


@pytest.mark.parametrize("options", [None, {"parse_dates": False}])
def test_mixed_time_zone_offsets_keep_local_times(options):
    data = b"Timestamp,Region,Sales\n2024-01-01T10:00:00+05:30,N,1\n2024-01-02T10:00:00Z,S,2\n2024-01-03T23:30:00-08:00,E,3\n2024-01-04T00:00:00+00:00,W,4\n"
    p = _prepare(data, options=options)
    assert p.schema.date_column == "Timestamp"
    assert [str(t) for t in p.df["Timestamp"]] == ["2024-01-01 10:00:00", "2024-01-02 10:00:00", "2024-01-03 23:30:00", "2024-01-04 00:00:00"]
    pipeline.build_analysis(p)


# ---- review findings ----------------------------------------------------------------


def test_rate_limit_cannot_be_exceeded_by_concurrent_questions(monkeypatch):
    monkeypatch.setattr(settings, "AI_DAILY_LIMIT", 5)
    key = "concurrent-client"
    rate_limiter._daily_hits.pop(key, None)
    granted, start = [], threading.Barrier(20)

    def ask():
        start.wait()
        granted.append(rate_limiter.reserve_hit(key))

    threads = [threading.Thread(target=ask) for _ in range(20)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sum(g is not None for g in granted) == 5
    rate_limiter.release_hit(key, next(g for g in granted if g is not None))
    assert rate_limiter.reserve_hit(key) is not None


def test_answer_cache_survives_concurrent_writes(monkeypatch):
    monkeypatch.setattr(rate_limiter, "_MAX_CACHE_ENTRIES", 50)

    def fill(n):
        for i in range(2_000):
            rate_limiter.cache_answer(f"{n}-{i}", {"a": i})

    threads = [threading.Thread(target=fill, args=(n,)) for n in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]  # used to raise "dictionary changed size during iteration"
    assert len(rate_limiter._answer_cache) <= 50


def test_timeline_prefers_the_event_date_over_due_dates():
    df = pd.DataFrame(
        {
            "Due Date": pd.date_range("2024-02-01", periods=40).strftime("%Y-%m-%d"),
            "Calendar Date": pd.date_range("2024-01-01", periods=40).strftime("%Y-%m-%d"),
            "Spend": np.arange(40.0),
        }
    )
    assert _prepare(df.to_csv(index=False).encode()).schema.date_column == "Calendar Date"


def test_wide_excel_sheet_is_capped_by_cells_while_reading(monkeypatch):
    monkeypatch.setattr(settings, "MAX_CELLS", 40_000)
    buf = io.BytesIO()
    pd.DataFrame(np.arange(3_000 * 40).reshape(3_000, 40), columns=[f"C{i}" for i in range(40)]).to_excel(buf, index=False)
    parsed = []
    real_parse = pd.ExcelFile.parse

    def spy(self, *args, **kwargs):
        frame = real_parse(self, *args, **kwargs)
        parsed.append(len(frame))
        return frame

    monkeypatch.setattr(pd.ExcelFile, "parse", spy)
    raw = ingest.load(buf, "wide.xlsx")
    assert len(raw.df) == 1_000 and raw.meta["truncated"] is True
    assert max(parsed) <= 1_000 + 42  # never read the whole 3,000-row sheet


def test_short_files_get_no_period_comparison_anywhere():
    d = pd.date_range("2024-01-01", "2024-01-30")
    df = pd.DataFrame({"Date": d.strftime("%Y-%m-%d"), "Region": ["North", "South", "East"] * 10, "Sales": np.arange(30.0) + 1})
    p = _prepare(df.to_csv(index=False).encode())
    assert periods.current_and_prior(p.df["Date"]) is None
    answer = ai_service.ask(p.df, p.schema, "Why did sales decline?")
    assert answer["intent"] == "fallback" and "compared" not in answer["answer"].lower()


def test_expired_dataset_id_is_refreshed_on_reupload(client):
    from conftest import messy_csv_bytes

    data = messy_csv_bytes()
    files = {"file": ("e.csv", data, "text/csv")}
    res = client.post("/api/data/ask", files=files, data={"dataset_id": "expired", "question": "Which region performs best?"})
    assert res.status_code == 410  # the client then re-sends the file...
    res = client.post("/api/data/ask", files=files, data={"question": "Which region performs best?"})
    new_id = res.json()["dataset_id"]
    assert new_id  # ...and gets an id to use from then on
    again = client.post("/api/data/ask", data={"dataset_id": new_id, "question": "What are my top products?"})
    assert again.status_code == 200 and again.json().get("dataset_id") is None
    export = client.post("/api/data/export", files={"file": ("e.csv", data, "text/csv")})
    assert export.headers.get("x-dataset-id")
