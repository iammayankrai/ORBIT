"""The deterministic pandas engine behind /api/data/analyze and /api/data/ask.

Every number shown on the site is computed here, from whatever spreadsheet
was uploaded — nothing is hardcoded to one dataset's column names. An AI
provider is only ever asked to phrase an explanation of numbers this module
already computed; it never invents or recalculates them.

This module is the analytics core: detect_schema() -> compute_kpis() /
compute_charts() / compute_insights() / build_dataset_payload(). It always
receives an already-cleaned DataFrame - reading the file (ingest.py),
cleaning it (cleaning.py), scoring its quality (quality.py) and validating
the KPIs (kpi_validation.py) are separate steps, tied together by
pipeline.py. The /ask route reuses the same schema detection plus the
dimension_period_changes()/detect_unusual_groups() helpers to answer
free-form questions about the same dataset.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from app.config import settings
from app.services import periods
from app.services.cleaning import parse_datetimes
from app.services.ingest import DatasetError  # noqa: F401 - re-exported for callers

MAX_CHARTS = 7
_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DEFAULT_SAMPLE_ID = "sales"

# id -> (label, file, date column, short description). Every dataset is
# synthetic - see scripts/generate_demo_datasets.py.
SAMPLE_DATASETS: dict[str, dict[str, str]] = {
    "sales": {
        "label": "Sales_Data_Demo.xlsx",
        "title": "Sales Executive",
        "file": "sample_sales_data.csv",
        "date": "Date",
        "blurb": "Orders, regions, products and managers across three years.",
    },
    "inventory": {
        "label": "Inventory_Demo.xlsx",
        "title": "Inventory Control",
        "file": "sample_inventory_data.csv",
        "date": "Date",
        "blurb": "Stock, ageing and days of cover by warehouse and category.",
    },
    "procurement": {
        "label": "Procurement_Demo.xlsx",
        "title": "Procurement",
        "file": "sample_procurement_data.csv",
        "date": "PO Date",
        "blurb": "Purchase orders, supplier delivery and price movement.",
    },
    "receivables": {
        "label": "Receivables_Demo.xlsx",
        "title": "Finance - Receivables",
        "file": "sample_receivables_data.csv",
        "date": "Invoice Date",
        "blurb": "Invoices, collections, ageing buckets and overdue risk.",
    },
    "workforce": {
        "label": "Workforce_Demo.xlsx",
        "title": "HR - Workforce",
        "file": "sample_workforce_data.csv",
        "date": "Month",
        "blurb": "Headcount, attrition, overtime and engagement by department.",
    },
    "manufacturing": {
        "label": "Manufacturing_Demo.xlsx",
        "title": "Manufacturing",
        "file": "sample_manufacturing_data.csv",
        "date": "Date",
        "blurb": "Plant output, OEE, rejects and downtime by line and shift.",
    },
}

SAMPLE_DATASET_LABEL = SAMPLE_DATASETS[DEFAULT_SAMPLE_ID]["label"]


def resolve_sample_id(sample_id: str | None) -> str:
    sid = (sample_id or DEFAULT_SAMPLE_ID).strip().lower()
    if sid not in SAMPLE_DATASETS:
        raise DatasetError(f"Unknown demo dataset '{sample_id}'.")
    return sid


def sample_label(sample_id: str | None) -> str:
    return SAMPLE_DATASETS[resolve_sample_id(sample_id)]["label"]


@lru_cache(maxsize=len(SAMPLE_DATASETS))
def _read_sample(sample_id: str) -> pd.DataFrame:
    spec = SAMPLE_DATASETS[sample_id]
    return pd.read_csv(_DATA_DIR / spec["file"], parse_dates=[spec["date"]])


def load_sample_dataframe(sample_id: str | None = None) -> pd.DataFrame:
    # Parsed once and shared between requests; every caller gets its own
    # shallow copy, so nobody can alter the cached frame.
    return _read_sample(resolve_sample_id(sample_id)).copy(deep=False)


def sample_date_column(sample_id: str | None = None) -> str:
    return SAMPLE_DATASETS[resolve_sample_id(sample_id)]["date"]


# --------------------------------------------------------------------------
# Schema detection
# --------------------------------------------------------------------------

_ID_PATTERN = re.compile(r"(^id$|_id$|\bid$|^sr\.?\s*no\.?$|^s\.?\s*no\.?$|code$|^no\.?$|number$)", re.I)
_DATE_NAME_PATTERN = re.compile(r"date|time|day|month|year|period", re.I)

_MEASURE_ROLE_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("revenue", re.compile(r"revenue|sales|amount|turnover|gmv", re.I)),
    ("profit", re.compile(r"profit|margin", re.I)),
    ("cost", re.compile(r"cost|expense|expenditure", re.I)),
    # Price before quantity: "Unit Price" is a price, not a count of units.
    ("price", re.compile(r"price|rate|mrp", re.I)),
    ("quantity", re.compile(r"qty|quantity|units?|volume", re.I)),
    ("discount", re.compile(r"discount|rebate", re.I)),
]

_DIMENSION_ROLE_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("region", re.compile(r"region|zone|state|territory", re.I)),
    ("location", re.compile(r"city|location|branch|store|outlet|country", re.I)),
    ("category", re.compile(r"\bcategory\b|\bdepartment\b", re.I)),
    ("product", re.compile(r"product|item|sku|service", re.I)),
    ("entity", re.compile(r"manager|rep\b|agent|employee|owner|salesperson", re.I)),
    ("customer", re.compile(r"customer|client|account|buyer", re.I)),
]


@dataclass
class ColumnInfo:
    name: str
    role: str


@dataclass
class DatasetSchema:
    date_column: str | None
    measures: list[ColumnInfo] = field(default_factory=list)
    dimensions: list[ColumnInfo] = field(default_factory=list)
    ids: list[str] = field(default_factory=list)
    ignored: list[str] = field(default_factory=list)
    # Date columns other than the one driving the timeline (due date, ship
    # date...) - shown in the data table, not used as categories.
    other_dates: list[str] = field(default_factory=list)
    row_count: int = 0
    column_count: int = 0


def detect_schema(df: pd.DataFrame, preferred_date: str | None = None) -> DatasetSchema:
    n = len(df)
    date_col = _detect_date_column(df, preferred_date)

    measures: list[ColumnInfo] = []
    dimensions: list[ColumnInfo] = []
    ids: list[str] = []
    ignored: list[str] = []
    other_dates: list[str] = []

    for col in df.columns:
        if col == date_col:
            continue
        if pd.api.types.is_datetime64_any_dtype(df[col]):
            other_dates.append(col)
            continue
        if _ID_PATTERN.search(col):
            ids.append(col)
            continue

        series = df[col]

        # True/False is a category, not a number to add up.
        if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
            if series.nunique(dropna=True) <= 1:
                ignored.append(col)
                continue
            role = next((r for r, pat in _MEASURE_ROLE_PATTERNS if pat.search(col)), "measure")
            measures.append(ColumnInfo(name=col, role=role))
            continue

        nunique = series.nunique(dropna=True)
        if nunique <= 1:
            ignored.append(col)
            continue
        cardinality_ratio = nunique / n if n else 1

        role = next((r for r, pat in _DIMENSION_ROLE_PATTERNS if pat.search(col)), None)
        if role is None:
            if nunique > 60 or cardinality_ratio > 0.5:
                ids.append(col)
                continue
            role = "dimension"
        else:
            if nunique > 1000 or cardinality_ratio > 0.9:
                ids.append(col)
                continue

        dimensions.append(ColumnInfo(name=col, role=role))

    return DatasetSchema(
        date_column=date_col,
        measures=measures,
        dimensions=dimensions,
        ids=ids,
        ignored=ignored,
        other_dates=other_dates,
        row_count=n,
        column_count=len(df.columns),
    )


# When a file has several date columns, the timeline should follow when the
# thing happened - not when it is due, shipped or expires.
_SECONDARY_DATE = re.compile(r"due|deliver|ship|expir|\bend\b|clos(e|ing)\b|birth|\bdob\b|join|creat|updat|modif|\bpaid\b|payment", re.I)


def _detect_date_column(df: pd.DataFrame, preferred: str | None = None) -> str | None:
    if preferred and preferred in df.columns and pd.api.types.is_datetime64_any_dtype(df[preferred]):
        return preferred
    typed = [c for c in df.columns if pd.api.types.is_datetime64_any_dtype(df[c]) and df[c].notna().any()]
    if typed:
        return next((c for c in typed if not _SECONDARY_DATE.search(c)), typed[0])

    best: tuple[str, float] | None = None
    for col in df.columns:
        series = df[col]
        # pandas 3 stores text as a dedicated string dtype rather than
        # `object`, so accept either.
        if not (pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series)):
            continue
        name_hint = bool(_DATE_NAME_PATTERN.search(col))
        if not name_hint and df[col].dropna().shape[0] > 0 and not isinstance(df[col].dropna().iloc[0], str):
            continue
        parsed = parse_datetimes(series)
        valid_ratio = parsed.notna().mean() if parsed is not None and len(series) else 0
        if valid_ratio > 0.8 and (name_hint or valid_ratio > 0.95):
            if best is None or valid_ratio > best[1]:
                best = (col, valid_ratio)
    if best:
        df[best[0]] = parse_datetimes(df[best[0]])
        return best[0]
    return None


# --------------------------------------------------------------------------
# Formatting helpers (mirrors frontend/src/utils/format.js exactly, so
# server-rendered strings and client-rendered numbers never disagree)
# --------------------------------------------------------------------------


def format_currency_cr(cr_value: float) -> str:
    sign = "-" if cr_value < 0 else ""
    abs_v = abs(cr_value)
    if abs_v >= 1:
        return f"{sign}₹{abs_v:.1f} Cr" if abs_v >= 10 else f"{sign}₹{abs_v:.2f} Cr"
    return f"{sign}₹{round(abs_v * 100):,} L"


def format_number(value: float) -> str:
    n = round(value)
    s = str(abs(n))
    if len(s) > 3:
        rest, last3 = s[:-3], s[-3:]
        parts = []
        while len(rest) > 2:
            parts.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            parts.insert(0, rest)
        s = ",".join([*parts, last3])
    return f"{'-' if n < 0 else ''}{s}"


def format_pct(value: float, signed: bool = False, decimals: int = 1) -> str:
    sign = "+" if signed and value > 0 else ""
    return f"{sign}{value:.{decimals}f}%"


def format_currency_plain(value: float) -> str:
    sign = "-" if value < 0 else ""
    return f"{sign}₹{format_number(abs(value))}"


def format_value(value: float, unit: str) -> str:
    if unit == "cr":
        return format_currency_cr(value)
    if unit == "inr":
        return format_currency_plain(value)
    if unit == "pct":
        return format_pct(value)
    return format_number(value)


def unit_for(role: str) -> str:
    return "cr" if role in ("revenue", "profit", "cost", "price") else "number"


# --------------------------------------------------------------------------
# Period bounds - the current period and the one it is compared with. Same
# windows as the dashboard's default view (see periods.py).
# --------------------------------------------------------------------------


def period_bounds(date_series: pd.Series) -> dict | None:
    return periods.current_and_prior(date_series)


# "Planned Qty" is a target, not what actually happened.
_NOT_ACTUAL = re.compile(r"plan|budget|target|forecast|opening|reorder", re.I)


def primary_measure(schema: DatasetSchema) -> ColumnInfo | None:
    """The headline measure - the same choice the dashboard makes (see
    pickPrimary in frontend/src/lib/cube.js), so Ask AI talks about the
    number at the top of the screen."""
    for role in ("revenue", "profit", "quantity", "cost"):
        same = [m for m in schema.measures if m.role == role]
        if same:
            return next((m for m in same if not _NOT_ACTUAL.search(m.name)), same[0])
    return next((m for m in schema.measures if not _NOT_ACTUAL.search(m.name)), schema.measures[0] if schema.measures else None)


def format_span_label(days: int) -> str:
    if days >= 700:
        years = round(days / 365, 1)
        return f"{years:g} years of data"
    if days >= 60:
        return f"{round(days / 30)} months of data"
    return f"{max(days, 1)} days of data"


# --------------------------------------------------------------------------
# Outlier fences (used by quality.py)
# --------------------------------------------------------------------------


def _iqr_outlier_mask(series: pd.Series) -> pd.Series:
    q1, q3 = series.quantile(0.25), series.quantile(0.75)
    iqr = q3 - q1
    if not iqr or pd.isna(iqr):
        return pd.Series(False, index=series.index)
    lower, upper = q1 - 3 * iqr, q3 + 3 * iqr
    return (series < lower) | (series > upper)


def _grouped_outlier_mask(df: pd.DataFrame, group_col: str, measure_col: str) -> pd.Series:
    """IQR fences computed within each group, not across the whole column —
    a dataset mixing a ₹350 shampoo and a ₹7,000 camera has no useful global
    fence: nearly every camera row would look like an outlier next to the
    shampoos. Comparing each row only to its own product/category avoids
    that false-positive flood."""
    s = pd.to_numeric(df[measure_col], errors="coerce")
    tmp = pd.DataFrame({"_g": df[group_col], "_v": s})
    q1 = tmp.groupby("_g")["_v"].quantile(0.25)
    q3 = tmp.groupby("_g")["_v"].quantile(0.75)
    # A group whose middle half is all one value (zero-heavy or flag-like
    # data) has no meaningful fence - don't call everything else an outlier.
    iqr = (q3 - q1).where(lambda v: v > 0)
    lower = (q1 - 3 * iqr).reindex(tmp["_g"]).to_numpy()
    upper = (q3 + 3 * iqr).reindex(tmp["_g"]).to_numpy()
    values = tmp["_v"].to_numpy()
    mask = (values < lower) | (values > upper)
    return pd.Series(mask, index=df.index).fillna(False)


# --------------------------------------------------------------------------
# KPIs
# --------------------------------------------------------------------------


def _count_kpi(df: pd.DataFrame, schema: DatasetSchema, bounds: dict | None) -> dict:
    order_col = next((c for c in schema.ids if re.search(r"order|invoice|transaction|txn", c, re.I)), None)
    label = "Orders" if order_col else "Records"
    if order_col:
        series = df[order_col]
        total = series.nunique(dropna=True)
    else:
        total = len(df)

    change_pct = None
    if bounds is not None:
        if order_col:
            prior = df.loc[bounds["prior_mask"], order_col].nunique(dropna=True)
            current = df.loc[bounds["current_mask"], order_col].nunique(dropna=True)
        else:
            prior = int(bounds["prior_mask"].sum())
            current = int(bounds["current_mask"].sum())
        if prior > 0:
            change_pct = round((current - prior) / prior * 100, 1)

    return {
        "id": "orders" if order_col else "records",
        "label": label,
        "value": format_number(total),
        "raw_value": total,
        "change_pct": change_pct,
        "direction": None if change_pct is None else ("up" if change_pct >= 0 else "down"),
        "good_direction": "up",
        "unit": "number",
    }


def _measure_kpi(label: str, measure: ColumnInfo, df: pd.DataFrame, bounds: dict | None, good_direction: str) -> dict:
    unit = unit_for(measure.role)
    series = pd.to_numeric(df[measure.name], errors="coerce").fillna(0)
    total = float(series.sum())

    change_pct = None
    if bounds is not None:
        prior_sum = float(series[bounds["prior_mask"]].sum())
        current_sum = float(series[bounds["current_mask"]].sum())
        if prior_sum > 0:
            change_pct = round((current_sum - prior_sum) / prior_sum * 100, 1)

    raw_value = total / 1e7 if unit == "cr" else total
    return {
        "id": re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_"),
        "label": label,
        "value": format_value(raw_value, unit),
        "raw_value": round(raw_value, 3),
        "change_pct": change_pct,
        "direction": None if change_pct is None else ("up" if change_pct >= 0 else "down"),
        "good_direction": good_direction,
        "unit": unit,
    }


def _margin_kpi(revenue: ColumnInfo, profit: ColumnInfo, df: pd.DataFrame, bounds: dict | None) -> dict:
    rev = pd.to_numeric(df[revenue.name], errors="coerce").fillna(0)
    prof = pd.to_numeric(df[profit.name], errors="coerce").fillna(0)
    total_rev, total_profit = float(rev.sum()), float(prof.sum())
    margin = round(total_profit / total_rev * 100, 1) if total_rev else 0.0

    change_pct = None
    if bounds is not None:
        prior_rev, current_rev = float(rev[bounds["prior_mask"]].sum()), float(rev[bounds["current_mask"]].sum())
        prior_profit, current_profit = float(prof[bounds["prior_mask"]].sum()), float(prof[bounds["current_mask"]].sum())
        if prior_rev > 0 and current_rev > 0:
            prior_margin = prior_profit / prior_rev * 100
            current_margin = current_profit / current_rev * 100
            if prior_margin:
                change_pct = round(current_margin - prior_margin, 1)

    return {
        "id": "margin",
        "label": "Margin",
        "value": format_value(margin, "pct"),
        "raw_value": margin,
        "change_pct": change_pct,
        "direction": None if change_pct is None else ("up" if change_pct >= 0 else "down"),
        "good_direction": "up",
        "unit": "pct",
    }


def _avg_value_kpi(measure: ColumnInfo, order_col: str | None, df: pd.DataFrame, bounds: dict | None) -> dict | None:
    """Average per-order (or per-row) value — a distinct, commonly-expected
    business KPI, not just a smaller copy of the measure's total."""
    series = pd.to_numeric(df[measure.name], errors="coerce").fillna(0)

    def _avg(mask: pd.Series | None) -> float:
        s = series[mask] if mask is not None else series
        if order_col:
            cnt = (df.loc[mask, order_col] if mask is not None else df[order_col]).nunique(dropna=True)
        else:
            cnt = int(mask.sum()) if mask is not None else len(df)
        return (float(s.sum()) / cnt) if cnt else 0.0

    total_avg = _avg(None)
    if total_avg <= 0:
        return None

    change_pct = None
    if bounds is not None:
        prior_avg, current_avg = _avg(bounds["prior_mask"]), _avg(bounds["current_mask"])
        if prior_avg > 0:
            change_pct = round((current_avg - prior_avg) / prior_avg * 100, 1)

    noun = "Order" if order_col else "Record"
    return {
        "id": "avg_order_value",
        "label": f"Avg {noun} Value",
        "value": format_value(total_avg, "inr"),
        "raw_value": round(total_avg, 2),
        "change_pct": change_pct,
        "direction": None if change_pct is None else ("up" if change_pct >= 0 else "down"),
        "good_direction": "up",
        "unit": "inr",
    }


