import io

import numpy as np
import pandas as pd
import pytest

from app.config import settings
from app.services import ingest, kpi_validation, pipeline
from conftest import messy_csv_bytes


def _analyse(data: bytes | None = None, options=None, name="export.csv"):
    raw = ingest.load(io.BytesIO(data or messy_csv_bytes()), name)
    prepared = pipeline.prepare(raw, name, options)
    return prepared, pipeline.build_analysis(prepared)


def _issue(result, kind, column=None):
    return next((i for i in result["quality"]["issues"] if i["kind"] == kind and (column is None or i["column"] == column)), None)


def _check(result, check_id):
    return next((c for c in result["validation"]["checks"] if c["id"] == check_id), None)


def test_cleaning_raises_the_score_and_every_issue_is_accounted_for():
    _, result = _analyse()
    health = result["health"]
    assert health["score"] > health["score_before"]
    assert {d["id"] for d in health["dimensions"]} == {"completeness", "validity", "uniqueness", "consistency"}
    assert health["issues_open"] + health["issues_fixed"] == len(result["quality"]["issues"])

    assert _issue(result, "numbers_as_text", "Revenue")["status"] == "fixed"
    assert _issue(result, "total_rows")["status"] == "fixed"
    assert _issue(result, "duplicate_rows")["status"] == "fixed"
    assert _issue(result, "invalid_values", "Revenue")["status"] == "open"
    typo = _issue(result, "similar_labels", "Product")
    assert typo["status"] == "open" and typo["fix"] == "merge_similar_labels"
    # Open issues are listed before fixed ones.
    statuses = [i["status"] for i in result["quality"]["issues"]]
    assert statuses == sorted(statuses, key=lambda s: s != "open")


def test_switching_a_step_off_turns_its_findings_into_open_issues():
    _, default = _analyse()
    _, result = _analyse(options={"remove_total_rows": False, "drop_duplicates": False})
    assert _issue(result, "total_rows")["status"] == "open"
    assert _issue(result, "duplicate_rows")["status"] == "open"
    assert result["health"]["score"] < default["health"]["score"]
    assert _check(result, "duplicates")["status"] == "warn"


def test_kpi_values_are_exact_and_recomputed():
    prepared, result = _analyse()
    validation = result["validation"]
    assert _check(result, "recompute")["status"] == "pass"
    by_name = {m["name"]: m for m in validation["measures"]}
    revenue = by_name["Revenue"]
    assert revenue["agg"] == "sum" and revenue["rows_blank"] == 1
    assert revenue["value"] == float(prepared.df["Revenue"].sum())
    # Unit Price is Revenue / Quantity on every row, so it is a weighted
    # ratio of totals - over the rows where both are present.
    price = by_name["Unit Price"]
    assert price["agg"] == "ratio" and price["formula"] == "Revenue ÷ Quantity"
    both = prepared.df["Revenue"].notna() & prepared.df["Quantity"].notna()
    assert price["value"] == pytest.approx(prepared.df.loc[both, "Revenue"].sum() / prepared.df.loc[both, "Quantity"].sum())


def test_broken_arithmetic_and_dominant_rows_are_flagged():
    _, result = _analyse()
    identity = _check(result, "identity_profit")
    assert identity["status"] == "warn" and "1 does not reconcile" in identity["detail"]
    assert result["validation"]["status"] == "warn"


def test_clean_data_passes_everything():
    n = 400
    rng = np.random.default_rng(1)
    qty = rng.integers(1, 9, n)
    price = rng.choice([10.0, 20.0, 30.0], n)
    df = pd.DataFrame(
        {
            "Order ID": [f"A{i}" for i in range(n)],
            "Date": pd.date_range("2024-01-01", "2024-12-31", periods=n).strftime("%Y-%m-%d"),
            "Region": rng.choice(["North", "South", "East"], n),
            "Quantity": qty,
            "Unit Price": price,
            "Revenue": qty * price,
        }
    )
    _, result = _analyse(df.to_csv(index=False).encode(), name="clean.csv")
    assert result["validation"]["status"] == "pass", result["validation"]["checks"]
    assert result["validation"]["confidence"] == "high"
    assert _check(result, "identity_revenue")["status"] == "pass"
    assert result["health"]["score"] >= 99
    assert all(i["status"] == "fixed" for i in result["quality"]["issues"])


def test_blank_categories_dates_and_partial_months_are_explained():
    n = 300
    df = pd.DataFrame(
        {
            "Date": pd.date_range("2024-01-01", "2024-06-12", periods=n).strftime("%Y-%m-%d"),
            "Region": ["North", "South", None] * 100,
            "Sales": [100.0, 150.0, 200.0] * 100,
        }
    )
    df.loc[:19, "Date"] = None
    df = df[~df["Date"].fillna("").str.startswith("2024-03")]  # a month with no data
    _, result = _analyse(df.to_csv(index=False).encode(), name="gaps.csv")
    assert _check(result, "breakdowns")["status"] == "warn"
    assert _check(result, "timeline")["status"] == "warn"
    assert _check(result, "partial_period")["status"] == "warn"
    assert "Mar 2024" in _check(result, "gaps")["detail"]


def test_truncation_fails_coverage(monkeypatch):
    monkeypatch.setattr(settings, "MAX_ROWS", 1_000)
    df = pd.DataFrame({"Region": ["N", "S"] * 1_500, "Sales": range(3_000)})
    _, result = _analyse(df.to_csv(index=False).encode(), name="big.csv")
    assert _check(result, "coverage")["status"] == "fail"
    assert _issue(result, "truncated")["severity"] == "high"
    assert result["ingest"]["truncated"] is True


def test_large_file_is_summarised_and_validation_stays_exact(monkeypatch):
    monkeypatch.setattr(settings, "MAX_DASHBOARD_ROWS", 2_000)
    df = pd.DataFrame({"Region": ["N", "S", "E"] * 3_000, "Sales": np.arange(9_000, dtype=float)})
    prepared, result = _analyse(df.to_csv(index=False).encode(), name="s.csv")
    assert result["dataset"]["sampled"] is False and result["dataset"]["n"] == 3
    assert result["dataset"]["total_rows"] == 9_000
    assert result["validation"]["measures"][0]["value"] == float(df["Sales"].sum())
    # Few category combinations: summarised, so the dashboard is exact.
    assert result["dataset"]["mode"] == "summarised"
    assert _check(result, "sampling")["status"] == "pass"


def test_snapshot_measures_use_the_latest_date():
    df = pd.DataFrame(
        {
            "Date": pd.to_datetime(["2024-01-31", "2024-01-31", "2024-02-29", "2024-02-29"]),
            "Stock Qty": [10.0, 20.0, 5.0, 7.0],
        }
    )
    value, rows = kpi_validation.measure_value(df, "Stock Qty", "snapshot", "Date")
    assert (value, rows) == (12.0, 2)
    assert kpi_validation._independent_value(df, "Stock Qty", "snapshot", "Date") == 12.0
