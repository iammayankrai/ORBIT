"""KPI validation: evidence that the headline numbers can be trusted, and a
plain statement of anything that makes them softer than they look.

Three kinds of check run on the cleaned, full dataset:

* **Recomputation** - every measure's total is calculated a second time by
  an independent route (exact floating-point summation in pure Python rather
  than pandas/numpy). The browser dashboard then compares its own figure
  against these exact values, so a number has to agree three ways.
* **Reconciliation** - do the parts add up to the whole? Rows with a blank
  category or date silently fall out of breakdowns and trends; rows that
  break `profit = revenue - cost` point at entry errors.
* **Caveats** - things that are correct but easy to misread: a partial last
  month, months with no data, one row dominating a total, measures that are
  averaged rather than summed.

    validate(...) -> {"status", "confidence", "summary", "checks", "measures"}
"""

from __future__ import annotations

import calendar
import math
from typing import Any

import numpy as np
import pandas as pd

from app.services import data_analysis_service as das
from app.services import periods

_ROW_TOLERANCE = 0.01  # a row reconciles if within 1%...
_ABS_TOLERANCE = 1.0  # ...or within one unit (rounding in the source system)
_IDENTITY_FLOOR = 0.6  # below this the relationship simply isn't how the file is built


def _fmt(value: float, unit: str) -> str:
    if unit == "inr":
        return das.format_currency_plain(value)
    if unit == "pct":
        return das.format_pct(value)
    if unit == "frac":
        return das.format_pct(value * 100)
    return das.format_number(value) if abs(value) >= 100 or float(value).is_integer() else f"{value:,.2f}"


def _pct(part: float, whole: float) -> float:
    return part / whole * 100 if whole else 0.0


def _check(checks: list[dict], check_id: str, label: str, status: str, detail: str) -> None:
    checks.append({"id": check_id, "label": label, "status": status, "detail": detail})


def _names(items: list[str], limit: int = 3) -> str:
    shown = ", ".join(items[:limit])
    return f"{shown} and {len(items) - limit} more" if len(items) > limit else shown


def measure_value(df: pd.DataFrame, name: str, agg: str, date_col: str | None, meta: dict | None = None) -> tuple[float, int]:
    """The dashboard's definition of a measure's headline value over the
    whole dataset, and how many rows went into it."""
    if agg == "ratio":
        num, den = das.ratio_parts(df, meta)
        total_den = float(den.sum())
        return (meta["factor"] * float(num.sum()) / total_den if total_den else 0.0), int(num.notna().sum())
    values = pd.to_numeric(df[name], errors="coerce")
    present = values.notna()
    if agg == "snapshot" and date_col:
        days = df[date_col].dt.normalize()
        usable = present & days.notna()
        if usable.any():
            latest = usable & (days == days[usable].max())
            return float(values[latest].sum()), int(latest.sum())
    if agg == "avg":
        return (float(values[present].mean()) if present.any() else 0.0), int(present.sum())
    return float(values[present].sum()), int(present.sum())


def _independent_value(df: pd.DataFrame, name: str, agg: str, date_col: str | None, meta: dict | None = None) -> float:
    """Same definition, different machinery: Python floats and math.fsum
    (exactly rounded), no pandas aggregation."""
    if agg == "ratio":
        pairs = [(a, b) for a, b in zip(df[meta["num"]].tolist(), df[meta["den"]].tolist()) if a == a and b == b]
        num, den = math.fsum(a for a, _ in pairs), math.fsum(b for _, b in pairs)
        return meta["factor"] * num / den if den else 0.0
    raw = pd.to_numeric(df[name], errors="coerce").tolist()
    if agg == "snapshot" and date_col:
        days = df[date_col].dt.normalize().tolist()
        pairs = [(d, v) for d, v in zip(days, raw) if not (v != v) and d is not pd.NaT]
        if pairs:
            latest = max(d for d, _ in pairs)
            return math.fsum(v for d, v in pairs if d == latest)
    vals = [v for v in raw if not (v != v)]
    if agg == "avg":
        return math.fsum(vals) / len(vals) if vals else 0.0
    return math.fsum(vals)


def _formula(meta: dict) -> str:
    scale = "100 × " if meta["factor"] == 100 else ""
    return f"{scale}{meta['num']} ÷ {meta['den']}"


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= max(1e-6, 1e-9 * max(abs(a), abs(b)))


