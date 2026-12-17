"""Data quality: the list of issues found in a dataset and the score built
from them.

Issues come from two places:

* the cleaning log (cleaning.py) - things that were detected and either
  fixed automatically (`status: "fixed"`) or left alone because that step is
  switched off (`status: "open"`, with `fix` naming the step that would
  repair it);
* checks run on the cleaned data for problems no automatic step should
  paper over - missing values, outliers, repeated keys, impossible dates.

The score is the weighted average of four dimensions (completeness,
validity, uniqueness, consistency). Each issue takes points off its
dimension in proportion to how much of the data it touches, so the score is
explainable: every lost point traces back to a listed issue. `score_before`
is the same sum with the auto-fixed issues counted, i.e. the file as
uploaded.
"""

from __future__ import annotations

import math
from typing import Any

import pandas as pd

from app.services import data_analysis_service as das

DIMENSIONS = [
    ("completeness", "Completeness", 0.35, "Are values present?"),
    ("validity", "Validity", 0.25, "Are values the right type and in a sane range?"),
    ("uniqueness", "Uniqueness", 0.20, "Is anything counted twice?"),
    ("consistency", "Consistency", 0.20, "Is the same thing always written the same way?"),
]

# kind -> (dimension, points lost per 1% of data affected, most points it can cost)
_PENALTY: dict[str, tuple[str, float, float]] = {
    "missing": ("completeness", 3, 60),
    "empty_rows": ("completeness", 2, 10),
    "numbers_as_text": ("validity", 4, 30),
    "dates_as_text": ("validity", 3, 20),
    "invalid_values": ("validity", 5, 25),
    "mixed_types": ("validity", 5, 25),
    "outliers": ("validity", 3, 15),
    "negative_values": ("validity", 1, 5),
    "date_range": ("validity", 4, 15),
    "duplicate_rows": ("uniqueness", 4, 40),
    "total_rows": ("uniqueness", 10, 25),
    "duplicate_keys": ("uniqueness", 4, 20),
    "whitespace": ("consistency", 2, 15),
    "blank_markers": ("consistency", 3, 20),
    "label_variants": ("consistency", 4, 20),
    "similar_labels": ("consistency", 4, 15),
    "date_format": ("consistency", 0, 0),  # flat penalty, set on the issue
    "constant": ("consistency", 0, 0),
    "truncated": ("completeness", 0, 0),
}

# cleaning step -> (issue kind, title for one column, title for whole table)
_STEP_ISSUES: dict[str, tuple[str, str]] = {
    "trim_text": ("whitespace", "Stray spaces"),
    "null_placeholders": ("blank_markers", "Blank markers such as N/A or -"),
    "drop_empty_rows": ("empty_rows", "Completely empty rows"),
    "remove_total_rows": ("total_rows", "Total / subtotal rows inside the data"),
    "parse_numbers": ("numbers_as_text", "Numbers stored as text"),
    "parse_dates": ("dates_as_text", "Dates stored as text"),
    "standardize_categories": ("label_variants", "Same label, different capitalisation or spacing"),
    "merge_similar_labels": ("similar_labels", "Labels that look like typos of another label"),
    "drop_duplicates": ("duplicate_rows", "Duplicate rows"),
}
_SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
_MAX_OUTLIER_SHARE = 0.03


def _plural(n: int, noun: str) -> str:
    return f"{n:,} {noun}{'' if n == 1 else 's'}"


def _verb(n: int, one: str, many: str) -> str:
    return one if n == 1 else many


def _share(count: int, total: int) -> str:
    pct = count / max(total, 1) * 100
    return "under 0.1%" if 0 < pct < 0.05 else f"{pct:.1f}%"


def _severity(kind: str, share: float) -> str:
    """`share` is the fraction of rows affected."""
    if kind in ("total_rows", "truncated", "mixed_types"):
        return "high"
    if kind == "duplicate_rows":
        return "high" if share >= 0.05 else "medium"
    if kind in ("numbers_as_text", "dates_as_text", "invalid_values", "duplicate_keys", "date_range"):
        return "high" if share >= 0.2 else "medium"
    if kind == "missing":
        return "high" if share >= 0.3 else "medium" if share >= 0.05 else "low"
    if kind == "outliers":
        return "medium" if share >= 0.01 else "low"
    if kind in ("whitespace", "blank_markers", "label_variants"):
        return "medium" if share >= 0.2 else "low"
    return "low"