def compute_kpis(df: pd.DataFrame, schema: DatasetSchema) -> list[dict]:
    bounds = period_bounds(df[schema.date_column]) if schema.date_column else None
    kpis = [_count_kpi(df, schema, bounds)]

    if not schema.measures:
        return kpis

    by_role: dict[str, ColumnInfo] = {}
    for m in schema.measures:
        by_role.setdefault(m.role, m)

    revenue, profit = by_role.get("revenue"), by_role.get("profit")
    quantity, cost = by_role.get("quantity"), by_role.get("cost")

    primary = revenue or profit or quantity or cost or schema.measures[0]
    primary_label = "Revenue" if primary is revenue else primary.name
    kpis.append(_measure_kpi(primary_label, primary, df, bounds, good_direction="down" if primary is cost else "up"))
    used_measures = {id(primary)}

    second = next((m for m in (profit, quantity, cost) if m is not None and id(m) not in used_measures), None)
    if second is not None:
        label = "Profit" if second is profit else ("Cost" if second is cost else second.name)
        kpis.append(_measure_kpi(label, second, df, bounds, good_direction="down" if second is cost else "up"))
        used_measures.add(id(second))

    if revenue and profit:
        kpis.append(_margin_kpi(revenue, profit, df, bounds))
    else:
        third = next((m for m in schema.measures if id(m) not in used_measures), None)
        if third is not None:
            kpis.append(_measure_kpi(third.name, third, df, bounds, good_direction="down" if third.role == "cost" else "up"))
            used_measures.add(id(third))

    order_col = next((c for c in schema.ids if re.search(r"order|invoice|transaction|txn", c, re.I)), None)
    if primary.role in ("revenue", "profit", "cost", "price") and len(kpis) < 6:
        avg_kpi = _avg_value_kpi(primary, order_col, df, bounds)
        if avg_kpi is not None:
            kpis.append(avg_kpi)

    if len(kpis) < 6:
        extra = next((m for m in schema.measures if id(m) not in used_measures), None)
        if extra is not None:
            kpis.append(_measure_kpi(extra.name, extra, df, bounds, good_direction="down" if extra.role == "cost" else "up"))
            used_measures.add(id(extra))

    return kpis[:6]