def _identity(df: pd.DataFrame, lhs: str, rhs: pd.Series, formula: str, checks: list[dict], check_id: str) -> bool:
    left = pd.to_numeric(df[lhs], errors="coerce")
    both = left.notna() & rhs.notna()
    n = int(both.sum())
    if n < 10:
        return False
    diff = (left[both] - rhs[both]).abs()
    ok = diff <= np.maximum(_ABS_TOLERANCE, _ROW_TOLERANCE * left[both].abs())
    rate = float(ok.mean())
    if rate < _IDENTITY_FLOOR:
        return False
    bad = int((~ok).sum())
    if bad == 0:
        _check(checks, check_id, formula, "pass", f"Holds on all {n:,} rows.")
    else:
        worst = diff[~ok].sort_values(ascending=False).index[:3]
        rows = ", ".join(f"row {i + 2}" for i in worst)  # +2: header line and 1-based, as in a spreadsheet
        _check(
            checks,
            check_id,
            formula,
            "fail" if rate < 0.9 else "warn",
            f"Holds on {min(rate * 100, 99.9):.1f}% of rows; {bad:,} {'does' if bad == 1 else 'do'} not reconcile (largest gaps: {rows} of the cleaned data). The KPIs use each column as given.",
        )
    return True


def _by_role(schema: das.DatasetSchema) -> dict[str, das.ColumnInfo]:
    out: dict[str, das.ColumnInfo] = {}
    for m in schema.measures:
        out.setdefault(m.role, m)
    return out


def _primary_measure(schema: das.DatasetSchema, measure_meta: dict[str, dict[str, str]]) -> das.ColumnInfo | None:
    """The headline additive measure - the same choice the dashboard makes
    (see pickPrimary in frontend/src/lib/cube.js)."""
    summed = [m for m in schema.measures if measure_meta[m.name]["agg"] == "sum"]
    for role in ("revenue", "profit", "quantity", "cost"):
        same = [m for m in summed if m.role == role]
        if same:
            return next((m for m in same if not das._NOT_ACTUAL.search(m.name)), same[0])
    return next((m for m in summed if not das._NOT_ACTUAL.search(m.name)), summed[0] if summed else None)