class _Issues:
    def __init__(self, n_rows: int, n_cols: int) -> None:
        self.n_rows = max(n_rows, 1)
        self.n_cells = max(n_rows * n_cols, 1)
        self.items: list[dict[str, Any]] = []

    def add(
        self,
        kind: str,
        title: str,
        detail: str,
        *,
        column: str | None = None,
        count: int = 0,
        row_level: bool = False,
        status: str = "open",
        fix: str | None = None,
        examples: list[str] | None = None,
        severity: str | None = None,
        flat_penalty: float | None = None,
    ) -> None:
        dimension, per_pct, cap = _PENALTY[kind]
        share_of_rows = count / self.n_rows
        rate_pct = (count / self.n_rows if row_level else count / self.n_cells) * 100
        penalty = flat_penalty if flat_penalty is not None else min(cap, rate_pct * per_pct)
        self.items.append(
            {
                "id": f"{kind}:{column or '*'}",
                "kind": kind,
                "category": dimension,
                "severity": severity or _severity(kind, share_of_rows),
                "status": status,
                "column": column,
                "title": title,
                "detail": detail,
                "count": int(count),
                "pct": round(share_of_rows * 100, 1),
                "examples": examples or [],
                "fix": fix,
                "_penalty": float(penalty),
            }
        )


def _from_cleaning(issues: _Issues, report: dict[str, Any]) -> None:
    for step in report["steps"]:
        kind, title = _STEP_ISSUES[step["id"]]
        status = "fixed" if step["enabled"] else "open"
        row_level = step["unit"] == "rows"
        for f in step["details"]:
            n = f["count"]
            if row_level:
                done = {"empty_rows": "removed", "total_rows": "removed so totals aren't doubled", "duplicate_rows": "removed"}[kind]
                todo = {
                    "empty_rows": f"{_verb(n, 'is', 'are')} completely blank",
                    "total_rows": f"{_verb(n, 'is a total', 'are totals')} of other rows and would be counted twice",
                    "duplicate_rows": f"{_verb(n, 'is an exact copy', 'are exact copies')} of an earlier row" + ("" if step["default"] else f" - {_verb(n, 'it may be a real repeat transaction, so it was', 'they may be real repeat transactions, so they were')} kept"),
                }[kind]
                detail = f"{_plural(n, 'row')} {done}." if status == "fixed" else f"{_plural(n, 'row')} {todo}."
            elif kind == "numbers_as_text":
                detail = f"{_plural(n, 'value')} {'converted to numbers' if status == 'fixed' else _verb(n, 'is', 'are') + ' text, so this column cannot be totalled'}."
            elif kind == "dates_as_text":
                detail = f"{_plural(n, 'value')} {'converted to dates' if status == 'fixed' else _verb(n, 'is', 'are') + ' text, so this column cannot be used on a timeline'}."
            elif kind == "blank_markers":
                detail = f"{_plural(n, 'value')} {'now treated as missing' if status == 'fixed' else _verb(n, 'is a placeholder, not a real value', 'are placeholders, not real values')}."
            elif kind == "whitespace":
                detail = f"{_plural(n, 'value')} {'trimmed' if status == 'fixed' else _verb(n, 'has', 'have') + ' leading, trailing or doubled spaces'}."
            elif kind == "label_variants":
                detail = f"{_plural(n, 'value')} {'unified to the most common spelling' if status == 'fixed' else _verb(n, 'is', 'are') + ' spelled differently from the same label elsewhere, splitting one group into several'}."
            else:  # similar_labels
                detail = f"{_plural(n, 'value')} {'merged into the label they resemble' if status == 'fixed' else _verb(n, 'uses', 'use') + ' a rare label that closely resembles a common one'}."
            if f.get("note") and kind not in ("numbers_as_text", "dates_as_text"):
                detail = f"{detail} {f['note']}"
            issues.add(kind, title, detail, column=f["column"], count=n, row_level=row_level, status=status, fix=step["id"], examples=f["examples"])

            # Values that could not be converted stay blank - always open.
            if f.get("invalid") and step["enabled"]:
                what = "numbers" if kind == "numbers_as_text" else "dates"
                issues.add(
                    "invalid_values",
                    f"Values that aren't valid {what}",
                    f"{_plural(f['invalid'], 'value')} could not be read as {what} and {_verb(f['invalid'], 'was', 'were')} left blank.",
                    column=f["column"],
                    count=f["invalid"],
                    examples=f.get("invalid_examples"),
                )

    for f in report["_mixed"]:
        issues.add("mixed_types", "Numbers and text mixed in one column", f["note"], column=f["column"], count=f["count"], examples=f["examples"])
    for f in report["_date_doubts"]:
        mixed = f["kind"] == "mixed"
        issues.add(
            "date_format",
            "Mixed date formats" if mixed else "Ambiguous date format",
            f["note"],
            column=f["column"],
            count=f["count"],
            examples=f["examples"],
            severity="medium" if mixed else "low",
            flat_penalty=8 if mixed else 2,
        )