# --------------------------------------------------------------------------
# Charts
# --------------------------------------------------------------------------


def build_trend_series(df: pd.DataFrame, date_col: str, series: pd.Series, unit: str) -> list[dict]:
    dates = df[date_col]
    valid = dates.notna()
    if valid.sum() < 2:
        return []
    span_days = (dates[valid].max() - dates[valid].min()).days
    if span_days <= 0:
        return []

    if span_days <= 60:
        freq, fmt = "D", "%d %b"
    elif span_days <= 365 * 6:
        freq, fmt = "M", "%b '%y"
    else:
        freq, fmt = "Y", "%Y"

    grouped = series[valid].groupby(dates[valid].dt.to_period(freq)).sum().sort_index()
    if len(grouped) > 36 and freq == "M":
        grouped = series[valid].groupby(dates[valid].dt.to_period("Q")).sum().sort_index()
        fmt = "Q%q '%y"

    scale = 1e7 if unit == "cr" else 1
    out = []
    for period, value in grouped.items():
        ts = period.to_timestamp()
        label = f"Q{period.quarter} '{ts.strftime('%y')}" if fmt.startswith("Q%q") else ts.strftime(fmt)
        out.append({"period": label, "value": round(float(value) / scale, 3)})
    return out


def top_n_breakdown(df: pd.DataFrame, dim_col: str, series: pd.Series, n: int, unit: str, ascending: bool = False) -> list[dict]:
    mask = df[dim_col].notna()
    grouped = series[mask].groupby(df.loc[mask, dim_col]).sum().sort_values(ascending=ascending).head(n)
    scale = 1e7 if unit == "cr" else 1
    return [{"name": str(idx), "value": round(float(v) / scale, 3)} for idx, v in grouped.items()]