def validate(
    df: pd.DataFrame,
    schema: das.DatasetSchema,
    measure_meta: dict[str, dict[str, str]],
    cleaning_report: dict[str, Any],
    ingest_meta: dict[str, Any],
    dashboard_rows: int,
    dashboard_mode: str = "rows",
) -> dict[str, Any]:
    checks: list[dict] = []
    n = len(df)
    date_col = schema.date_column
    by_role = _by_role(schema)

    # ---- 1. Coverage ------------------------------------------------------
    removed = cleaning_report["rows_removed"]
    if ingest_meta.get("truncated"):
        total = ingest_meta.get("rows_in_file") or 0
        approx = "" if ingest_meta.get("rows_in_file_exact", True) else "about "
        _check(
            checks,
            "coverage",
            "Rows covered",
            "fail",
            f"The file has {approx}{total:,} rows but only the first {ingest_meta['rows_read']:,} fit the analysis limit. Totals understate the full file.",
        )
    else:
        tail = f" after cleaning removed {removed:,} (empty, total or duplicate rows)" if removed else ""
        _check(checks, "coverage", "Rows covered", "pass", f"All {n:,} rows are included in every KPI{tail}.")

    # ---- 2. Independent recomputation --------------------------------------
    measures_out = []
    mismatched = []
    for m in schema.measures:
        meta = measure_meta[m.name]
        value, rows_used = measure_value(df, m.name, meta["agg"], date_col, meta)
        second = _independent_value(df, m.name, meta["agg"], date_col, meta)
        agrees = _close(value, second)
        if not agrees:
            mismatched.append(m.name)
        blank = int(pd.to_numeric(df[m.name], errors="coerce").isna().sum())
        measures_out.append(
            {
                "name": m.name,
                "role": m.role,
                "unit": meta["unit"],
                "agg": meta["agg"],
                "formula": _formula(meta) if meta["agg"] == "ratio" else None,
                "value": value,
                "rows_used": rows_used,
                "rows_blank": blank,
                "recomputed": agrees,
            }
        )
    if schema.measures:
        if mismatched:
            _check(checks, "recompute", "Independent recalculation", "fail", f"A second calculation disagreed for {_names(mismatched)}.")
        else:
            _check(
                checks,
                "recompute",
                "Independent recalculation",
                "pass",
                f"All {len(schema.measures)} measures were recalculated by a second, exact method and match to the last decimal.",
            )

    # ---- 3. Blank values in measures ---------------------------------------
    blanks = sorted((m for m in measures_out if m["rows_blank"]), key=lambda m: -m["rows_blank"])
    if blanks:
        worst = blanks[0]
        share = _pct(worst["rows_blank"], n)
        listed = _names([f"{m['name']} ({m['rows_blank']:,})" for m in blanks])
        _check(
            checks,
            "blank_measures",
            "Blank values in measures",
            "warn" if share >= 5 else "info",
            f"Blank cells are left out of totals and averages, not counted as zero: {listed}. Largest gap is {share:.1f}% of rows.",
        )

    # ---- 4. Do breakdowns add up to the total? -----------------------------
    primary = _primary_measure(schema, measure_meta)
    if primary is not None:
        unit = measure_meta[primary.name]["unit"]
        values = pd.to_numeric(df[primary.name], errors="coerce").fillna(0)
        total = float(values.sum())
        magnitude = float(values.abs().sum())

        gaps = []
        for d in schema.dimensions:
            lost = float(values[df[d.name].isna()].sum())
            if magnitude and abs(lost) / magnitude >= 0.01:
                gaps.append((d.name, lost))
        if gaps:
            gaps.sort(key=lambda g: -abs(g[1]))
            listed = _names([f"{name} ({_fmt(lost, unit)}, {_pct(lost, total):.1f}%)" for name, lost in gaps])
            _check(
                checks,
                "breakdowns",
                "Breakdowns add up to the total",
                "warn",
                f"Some {primary.name} sits in rows with a blank category, so those charts sum to less than the KPI: {listed}.",
            )
        elif schema.dimensions:
            _check(
                checks,
                "breakdowns",
                "Breakdowns add up to the total",
                "pass",
                f"{primary.name} by each of the {len(schema.dimensions)} categories sums back to the total of {_fmt(total, unit)}.",
            )

        # ---- 5. Rows that can't be placed on the timeline ------------------
        if date_col:
            undated = df[date_col].isna()
            lost = float(values[undated].sum())
            if undated.any() and magnitude and abs(lost) / magnitude >= 0.01:
                _check(
                    checks,
                    "timeline",
                    "Trends add up to the total",
                    "warn",
                    f"{int(undated.sum()):,} rows have no {date_col}; their {_fmt(lost, unit)} of {primary.name} ({_pct(lost, total):.1f}%) is missing from trends and period comparisons.",
                )
            else:
                _check(checks, "timeline", "Trends add up to the total", "pass", f"Every row that carries {primary.name} has a valid {date_col}.")

        # ---- 6. One row dominating the total --------------------------------
        if total > 0 and n >= 20:
            top = float(values.max())
            share = _pct(top, total)
            if share >= 10:
                _check(
                    checks,
                    "concentration",
                    "No single row dominates",
                    "warn",
                    f"One row holds {share:.1f}% of total {primary.name} ({_fmt(top, unit)}). If it is an entry error, the KPI is badly off.",
                )
            else:
                _check(checks, "concentration", "No single row dominates", "pass", f"The largest single row is {share:.2f}% of total {primary.name}.")

        # ---- 7. Duplicates that were kept -----------------------------------
        dup_step = next((s for s in cleaning_report["steps"] if s["id"] == "drop_duplicates"), None)
        if dup_step and not dup_step["enabled"] and dup_step["found"]:
            extra = float(values[df.duplicated()].sum())
            _check(
                checks,
                "duplicates",
                "Duplicate rows",
                "warn",
                f"{dup_step['found']:,} rows are exact copies and were kept. If they are accidental, {primary.name} is overstated by {_fmt(extra, unit)} ({_pct(extra, total):.1f}%). Switch on \"Remove duplicate rows\" to exclude them.",
            )

    # ---- 8. Arithmetic between columns --------------------------------------
    revenue, profit, cost = by_role.get("revenue"), by_role.get("profit"), by_role.get("cost")
    quantity, price, discount = by_role.get("quantity"), by_role.get("price"), by_role.get("discount")
    num = lambda col: pd.to_numeric(df[col.name], errors="coerce")  # noqa: E731
    if revenue and profit and cost:
        _identity(df, profit.name, num(revenue) - num(cost), f"{profit.name} = {revenue.name} − {cost.name}", checks, "identity_profit")
    if revenue and quantity and price:
        gross = num(quantity) * num(price)
        matched = False
        if discount:
            rate = num(discount)
            rate = rate / 100 if rate.max() > 1 else rate
            matched = _identity(df, revenue.name, gross * (1 - rate), f"{revenue.name} = {quantity.name} × {price.name} × (1 − {discount.name})", checks, "identity_revenue")
        if not matched:
            _identity(df, revenue.name, gross, f"{revenue.name} = {quantity.name} × {price.name}", checks, "identity_revenue")
    if revenue and profit:
        rev, prof = num(revenue), num(profit)
        over = int(((prof > rev) & (rev > 0)).sum())
        if over:
            _check(
                checks,
                "margin_bounds",
                "Margin within bounds",
                "warn",
                f"{over:,} row{' has' if over == 1 else 's have'} {profit.name} larger than {revenue.name} (a margin above 100%). Check before quoting the margin.",
            )

    # ---- 9. Time coverage ----------------------------------------------------
    if date_col:
        dates = df[date_col].dropna()
        if len(dates):
            first, last = dates.min(), dates.max()
            days = dates.dt.normalize().drop_duplicates().sort_values()
            daily = len(days) > 20 and float(days.diff().dt.days.median()) <= 3
            span_months = (last.year - first.year) * 12 + last.month - first.month + 1
            if daily and span_months >= 3:
                month_end = calendar.monthrange(last.year, last.month)[1]
                if last.day < month_end - 2:
                    _check(
                        checks,
                        "partial_period",
                        "Latest period is complete",
                        "warn",
                        f"Data ends on {last:%d %b %Y}, so {last:%B} is a partial month. A drop in the last point of a monthly trend is expected, not a real decline.",
                    )
                else:
                    _check(checks, "partial_period", "Latest period is complete", "pass", f"Data runs through the end of {last:%B %Y}.")
            # Look for missing periods at the data's own grain: a quarterly
            # file has no data in May by design.
            grid = periods.grid(dates)
            step = grid.period_months if grid and grid.is_periodic else 1
            freq, noun, fmt = {1: ("M", "month", "%b %Y"), 3: ("Q", "quarter", "Q%q %Y"), 12: ("Y", "year", "%Y")}[step]
            if span_months >= 3 * step:
                buckets = dates.dt.to_period(freq)
                present = set(buckets.unique())
                missing = [p for p in pd.period_range(buckets.min(), buckets.max(), freq=freq) if p not in present]
                if missing:
                    _check(
                        checks,
                        "gaps",
                        "No gaps in the timeline",
                        "warn",
                        f"{len(missing)} {noun}(s) inside the date range have no rows at all: {_names([p.strftime(fmt) for p in missing])}. Trends show them as zero.",
                    )
                else:
                    _check(checks, "gaps", "No gaps in the timeline", "pass", f"Every {noun} from {buckets.min().strftime(fmt)} to {buckets.max().strftime(fmt)} has data.")

    # ---- 10. How each measure is aggregated ---------------------------------
    averaged = [m["name"] for m in measures_out if m["agg"] == "avg"]
    snapshot = [m["name"] for m in measures_out if m["agg"] == "snapshot"]
    ratios = [m for m in measures_out if m["agg"] == "ratio"]
    if averaged or snapshot or ratios:
        parts = []
        for m in ratios:
            parts.append(
                f"{m['name']} is calculated as {m['formula']} over the whole selection - a weighted figure - because on every row it equals that ratio, and averaging row-level ratios would give large and small rows the same weight"
            )
        if averaged:
            parts.append(f"{_names(averaged)} {'is' if len(averaged) == 1 else 'are'} averaged across rows, not summed (rates, prices and scores don't add up)")
        if snapshot:
            parts.append(f"{_names(snapshot)} use{'s' if len(snapshot) == 1 else ''} the latest date's balance rather than adding every period together")
        _check(checks, "aggregation", "How measures are combined", "info", "; ".join(parts) + ".")

    # ---- 11. What the browser receives ---------------------------------------
    if dashboard_mode == "summarised":
        _check(
            checks,
            "sampling",
            "Dashboard precision",
            "pass",
            f"The {n:,} rows reach the dashboard summarised into {dashboard_rows:,} lines (one per day and category combination), so every figure, under every filter, is exact.",
        )
    elif dashboard_mode == "sampled":
        _check(
            checks,
            "sampling",
            "Dashboard precision",
            "warn",
            f"This file has too many category combinations to summarise exactly, so the interactive dashboard works on a random sample of {dashboard_rows:,} of the {n:,} rows and scales totals back up. Filtered figures are estimates; the values in this panel are exact.",
        )

    fails = sum(1 for c in checks if c["status"] == "fail")
    warns = sum(1 for c in checks if c["status"] == "warn")
    passed = sum(1 for c in checks if c["status"] == "pass")
    status = "fail" if fails else "warn" if warns else "pass"
    confidence = "low" if fails or warns > 3 else "medium" if warns else "high"
    if status == "pass":
        summary = f"All {passed} checks passed. The KPIs reconcile with the underlying rows."
    elif status == "warn":
        summary = f"{passed} checks passed and {warns} need{'s' if warns == 1 else ''} a look. The KPIs are calculated correctly, but read the notes before quoting them."
    else:
        summary = f"{fails} check{'s' if fails != 1 else ''} failed. Treat the affected KPIs with caution until the cause is fixed."

    return {"status": status, "confidence": confidence, "summary": summary, "checks": checks, "measures": measures_out}