def _fmt_num(v: float) -> str:
    return f"{v:,.0f}" if abs(v) >= 100 or float(v).is_integer() else f"{v:,.2f}"


def _from_data(issues: _Issues, df: pd.DataFrame, schema: das.DatasetSchema) -> int:
    """Checks on the cleaned data. Returns the number of rows with an
    unusual value in any measure."""
    n = len(df)

    missing = df.isna().sum()
    for col, count in missing[missing > 0].sort_values(ascending=False).items():
        count = int(count)
        issues.add("missing", "Missing values", f"{_plural(count, 'value')} ({_share(count, n)} of rows) {_verb(count, 'is', 'are')} blank.", column=str(col), count=count)

    for col in schema.ids:
        valid = df[col].dropna()
        if len(valid) < 20:
            continue
        distinct = valid.nunique()
        repeats = len(valid) - distinct
        if repeats and distinct >= 0.98 * len(valid):
            dupes = valid[valid.duplicated(keep=False)]
            issues.add(
                "duplicate_keys",
                "Repeated values in an identifier",
                f"{col} is unique for almost every row, but {_plural(repeats, 'row')} {_verb(repeats, 'reuses', 'reuse')} an earlier value - possibly double entries.",
                column=col,
                count=repeats,
                row_level=True,
                examples=[str(v) for v in dupes.unique()[:4]],
            )

    group_col = next((d.name for role in ("product", "category", "region") for d in schema.dimensions if d.role == role), None)
    flagged = pd.Series(False, index=df.index)
    for m in schema.measures:
        values = pd.to_numeric(df[m.name], errors="coerce")
        mask = das._grouped_outlier_mask(df, group_col, m.name) if group_col else das._iqr_outlier_mask(values).fillna(False)
        count = int(mask.sum())
        # Outliers are rare by definition. A column with only a few distinct
        # values, or where a large share of rows is "unusual", just has a
        # skewed shape - flagging it would be noise.
        if values.nunique() <= 10 or count > _MAX_OUTLIER_SHARE * n:
            count = 0
        if count:
            flagged |= mask
            extreme = values[mask]
            order = (extreme - values.median()).abs().sort_values(ascending=False).index[:4]
            within = f" for its {group_col.lower()}" if group_col else ""
            issues.add(
                "outliers",
                "Unusual values",
                f"{_plural(count, 'value')} {_verb(count, 'sits', 'sit')} far outside the normal range{within} (typical value {_fmt_num(float(values.median()))}). Worth checking for entry errors.",
                column=m.name,
                count=count,
                row_level=True,
                examples=[_fmt_num(float(extreme[i])) for i in order],
            )

        negatives = values < 0
        neg = int(negatives.sum())
        if neg and neg <= 0.05 * n and m.role in ("revenue", "quantity", "price", "cost", "measure"):
            issues.add(
                "negative_values",
                "Negative values",
                f"{_plural(neg, 'value')} {_verb(neg, 'is', 'are')} negative in a column that is otherwise positive - returns, credits or sign errors.",
                column=m.name,
                count=neg,
                row_level=True,
                examples=[_fmt_num(float(v)) for v in values[negatives].head(4)],
            )

    if schema.date_column:
        dates = df[schema.date_column]
        if getattr(dates.dt, "tz", None) is not None:
            dates = dates.dt.tz_localize(None)
        future = dates > pd.Timestamp.now() + pd.Timedelta(days=1)
        ancient = dates < pd.Timestamp("1950-01-01")
        bad = future | ancient
        count = int(bad.sum())
        if count:
            parts = []
            if future.any():
                parts.append(f"{_plural(int(future.sum()), 'date')} in the future")
            if ancient.any():
                parts.append(f"{_plural(int(ancient.sum()), 'date')} before 1950")
            issues.add(
                "date_range",
                "Dates outside a plausible range",
                f"{' and '.join(parts)}. These stretch the timeline and skew period comparisons.",
                column=schema.date_column,
                count=count,
                row_level=True,
                examples=[f"{d:%Y-%m-%d}" for d in dates[bad].head(4)],
            )

    for col in schema.ignored:
        issues.add("constant", "Column holds a single value", "Every row has the same value, so the column carries no information and is left out of the analysis.", column=col, count=0)

    return int(flagged.sum())