def margin_breakdown(df: pd.DataFrame, dim_col: str, revenue_col: str, profit_col: str, n: int = 8) -> list[dict]:
    mask = df[dim_col].notna()
    rev = pd.to_numeric(df.loc[mask, revenue_col], errors="coerce").fillna(0)
    prof = pd.to_numeric(df.loc[mask, profit_col], errors="coerce").fillna(0)
    g = pd.DataFrame({"dim": df.loc[mask, dim_col], "revenue": rev, "profit": prof}).groupby("dim").sum()
    g = g[g["revenue"] > 0]
    if g.empty:
        return []
    g["margin"] = g["profit"] / g["revenue"] * 100
    g = g.sort_values("margin", ascending=False).head(n)
    return [{"name": str(idx), "value": round(float(v), 1)} for idx, v in g["margin"].items()]


def compute_charts(df: pd.DataFrame, schema: DatasetSchema) -> list[dict]:
    if not schema.measures:
        return []

    by_role_measure: dict[str, ColumnInfo] = {}
    for m in schema.measures:
        by_role_measure.setdefault(m.role, m)
    primary = by_role_measure.get("revenue") or by_role_measure.get("profit") or by_role_measure.get("quantity") or schema.measures[0]

    unit = unit_for(primary.role)
    series = pd.to_numeric(df[primary.name], errors="coerce").fillna(0)
    charts: list[dict] = []

    if schema.date_column:
        trend_data = build_trend_series(df, schema.date_column, series, unit)
        if len(trend_data) >= 2:
            charts.append(
                {
                    "id": "trend",
                    "title": f"{primary.name} Trend",
                    "type": "trend",
                    "xKey": "period",
                    "yKey": "value",
                    "unit": unit,
                    "data": trend_data,
                }
            )

    by_role_dim: dict[str, ColumnInfo] = {}
    for d in schema.dimensions:
        by_role_dim.setdefault(d.role, d)

    used_dims: set[str] = set()

    geo_dim = by_role_dim.get("region") or by_role_dim.get("location")
    if geo_dim:
        data = top_n_breakdown(df, geo_dim.name, series, 10, unit)
        if len(data) >= 2:
            charts.append(
                {
                    "id": "by_region",
                    "title": f"{primary.name} by {geo_dim.name}",
                    "type": "bar-horizontal",
                    "nameKey": "name",
                    "valueKey": "value",
                    "unit": unit,
                    "data": data,
                }
            )
            used_dims.add(geo_dim.name)

    cat_dim = by_role_dim.get("category")
    if cat_dim and cat_dim.name not in used_dims:
        data = top_n_breakdown(df, cat_dim.name, series, 6, unit)
        if 2 <= len(data) <= 12:
            charts.append(
                {
                    "id": "by_category",
                    "title": f"{primary.name} by {cat_dim.name}",
                    "type": "donut",
                    "nameKey": "name",
                    "valueKey": "value",
                    "unit": unit,
                    "data": data,
                }
            )
            used_dims.add(cat_dim.name)

    rank_dim = by_role_dim.get("product") or by_role_dim.get("entity") or by_role_dim.get("customer")
    if rank_dim and rank_dim.name not in used_dims and len(charts) < MAX_CHARTS:
        data = top_n_breakdown(df, rank_dim.name, series, 8, unit)
        if len(data) >= 2:
            charts.append(
                {
                    "id": f"top_{rank_dim.role}",
                    "title": f"Top {rank_dim.name} by {primary.name}",
                    "type": "bar-horizontal",
                    "nameKey": "name",
                    "valueKey": "value",
                    "unit": unit,
                    "data": data,
                }
            )
            used_dims.add(rank_dim.name)

            if len(data) >= 5 and len(charts) < MAX_CHARTS:
                bottom_data = top_n_breakdown(df, rank_dim.name, series, 6, unit, ascending=True)
                if len(bottom_data) >= 2:
                    charts.append(
                        {
                            "id": f"bottom_{rank_dim.role}",
                            "title": f"Lowest {rank_dim.name} by {primary.name}",
                            "type": "bar-horizontal",
                            "nameKey": "name",
                            "valueKey": "value",
                            "unit": unit,
                            "data": bottom_data,
                        }
                    )

    # A second ranking dimension (e.g. sales reps alongside products) — the
    # same idea as rank_dim above, just not letting only the first-found one
    # crowd out the others when a dataset offers more than one.
    rank_dim2 = next(
        (
            by_role_dim[r]
            for r in ("product", "entity", "customer")
            if by_role_dim.get(r) and by_role_dim[r].name not in used_dims
        ),
        None,
    )
    if rank_dim2 and len(charts) < MAX_CHARTS:
        data2 = top_n_breakdown(df, rank_dim2.name, series, 8, unit)
        if len(data2) >= 2:
            charts.append(
                {
                    "id": f"top_{rank_dim2.role}",
                    "title": f"Top {rank_dim2.name} by {primary.name}",
                    "type": "bar-horizontal",
                    "nameKey": "name",
                    "valueKey": "value",
                    "unit": unit,
                    "data": data2,
                }
            )
            used_dims.add(rank_dim2.name)

    revenue_m, profit_m = by_role_measure.get("revenue"), by_role_measure.get("profit")
    margin_dim = cat_dim or geo_dim
    if revenue_m and profit_m and margin_dim and len(charts) < MAX_CHARTS:
        data = margin_breakdown(df, margin_dim.name, revenue_m.name, profit_m.name)
        if len(data) >= 2:
            charts.append(
                {
                    "id": f"margin_by_{margin_dim.role}",
                    "title": f"Profit Margin by {margin_dim.name}",
                    "type": "bar-horizontal",
                    "nameKey": "name",
                    "valueKey": "value",
                    "unit": "pct",
                    "suffix": "%",
                    "data": data,
                }
            )

    if len(charts) < 2:
        for m in schema.measures:
            if m is primary or len(charts) >= 3:
                continue
            other_unit = unit_for(m.role)
            other_series = pd.to_numeric(df[m.name], errors="coerce").fillna(0)
            if schema.date_column:
                trend_data = build_trend_series(df, schema.date_column, other_series, other_unit)
                if len(trend_data) >= 2:
                    charts.append(
                        {
                            "id": f"trend_{m.role}",
                            "title": f"{m.name} Trend",
                            "type": "trend",
                            "xKey": "period",
                            "yKey": "value",
                            "unit": other_unit,
                            "data": trend_data,
                        }
                    )

    return charts[:MAX_CHARTS]


