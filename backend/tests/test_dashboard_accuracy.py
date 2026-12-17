"""The numbers on the dashboard are computed in the browser (cube.js). These
tests run that exact code under Node and check every KPI, period-over-period
change, breakdown, row count and date window it produces against an
independent pandas calculation on the full cleaned data.

Skipped when Node isn't installed.
"""

import io
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.config import settings
from app.services import data_analysis_service as das
from app.services import ingest, periods, pipeline
from conftest import messy_frame

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")
RUNNER = Path(__file__).with_name("dashboard_engine.mjs")
EPOCH = pd.Timestamp("1970-01-01")
DAY = lambda n: EPOCH + pd.Timedelta(days=int(n))  # noqa: E731


def _truth(df: pd.DataFrame, name: str, meta: dict, date: str | None) -> float:
    if meta["agg"] == "ratio":
        a, b = pd.to_numeric(df[meta["num"]], errors="coerce"), pd.to_numeric(df[meta["den"]], errors="coerce")
        ok = a.notna() & b.notna()
        return meta["factor"] * a[ok].sum() / b[ok].sum() if b[ok].sum() else 0.0
    v = pd.to_numeric(df[name], errors="coerce")
    if meta["agg"] == "snapshot":
        days = df[date].dt.normalize()
        ok = v.notna() & days.notna()
        return float(v[ok & (days == days[ok].max())].sum()) if ok.any() else 0.0
    if meta["agg"] == "avg":
        return float(v.mean()) if v.notna().any() else 0.0
    return float(v.sum())


def _run(tmp_path: Path, prepared: dict[str, pipeline.Prepared]) -> dict:
    for name, p in prepared.items():
        payload = das.build_dataset_payload(p.df, p.schema, measure_meta=p.measure_meta)
        (tmp_path / f"{name}.json").write_text(json.dumps(payload))
    res = subprocess.run([NODE, str(RUNNER), str(tmp_path), *prepared], capture_output=True, text=True, timeout=300, check=True)
    return json.loads(res.stdout)