def _scores(items: list[dict[str, Any]], include_fixed: bool) -> tuple[int, dict[str, int]]:
    lost = {d[0]: 0.0 for d in DIMENSIONS}
    for item in items:
        if item["status"] == "open" or include_fixed:
            lost[item["category"]] += item["_penalty"]
    # Rounded down, so a perfect 100 always means nothing at all was found.
    by_dim = {k: max(0, math.floor(100 - v)) for k, v in lost.items()}
    overall = sum(max(0.0, 100 - lost[d[0]]) * d[2] for d in DIMENSIONS)
    return int(math.floor(overall + 1e-9)), by_dim


def assess(df: pd.DataFrame, schema: das.DatasetSchema, cleaning_report: dict[str, Any], ingest_meta: dict[str, Any]) -> dict[str, Any]:
    """Returns {"health": ..., "issues": [...]} for the cleaned `df`."""
    n_rows, n_cols = len(df), len(df.columns)
    issues = _Issues(max(cleaning_report["rows_before"], n_rows), n_cols)

    if ingest_meta.get("truncated"):
        total = ingest_meta.get("rows_in_file")
        more = f"about {total:,}" if total and not ingest_meta.get("rows_in_file_exact", True) else f"{total:,}" if total else "more"
        issues.add(
            "truncated",
            "File is larger than the analysis limit",
            f"Only the first {ingest_meta['rows_read']:,} of {more} rows were analysed, so every total understates the full file.",
            count=0,
            severity="high",
        )

    _from_cleaning(issues, cleaning_report)
    anomaly_rows = _from_data(issues, df, schema)

    score, by_dim = _scores(issues.items, include_fixed=False)
    score_before, by_dim_before = _scores(issues.items, include_fixed=True)

    total_cells = n_rows * n_cols
    missing_cells = int(df.isna().sum().sum())
    duplicate_rows = int(df.duplicated().sum()) if n_rows else 0

    date_span_label = None
    if schema.date_column:
        dates = df[schema.date_column].dropna()
        if len(dates):
            date_span_label = das.format_span_label((dates.max() - dates.min()).days)

    items = sorted(issues.items, key=lambda i: (i["status"] != "open", _SEVERITY_ORDER[i["severity"]], -i["count"]))
    for item in items:
        del item["_penalty"]

    health = {
        "score": score,
        "score_before": score_before,
        "dimensions": [
            {"id": d[0], "label": d[1], "question": d[3], "score": by_dim[d[0]], "score_before": by_dim_before[d[0]]} for d in DIMENSIONS
        ],
        "rows_analyzed": n_rows,
        "columns_detected": n_cols,
        "missing_pct": round(missing_cells / total_cells * 100, 1) if total_cells else 0.0,
        "duplicate_pct": round(duplicate_rows / n_rows * 100, 1) if n_rows else 0.0,
        "anomaly_count": anomaly_rows,
        "date_span_label": date_span_label,
        "issues_open": sum(1 for i in items if i["status"] == "open"),
        "issues_fixed": sum(1 for i in items if i["status"] == "fixed"),
    }
    return {"health": health, "issues": items}