# --------------------------------------------------------------------------
# Insights ("What your data is telling you")
# --------------------------------------------------------------------------


def dimension_period_changes(df: pd.DataFrame, dim_col: str, measure_col: str, bounds: dict) -> list[dict]:
    mask = df[dim_col].notna()
    s = pd.to_numeric(df[measure_col], errors="coerce").fillna(0)
    prior_mask, current_mask = bounds["prior_mask"] & mask, bounds["current_mask"] & mask
    prior = s[prior_mask].groupby(df.loc[prior_mask, dim_col]).sum()
    current = s[current_mask].groupby(df.loc[current_mask, dim_col]).sum()

    out = []
    for key in set(prior.index) | set(current.index):
        p, c = float(prior.get(key, 0)), float(current.get(key, 0))
        if p <= 0:
            continue
        out.append({"name": str(key), "change_pct": round((c - p) / p * 100, 1), "prior": p, "current": c})
    return out


def detect_unusual_groups(df: pd.DataFrame, dim_col: str, measure_col: str, bounds: dict, z_thresh: float = 1.6) -> list[dict]:
    changes = dimension_period_changes(df, dim_col, measure_col, bounds)
    if len(changes) < 4:
        return []
    values = np.array([c["change_pct"] for c in changes])
    std = values.std()
    if std == 0:
        return []
    mean = values.mean()
    return [c for c, z in zip(changes, (values - mean) / std) if abs(z) >= z_thresh]