def _check(p: pipeline.Prepared, eng: dict, tol: float) -> list[str]:
    """Every discrepancy between the engine and the truth, as text."""
    df, date, meta = p.df, p.schema.date_column, p.measure_meta
    problems: list[str] = []
    g = periods.grid(df[date]) if date else None
    day = ((df[date].dt.normalize() - EPOCH) // pd.Timedelta(days=1)) if date else None

    def close(a, b):
        return a is not None and b is not None and abs(a - b) <= tol * max(abs(b), 1.0)

    if g is not None:
        py_default = periods.default_window(g)
        js_default = [DAY(x) for x in eng["default"]] if eng["default"] else None
        if (list(py_default) if py_default else None) != js_default:
            problems.append(f"default window: browser {js_default} vs server {py_default}")
        for preset in eng["presets"]:
            if not preset["range"]:
                continue
            want = {"12m": 12, "6m": 6, "3m": 3, "1m": 1}[preset["id"]]
            lo, hi = DAY(preset["range"][0]), DAY(preset["range"][1])
            inside = g.stamps[(g.stamps >= lo) & (g.stamps <= hi)]
            got = len({(t.year, t.month) for t in inside}) if g.is_periodic else periods.month_index(hi) - periods.month_index(lo) + int(lo.day == 1)
            if got != want:
                problems.append(f"preset {preset['id']} covers {got} months ({lo.date()}..{hi.date()})")

    for s in eng["scenarios"]:
        base = pd.Series(True, index=df.index)
        for col, vals in s["dimFilter"].items():
            base &= df[col].astype(str).isin(vals)
        cur = base & day.between(*s["range"]) if s["range"] else base
        if not close(s["rows"], float(cur.sum())):
            problems.append(f"{s['id']}: row count {s['rows']} vs {int(cur.sum())}")

        prior = None
        if g is not None:
            lo, hi = (DAY(x) for x in s["range"]) if s["range"] else (g.first, g.last)
            pw = periods.prior_window(g, lo, hi)
            if g.is_periodic and pw:
                # Independently of periods.py: as many monthly stamps, immediately before.
                inside = g.stamps[(g.stamps >= lo) & (g.stamps <= hi)]
                before = g.stamps[g.stamps < inside[0]]
                expected = before[-len(inside):] if len(before) >= len(inside) else None
                got = g.stamps[(g.stamps >= pw[0]) & (g.stamps <= pw[1])]
                if expected is not None and list(got) != list(expected):
                    problems.append(f"{s['id']}: prior period holds {len(got)} periods, current {len(inside)}")
            browser_prior = [DAY(x) for x in s["prior"]["range"]] if s["prior"] else None
            if pw and browser_prior != [pw[0], pw[1]]:
                problems.append(f"{s['id']}: browser prior {browser_prior} vs server {pw[:2]}")
            if pw and pw[2] >= periods.MIN_COVERAGE:
                prior = base & df[date].dt.normalize().between(pw[0], pw[1])

        for m in s["measures"]:
            want = _truth(df[cur], m["name"], meta[m["name"]], date)
            if not close(m["current"], want):
                problems.append(f"{s['id']}: {m['name']} = {m['current']} vs {want}")
            if prior is not None:
                before = _truth(df[prior], m["name"], meta[m["name"]], date)
                if before and not close(m["prior"], before):
                    problems.append(f"{s['id']}: {m['name']} previous period = {m['prior']} vs {before}")
            elif m["prior"] is not None:
                problems.append(f"{s['id']}: {m['name']} compared with a period the data doesn't cover")

        if s["breakdown"]:
            dim = s["breakdown"]["dim"]
            keys = df.loc[cur, dim].astype(object).where(df.loc[cur, dim].notna(), "(blank)").astype(str)
            for grp in s["breakdown"]["groups"]:
                truth = {k: _truth(sub, grp["measure"], meta[grp["measure"]], date) for k, sub in df[cur].groupby(keys)}
                for gname, value in grp["rows"]:
                    if not close(value, truth.get(gname)):
                        problems.append(f"{s['id']}: {grp['measure']} for {dim}={gname} = {value} vs {truth.get(gname)}")
    return problems


def test_demo_dashboards_match_pandas_exactly(tmp_path):
    prepared = {sid: pipeline.prepare(pipeline.sample_load_result(sid), sid, None, das.sample_date_column(sid)) for sid in das.SAMPLE_DATASETS}
    engine = _run(tmp_path, prepared)
    problems = {name: _check(p, engine[name], tol=1e-9) for name, p in prepared.items()}
    assert not any(problems.values()), json.dumps(problems, indent=1)
    assert prepared["procurement"].measure_meta["Unit Price"]["agg"] == "ratio"


def test_large_file_is_summarised_and_still_exact(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "MAX_DASHBOARD_ROWS", 20_000)
    df = messy_frame(40_000)
    df["Product"] = ["Laptop", "Phone"] * 20_000  # at most 365 x 4 x 2 x 5 combinations
    # Rows cycling through cities in a fixed order: the pattern that made
    # every-Nth-row sampling land on the same few.
    df["City"] = ["Mumbai", "Delhi", "Pune", "Chennai", "Kolkata"] * 8_000
    raw = ingest.load(io.BytesIO(df.to_csv(index=False).encode()), "big.csv")
    prepared = {"big": pipeline.prepare(raw, "big.csv")}
    engine = _run(tmp_path, prepared)
    assert engine["big"]["mode"] == "summarised"
    assert not _check(prepared["big"], engine["big"], tol=1e-9)


def test_unsummarisable_file_falls_back_to_an_unbiased_sample(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "MAX_DASHBOARD_ROWS", 5_000)
    df = messy_frame(40_000)
    df["City"] = ["Mumbai", "Delhi", "Pune", "Chennai", "Kolkata"] * 8_000
    df["Store"] = [f"Store {i % 997}" for i in range(len(df))]
    raw = ingest.load(io.BytesIO(df.to_csv(index=False).encode()), "wide.csv")
    prepared = {"wide": pipeline.prepare(raw, "wide.csv")}
    engine = _run(tmp_path, prepared)
    assert engine["wide"]["mode"] == "sampled"
    # Estimates, but unbiased: a one-city slice lands within a few percent
    # (every-Nth-row sampling was off by ~70% here).
    city = next(s for s in engine["wide"]["scenarios"] if "City" in s["dimFilter"])
    cur = prepared["wide"].df["City"].isin(city["dimFilter"]["City"])
    days = (prepared["wide"].df["Order Date"].dt.normalize() - EPOCH).dt.days
    cur &= days.between(*city["range"])
    revenue = next(m for m in city["measures"] if m["name"] == "Revenue")
    truth = prepared["wide"].df.loc[cur, "Revenue"].sum()
    assert abs(revenue["current"] - truth) / truth < 0.08


def test_partial_weeks_at_the_edges_are_flagged(tmp_path):
    n = 400
    df = pd.DataFrame(
        {
            # Wednesday 3 Jan 2024 .. Wednesday 25 Dec 2024: the first week is
            # missing Mon-Tue and the last Thu-Sun, so both are partial.
            "Date": pd.date_range("2024-01-03", "2024-12-25", periods=n).strftime("%Y-%m-%d"),
            "Region": ["North", "South"] * (n // 2),
            "Sales": np.arange(n, dtype=float),
        }
    )
    raw = ingest.load(io.BytesIO(df.to_csv(index=False).encode()), "p.csv")
    prepared = {"p": pipeline.prepare(raw, "p.csv")}
    everything = next(s for s in _run(tmp_path, prepared)["p"]["scenarios"] if s["id"] == "preset-all")
    flagged = [DAY(k).date().isoformat() for k in everything["partial"]]
    assert flagged == ["2024-01-01", "2024-12-23"]

    # Weekday-only data: a week ending on Friday is complete.
    weekdays = pd.bdate_range("2024-01-01", "2024-12-27")
    df = pd.DataFrame({"Date": weekdays.strftime("%Y-%m-%d"), "Region": "North", "Sales": 1.0})
    raw = ingest.load(io.BytesIO(df.to_csv(index=False).encode()), "w.csv")
    everything = next(s for s in _run(tmp_path, {"w": pipeline.prepare(raw, "w.csv")})["w"]["scenarios"] if s["id"] == "preset-all")
    assert everything["partial"] == []


def test_file_without_dates(tmp_path):
    df = pd.DataFrame({"Region": ["North", "South", "East"] * 50, "Product": ["A", "B"] * 75, "Sales": np.arange(150, dtype=float)})
    raw = ingest.load(io.BytesIO(df.to_csv(index=False).encode()), "nodate.csv")
    prepared = {"nodate": pipeline.prepare(raw, "nodate.csv")}
    engine = _run(tmp_path, prepared)
    assert engine["nodate"]["default"] is None and engine["nodate"]["presets"] == []
    assert not _check(prepared["nodate"], engine["nodate"], tol=1e-9)


def test_period_windows_python_side():
    stamps = pd.Series(pd.date_range("2024-01-31", "2025-12-31", freq="ME"))
    g = periods.grid(stamps)
    assert g.is_periodic and g.period_months == 1
    assert periods.default_window(g) == (pd.Timestamp("2025-01-01"), pd.Timestamp("2025-12-31"))
    # 6 monthly snapshots are compared with the 6 before - never 7.
    plo, phi, cov = periods.prior_window(g, pd.Timestamp("2025-07-01"), pd.Timestamp("2025-12-31"))
    assert (plo, phi, cov) == (pd.Timestamp("2025-01-01"), pd.Timestamp("2025-06-30"), 1.0)

    daily = periods.grid(pd.Series(pd.date_range("2023-01-01", "2025-12-31")))
    assert periods.prior_window(daily, pd.Timestamp("2025-10-01"), pd.Timestamp("2025-12-31"))[:2] == (pd.Timestamp("2025-07-01"), pd.Timestamp("2025-09-30"))
    assert periods.prior_window(daily, pd.Timestamp("2025-03-01"), pd.Timestamp("2025-03-31"))[:2] == (pd.Timestamp("2025-02-01"), pd.Timestamp("2025-02-28"))
    assert periods.prior_window(daily, pd.Timestamp("2025-12-10"), pd.Timestamp("2025-12-16"))[:2] == (pd.Timestamp("2025-12-03"), pd.Timestamp("2025-12-09"))
    assert periods.shift_months(pd.Timestamp("2024-03-31"), -1) == pd.Timestamp("2024-02-29")
    assert periods.shift_months(pd.Timestamp("2024-03-15"), -13) == pd.Timestamp("2023-02-15")


def test_ask_ai_compares_the_same_periods_as_the_dashboard():
    from app.services import ai_service

    p = pipeline.prepare(pipeline.sample_load_result("sales"), "sales", None, das.sample_date_column("sales"))
    answer = ai_service.ask(p.df, p.schema, "Why did sales decline?")
    assert "Jan 2025 – Dec 2025" in answer["basis"] and "Jan 2024 – Dec 2024" in answer["basis"]
    labels = [m["label"] for m in answer["metrics"]]
    assert labels[:2] == ["Sales, Jan 2024 – Dec 2024", "Sales, Jan 2025 – Dec 2025"]
    # Manufacturing: Ask AI talks about what was produced, not the plan.
    m = pipeline.prepare(pipeline.sample_load_result("manufacturing"), "m", None, das.sample_date_column("manufacturing"))
    assert das.primary_measure(m.schema).name == "Produced Qty"