def compute_insights(df: pd.DataFrame, schema: DatasetSchema) -> list[dict]:
    insights: list[dict] = []
    by_role_measure = {m.role: m for m in reversed(schema.measures)}
    by_role_dim = {d.role: d for d in reversed(schema.dimensions)}
    bounds = period_bounds(df[schema.date_column]) if schema.date_column else None

    primary = by_role_measure.get("revenue") or (schema.measures[0] if schema.measures else None)
    primary_label = "Revenue" if primary and primary.role == "revenue" else (primary.name if primary else None)
    geo_dim = by_role_dim.get("region") or by_role_dim.get("location")
    cat_dim = by_role_dim.get("category")
    revenue_m, profit_m = by_role_measure.get("revenue"), by_role_measure.get("profit")
    rank_dim = by_role_dim.get("product") or by_role_dim.get("entity") or by_role_dim.get("customer")

    if primary and bounds:
        s = pd.to_numeric(df[primary.name], errors="coerce").fillna(0)
        prior, current = float(s[bounds["prior_mask"]].sum()), float(s[bounds["current_mask"]].sum())
        if prior > 0:
            change = round((current - prior) / prior * 100, 1)
            insights.append(
                {
                    "type": "positive" if change >= 0 else "negative",
                    "text": f"{primary_label} {'increased' if change >= 0 else 'decreased'} {abs(change)}% compared to the previous period.",
                }
            )

    if primary and bounds and (geo_dim or cat_dim):
        candidates = []
        for dim in (geo_dim, cat_dim):
            if not dim:
                continue
            for row in dimension_period_changes(df, dim.name, primary.name, bounds):
                candidates.append({**row, "dim_noun": dim.name.lower()})

        if candidates:
            worst = min(candidates, key=lambda r: r["change_pct"])
            best = max(candidates, key=lambda r: r["change_pct"])
            if worst["change_pct"] < -3:
                insights.append(
                    {
                        "type": "negative",
                        "text": f"{worst['name']} {worst['dim_noun']} declined {abs(worst['change_pct'])}%, the weakest performer.",
                    }
                )
            if best["change_pct"] > 3 and best["name"] != worst["name"]:
                insights.append(
                    {
                        "type": "positive",
                        "text": f"{best['name']} contributed the most to growth, up {best['change_pct']}%.",
                    }
                )

    if primary and rank_dim and len(insights) < 8:
        s = pd.to_numeric(df[primary.name], errors="coerce").fillna(0)
        grand_total = float(s.sum())
        top = top_n_breakdown(df, rank_dim.name, s, 1, "number")  # unscaled — only the share ratio matters here
        if top and grand_total > 0:
            share = round(top[0]["value"] / grand_total * 100, 1)
            if share >= 3:
                insights.append(
                    {
                        "type": "positive",
                        "text": f"{top[0]['name']} is your top {rank_dim.name.lower()}, contributing {share}% of total {primary_label}.",
                    }
                )

    if revenue_m and profit_m and (cat_dim or geo_dim) and len(insights) < 8:
        margin_dim = cat_dim or geo_dim
        margins = margin_breakdown(df, margin_dim.name, revenue_m.name, profit_m.name, n=50)
        if len(margins) >= 2:
            best_margin, worst_margin = margins[0], margins[-1]
            if best_margin["name"] != worst_margin["name"]:
                insights.append(
                    {
                        "type": "info",
                        "text": (
                            f"{best_margin['name']} has the strongest profit margin at {best_margin['value']:.1f}%, "
                            f"versus {worst_margin['value']:.1f}% for {worst_margin['name']}."
                        ),
                    }
                )

    if primary and bounds and rank_dim and len(insights) < 8:
        unusual = detect_unusual_groups(df, rank_dim.name, primary.name, bounds)
        if unusual:
            noun = "products" if rank_dim.role == "product" else f"{rank_dim.name.lower()} entries"
            insights.append(
                {
                    "type": "warning",
                    "text": f"{len(unusual)} {noun} show unusual performance and may be worth a closer look.",
                }
            )

    if not bounds and primary:
        dim = geo_dim or cat_dim or rank_dim
        if dim:
            top = top_n_breakdown(df, dim.name, pd.to_numeric(df[primary.name], errors="coerce").fillna(0), 1, unit_for(primary.role))
            if top:
                insights.append(
                    {
                        "type": "positive",
                        "text": f"{top[0]['name']} is your top {dim.name.lower()} by {primary_label}.",
                    }
                )

    if len(insights) < 8:
        missing_by_col = df.isna().sum().sort_values(ascending=False)
        missing_by_col = missing_by_col[missing_by_col > 0]
        if len(missing_by_col):
            pct_missing = round(float(missing_by_col.iloc[0]) / len(df) * 100, 1)
            if pct_missing >= 5:
                insights.append(
                    {
                        "type": "info",
                        "text": f"{missing_by_col.index[0]} has {pct_missing}% missing values — worth checking your export.",
                    }
                )

    return insights[:8]


# --------------------------------------------------------------------------
# Dashboard payload - the dataset itself, in a compact columnar form, so the
# browser can filter and aggregate it instantly without further round trips.
# --------------------------------------------------------------------------

_PCT_NAME = re.compile(r"%|\bpct\b|percent", re.I)
_MONEY_NAME = re.compile(
    r"value|amount|revenue|sales|cost|price|profit|spend|salary|\bpay\b|outstanding|invoice|"
    r"receivable|payable|budget|expense|turnover|gmv|\binr\b|\brs\b|₹",
    re.I,
)
# Measures that are averages/rates/scores - summing them would be wrong.
_AVG_NAME = re.compile(
    r"\bavg\b|average|\brate\b|ratio|score|%|\bpct\b|percent|price|margin|\bcover\b|days to|delay|\bage\b|\boee\b",
    re.I,
)
# Point-in-time balances: across a date range the sensible total is the
# latest snapshot, not the sum of every month's balance.
_SNAPSHOT_NAME = re.compile(r"stock (qty|quantity|value)|headcount|\bfte\b|balance|on.?hand|closing|inventory (qty|value)", re.I)
_DAYS_NAME = re.compile(r"\bdays?\b|\bdelay\b|\bhours?\b|\bminutes?\b", re.I)

_MAX_TEXT = 60
_PROFILE_BINS = 14
_EPOCH = pd.Timestamp("1970-01-01")
# Precision of numbers sent to the browser: well beyond any business figure,
# small enough to keep 2880.0000000000005 from costing 18 characters.
_SIG_DIGITS = 12
_SAMPLE_SEED = 20240101
# A rate column is a ratio of two others if it matches on this share of rows.
_RATIO_MATCH = 0.97
_RATIO_FACTORS = (1.0, 100.0)


def measure_unit(name: str, role: str, values: pd.Series, hint: str | None = None) -> str:
    # `hint` comes from cleaning: a column whose values were written "45%".
    if hint == "pct" or _PCT_NAME.search(name):
        return "pct"
    if _DAYS_NAME.search(name):
        return "number"
    if role == "discount":
        hi = values.max()
        if pd.notna(hi) and hi <= 1.0:
            return "frac"
    if role in ("revenue", "profit", "cost", "price") or _MONEY_NAME.search(name):
        return "inr"
    return "number"


def measure_agg(name: str, role: str, unit: str) -> str:
    if _SNAPSHOT_NAME.search(name):
        return "snapshot"
    if unit in ("pct", "frac") or role in ("price", "discount") or _AVG_NAME.search(name):
        return "avg"
    return "sum"


def _detect_ratio(df: pd.DataFrame, name: str, summed: list[str]) -> tuple[str, str, float] | None:
    """(numerator, denominator, factor) when column `name` is, row by row,
    factor x numerator / denominator - "Unit Price" = "PO Value" / "Order
    Qty", "Margin %" = 100 x "Profit" / "Sales".

    Such a column must be aggregated as a ratio of totals: the average of
    row-level prices or margins weights a 1-unit order the same as a
    10,000-unit one and gives the wrong overall figure.
    """
    rate = pd.to_numeric(df[name], errors="coerce")
    if rate.nunique() < 3:
        return None
    best: tuple[float, str, str, float] | None = None
    for num in summed:
        a = pd.to_numeric(df[num], errors="coerce")
        for den in summed:
            if den == num:
                continue
            b = pd.to_numeric(df[den], errors="coerce")
            ok = rate.notna() & a.notna() & b.notna() & (b != 0)
            if ok.sum() < 20 or ok.mean() < 0.8:
                continue
            quotient = a[ok] / b[ok]
            if quotient.nunique() < 3:
                continue
            for factor in _RATIO_FACTORS:
                expected = factor * quotient
                # Allow for the rate having been rounded to 2 decimals (or 1
                # decimal for percentages) in the source system.
                slack = np.maximum(0.005 * expected.abs(), 0.051 if factor == 100 else 0.0051)
                share = float(((rate[ok] - expected).abs() <= slack).mean())
                if share >= _RATIO_MATCH and (best is None or share > best[0]):
                    best = (share, num, den, factor)
    return None if best is None else (best[1], best[2], best[3])


def describe_measures(df: pd.DataFrame, schema: DatasetSchema, unit_hints: dict[str, str] | None = None) -> dict[str, dict[str, Any]]:
    """Unit and aggregation rule for every measure - decided once here so
    the dashboard payload and the KPI validation can never disagree.

    agg is one of: "sum"; "avg" (mean of the rows); "snapshot" (the latest
    date's balance); "ratio" (factor x sum(num) / sum(den), for a column that
    is itself a ratio of two summed columns)."""
    hints = unit_hints or {}
    out: dict[str, dict[str, Any]] = {}
    for m in schema.measures:
        unit = measure_unit(m.name, m.role, pd.to_numeric(df[m.name], errors="coerce"), hints.get(m.name))
        out[m.name] = {"role": m.role, "unit": unit, "agg": measure_agg(m.name, m.role, unit)}
    summed = [name for name, meta in out.items() if meta["agg"] == "sum"]
    for name, meta in out.items():
        if meta["agg"] == "avg" and len(summed) >= 2:
            ratio = _detect_ratio(df, name, summed)
            if ratio is not None:
                meta.update(agg="ratio", num=ratio[0], den=ratio[1], factor=ratio[2])
    return out


def _num_list(series: pd.Series) -> list:
    """JSON-ready numbers at full working precision. (Rounding to a fixed
    number of decimals would turn a 7.5% discount stored as 0.075 into 0.08.)"""
    arr = pd.to_numeric(series, errors="coerce").to_numpy(dtype=float)
    mask = ~np.isfinite(arr)
    finite = arr[~mask]
    if len(finite) and np.all(finite == np.round(finite)) and np.abs(finite).max() < 2**53:
        return [None if m else int(v) for v, m in zip(arr, mask)]
    return [None if m else float(f"{v:.{_SIG_DIGITS}g}") for v, m in zip(arr, mask)]


def _text_list(series: pd.Series) -> list:
    if pd.api.types.is_datetime64_any_dtype(series):
        has_time = bool((series.dropna() != series.dropna().dt.normalize()).any())
        series = series.dt.strftime("%Y-%m-%d %H:%M" if has_time else "%Y-%m-%d")
    out = []
    for v in series.tolist():
        if v is None or (isinstance(v, float) and np.isnan(v)) or v is pd.NA or v is pd.NaT:
            out.append(None)
        else:
            s = str(v)
            out.append(s if len(s) <= _MAX_TEXT else s[: _MAX_TEXT - 1] + "…")
    return out


def _profile_column(df: pd.DataFrame, col: str, kind: str) -> dict:
    series = df[col]
    n = len(series)
    missing = int(series.isna().sum())
    distinct = int(series.nunique(dropna=True))
    prof: dict[str, Any] = {
        "name": col,
        "kind": kind,
        "missing": missing,
        "missing_pct": round(missing / n * 100, 1) if n else 0.0,
        "distinct": distinct,
        "unique_pct": round(distinct / (n - missing) * 100, 1) if n - missing else 0.0,
    }
    if kind == "measure":
        nums = pd.to_numeric(series, errors="coerce").dropna()
        if len(nums):
            q1, q3 = float(nums.quantile(0.25)), float(nums.quantile(0.75))
            prof.update(
                min=round(float(nums.min()), 2),
                max=round(float(nums.max()), 2),
                mean=round(float(nums.mean()), 2),
                median=round(float(nums.median()), 2),
                p25=round(q1, 2),
                p75=round(q3, 2),
                std=round(float(nums.std(ddof=0)), 2),
                zeros=int((nums == 0).sum()),
                negatives=int((nums < 0).sum()),
                whole=bool((nums == nums.round()).all()),
            )
            try:
                counts, edges = np.histogram(nums, bins=_PROFILE_BINS)
            except ValueError:  # a range too wide to split into bins
                counts = None
            if counts is not None:
                prof["hist"] = [int(c) for c in counts]
                prof["hist_range"] = [round(float(edges[0]), 2), round(float(edges[-1]), 2)]
    elif kind == "date" or pd.api.types.is_datetime64_any_dtype(series):
        valid = pd.to_datetime(series, errors="coerce").dropna()
        if len(valid):
            prof["min"] = valid.min().strftime("%Y-%m-%d")
            prof["max"] = valid.max().strftime("%Y-%m-%d")
    else:
        top = series.dropna().astype(str).value_counts().head(5)
        prof["top"] = [{"value": str(k)[:_MAX_TEXT], "count": int(v)} for k, v in top.items()]
    return prof


def ratio_parts(df: pd.DataFrame, meta: dict[str, Any]) -> tuple[pd.Series, pd.Series]:
    """Numerator and denominator of a ratio measure, blank wherever either
    is blank - a row with no cost must not still add its revenue."""
    num = pd.to_numeric(df[meta["num"]], errors="coerce")
    den = pd.to_numeric(df[meta["den"]], errors="coerce")
    both = num.notna() & den.notna()
    return num.where(both), den.where(both)


def _summarise(df: pd.DataFrame, schema: DatasetSchema, measure_meta: dict[str, dict[str, Any]], max_groups: int) -> pd.DataFrame | None:
    """The rows collapsed to one line per (day, category combination), with
    each measure summed and a row count - or None if that is still more than
    `max_groups` lines.

    Everything the dashboard computes - totals, averages, latest balances,
    ratios, breakdowns, trends, comparisons - is filtered by day and by
    category only, so it can be computed exactly from these lines. A large
    file therefore usually reaches the browser with exact numbers instead
    of as a sample.
    """
    keys: dict[str, pd.Series] = {}
    if schema.date_column:
        keys["__day"] = df[schema.date_column].dt.normalize()
    for d in schema.dimensions:
        keys[d.name] = df[d.name]
    if not keys:
        return None
    frame = pd.DataFrame(keys)
    for m in schema.measures:
        frame[m.name] = pd.to_numeric(df[m.name], errors="coerce")
    ratio_cols = []
    for m in schema.measures:
        if measure_meta[m.name]["agg"] == "ratio":
            frame[f"__num:{m.name}"], frame[f"__den:{m.name}"] = ratio_parts(df, measure_meta[m.name])
            ratio_cols += [f"__num:{m.name}", f"__den:{m.name}"]
    by = list(keys)
    grouped = frame.groupby(by, dropna=False, sort=False, observed=True)
    if grouped.ngroups > max_groups:
        return None
    sizes = grouped.size()
    value_cols = [m.name for m in schema.measures] + ratio_cols
    out = grouped[value_cols].sum(min_count=1) if value_cols else pd.DataFrame(index=sizes.index)
    out["__rows"] = sizes
    for m in schema.measures:
        if measure_meta[m.name]["agg"] == "avg":
            out[f"__count:{m.name}"] = grouped[m.name].count()
    out = out.reset_index()
    if "__day" in out:
        out = out.sort_values("__day", kind="stable").reset_index(drop=True)
    return out


def build_dataset_payload(
    df: pd.DataFrame,
    schema: DatasetSchema,
    max_rows: int | None = None,
    measure_meta: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """The dataset in the compact columnar layout the dashboard filters and
    aggregates in the browser. One of three modes, always the most exact
    that fits within `max_rows`:

    * "rows"       - every row;
    * "summarised" - one line per day and category combination (exact);
    * "sampled"    - a random sample of rows; additive figures are scaled
                     back up in the browser and shown as estimates.
    """
    if max_rows is None:
        max_rows = max(2_000, min(settings.MAX_DASHBOARD_ROWS, settings.MAX_DASHBOARD_CELLS // max(len(df.columns), 1)))
    if measure_meta is None:
        measure_meta = describe_measures(df, schema)
    total = len(df)
    profile = [_profile_column(df, col, _column_kind(col, schema)) for col in df.columns]

    summary = _summarise(df, schema, measure_meta, max_rows) if total > max_rows else None
    if summary is not None:
        return _summary_payload(summary, schema, measure_meta, total, profile)

    work = df
    mode = "rows"
    if total > max_rows:
        # A random (not evenly spaced) sample: exports often cycle through
        # stores or products in a fixed order, and every-Nth-row sampling
        # can then land on the same few. Seeded, so the same file always
        # gives the same dashboard.
        idx = np.sort(np.random.default_rng(_SAMPLE_SEED).choice(total, size=max_rows, replace=False))
        work = df.iloc[idx]
        mode = "sampled"

    columns: list[dict[str, Any]] = []
    date_values: list | None = None
    measures: list[dict[str, Any]] = []
    dimensions: list[dict[str, Any]] = []
    extras: list[dict[str, Any]] = []
    for col in df.columns:
        kind = _column_kind(col, schema)
        if kind == "date":
            date_values = _day_list(work[col])
            columns.append({"name": col, "kind": "date"})
        elif kind == "measure":
            meta = measure_meta[col]
            entry = {"name": col, **meta, "values": _num_list(work[col])}
            if meta["agg"] == "ratio":
                num, den = ratio_parts(work, meta)
                entry.update(num_values=_num_list(num), den_values=_num_list(den))
            measures.append(entry)
            columns.append({"name": col, "kind": "measure", **meta})
        elif kind == "dimension":
            dimensions.append(_dimension_entry(col, schema, work[col]))
            columns.append({"name": col, "kind": "dimension", "role": dimensions[-1]["role"]})
        else:
            extras.append({"name": col, "values": _text_list(work[col])})
            columns.append({"name": col, "kind": kind})

    return {
        "mode": mode,
        "n": len(work),
        "total_rows": total,
        "sampled": mode == "sampled",
        "columns": columns,
        "date": {"name": schema.date_column, "values": date_values} if schema.date_column and date_values is not None else None,
        "measures": measures,
        "dimensions": dimensions,
        "extras": extras,
        "profile": profile,
    }


def _column_kind(col: str, schema: DatasetSchema) -> str:
    if col == schema.date_column:
        return "date"
    if any(m.name == col for m in schema.measures):
        return "measure"
    if any(d.name == col for d in schema.dimensions):
        return "dimension"
    if col in schema.ids:
        return "id"
    return "date2" if col in schema.other_dates else "text"


def _day_list(series: pd.Series) -> list:
    parsed = pd.to_datetime(series, errors="coerce")
    days = ((parsed.dt.normalize() - _EPOCH) // pd.Timedelta(days=1)).to_numpy(dtype=float)
    return [None if np.isnan(v) else int(v) for v in days]


def _dimension_entry(col: str, schema: DatasetSchema, values: pd.Series) -> dict[str, Any]:
    codes, uniques = pd.factorize(values, sort=False)
    role = next(d.role for d in schema.dimensions if d.name == col)
    return {"name": col, "role": role, "dict": _text_list(pd.Series(uniques, dtype=object)), "codes": [int(c) for c in codes]}


def _summary_payload(summary: pd.DataFrame, schema: DatasetSchema, measure_meta: dict[str, dict[str, Any]], total: int, profile: list) -> dict[str, Any]:
    columns: list[dict[str, Any]] = []
    measures: list[dict[str, Any]] = []
    dimensions: list[dict[str, Any]] = []
    date_values = None
    if schema.date_column:
        date_values = _day_list(summary["__day"])
        columns.append({"name": schema.date_column, "kind": "date"})
    for d in schema.dimensions:
        dimensions.append(_dimension_entry(d.name, schema, summary[d.name]))
        columns.append({"name": d.name, "kind": "dimension", "role": d.role})
    for m in schema.measures:
        meta = measure_meta[m.name]
        entry = {"name": m.name, **meta, "values": _num_list(summary[m.name])}
        if meta["agg"] == "avg":
            entry["counts"] = _num_list(summary[f"__count:{m.name}"])
        elif meta["agg"] == "ratio":
            entry.update(num_values=_num_list(summary[f"__num:{m.name}"]), den_values=_num_list(summary[f"__den:{m.name}"]))
        measures.append(entry)
        columns.append({"name": m.name, "kind": "measure", **meta})
    columns.append({"name": "Rows", "kind": "weight"})
    return {
        "mode": "summarised",
        "n": len(summary),
        "total_rows": total,
        "sampled": False,
        "weights": _num_list(summary["__rows"]),
        "columns": columns,
        "date": {"name": schema.date_column, "values": date_values} if date_values is not None else None,
        "measures": measures,
        "dimensions": dimensions,
        "extras": [],
        "profile": profile,
    }
