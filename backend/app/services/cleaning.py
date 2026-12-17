"""Smart, explainable data cleaning.

A fixed sequence of steps runs on every dataset before anything is
calculated. Each step both *detects* a kind of mess and (when enabled)
*fixes* it, and records exactly what it found - column, how many values,
before/after examples - so the dashboard can show a cleaning log instead of
quietly changing numbers.

Rules the steps follow:

* Only repairs that don't change what a value means are on by default
  (trimming spaces, "1,200" -> 1200, "NORTH" -> "North"). Nothing is ever
  imputed or guessed.
* Repairs that could be a judgement call (dropping duplicate rows when there
  is no row identifier, merging look-alike labels) are off by default and
  reported as open issues the user can switch on.
* A disabled step still detects, so its findings show up as open issues.

    run(df, options) -> (cleaned_df, report)
"""

from __future__ import annotations

import difflib
import re
from typing import Any, Callable

import numpy as np
import pandas as pd

_MAX_EXAMPLES = 4
_PARSE_THRESHOLD = 0.9  # share of non-blank values that must convert
_MIXED_FLOOR = 0.2

_WS_RUN = re.compile(r"\s+")
_NULL_TOKENS = {
    "", "na", "n/a", "n.a.", "nan", "null", "#n/a", "#na", "#value!", "#ref!", "#div/0!", "#name?", "#null!",
    "-", "--", "?", "??", "not available", "missing", "(blank)", "undefined",
}
_TOTAL_LABEL = re.compile(r"^(grand\s+|sub[\s-]*|overall\s+|net\s+)?totals?\s*:?$", re.I)
_NUM_JUNK = re.compile(r"(?i)₹|\$|€|£|¥|\brs\.?|\binr\b|\busd\b|\beur\b|\bgbp\b|,|\s|%|[()]")
_ID_NAME = re.compile(
    r"(^id$|_id$|\bid$|^sr\.?\s*no\.?$|^s\.?\s*no\.?$|code$|^no\.?$|number$|phone|mobile|zip|pin\s?code|postal|gstin?|\bpan\b)",
    re.I,
)
_DATE_NAME = re.compile(r"date|time|day|month|period|\bdob\b|timestamp", re.I)
_STRICT_DATE_NAME = re.compile(r"(?<!up)date|\bdob\b|timestamp", re.I)
_DATEISH = re.compile(
    r"^\s*(\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}"
    r"|\d{1,2}[-\s/]?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[-\s/,]*\d{2,4}"
    r"|(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[-\s/,.]*\d{1,4}([-\s/,]+\d{2,4})?"
    r"|\d{4}[-/]\d{1,2})",
    re.I,
)
_TZ_SUFFIX = re.compile(r"\s*(Z|UTC|GMT|[+-]\d{2}:?\d{2})\s*$", re.I)
_DMY = re.compile(r"^\s*(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})")
_EXTRA_DATE_FORMATS = ["%b-%y", "%b %y", "%b-%Y", "%b %Y", "%B %Y", "%B-%Y", "%Y-%m", "%Y/%m", "%m-%Y", "%m/%Y", "%d-%b-%y"]

# id, label, what it does, default
STEPS: list[tuple[str, str, str, bool | None]] = [
    ("trim_text", "Trim stray spaces", "Removes leading, trailing and doubled spaces in text cells.", True),
    ("null_placeholders", "Recognise blank markers", "Treats markers such as N/A, -, null and #N/A as missing values.", True),
    ("drop_empty_rows", "Drop empty rows", "Removes rows where every cell is blank.", True),
    ("remove_total_rows", "Remove total rows", "Removes Total / Subtotal rows so they aren't counted twice.", True),
    ("parse_numbers", "Convert numbers stored as text", "Reads values like ₹1,200, 45% and (300) as numbers.", True),
    ("parse_dates", "Convert dates stored as text", "Reads text and spreadsheet serial dates as real dates.", True),
    ("standardize_categories", "Unify label spelling", "Merges labels that differ only by capitalisation or spacing.", True),
    ("merge_similar_labels", "Merge look-alike labels", "Merges a rare label into a common one it almost matches (likely typos).", False),
    # Default depends on the data: on when rows carry a unique identifier.
    ("drop_duplicates", "Remove duplicate rows", "Removes rows that are exact copies of an earlier row.", None),
]
STEP_IDS = [s[0] for s in STEPS]


def normalize_options(options: dict[str, Any] | None) -> dict[str, bool]:
    """Keep only known step ids with real booleans - this arrives from a
    form field."""
    if not isinstance(options, dict):
        return {}
    return {k: v for k, v in options.items() if k in STEP_IDS and isinstance(v, bool)}


def options_key(options: dict[str, bool]) -> str:
    return ",".join(f"{k}={int(v)}" for k, v in sorted(options.items())) or "auto"


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def _is_text(series: pd.Series) -> bool:
    return pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series)


def _text_columns(df: pd.DataFrame) -> list[str]:
    return [c for c in df.columns if _is_text(df[c])]


def _show(value: Any) -> str:
    s = str(value)
    return s if len(s) <= 40 else s[:39] + "…"


def _examples(values) -> list[str]:
    out: list[str] = []
    for v in values:
        s = _show(v)
        if s not in out:
            out.append(s)
        if len(out) >= _MAX_EXAMPLES:
            break
    return out


def _uniques(series: pd.Series) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(codes, unique values, row count per unique). Text work is done once
    per distinct value rather than once per row, which is what keeps a
    300,000-row file fast."""
    codes, uniques = pd.factorize(series, use_na_sentinel=True)
    counts = np.bincount(codes[codes >= 0], minlength=len(uniques))
    return codes, np.asarray(uniques, dtype=object), counts


def _remap(series: pd.Series, codes: np.ndarray, new_uniques: np.ndarray) -> pd.Series:
    values = np.empty(len(series), dtype=object)
    values[:] = np.nan
    hit = codes >= 0
    values[hit] = new_uniques[codes[hit]]
    return pd.Series(values, index=series.index, name=series.name)


def _finding(column: str | None, count: int, examples: list[str] | None = None, note: str | None = None, **extra: Any) -> dict[str, Any]:
    return {"column": column, "count": int(count), "examples": examples or [], "note": note, **extra}


# --------------------------------------------------------------------------
# Steps. Each returns (df, findings); df is only changed when `apply`.
# --------------------------------------------------------------------------


def _trim_text(df: pd.DataFrame, apply: bool, ctx: dict) -> tuple[pd.DataFrame, list[dict]]:
    findings = []
    for col in _text_columns(df):
        codes, uniques, counts = _uniques(df[col])
        new = uniques.copy()
        changed = np.zeros(len(uniques), dtype=bool)
        for i, u in enumerate(uniques):
            if isinstance(u, str):
                t = _WS_RUN.sub(" ", u.strip())
                if t != u:
                    new[i], changed[i] = t, True
        if changed.any():
            findings.append(_finding(col, counts[changed].sum(), _examples(f"'{u}'" for u in uniques[changed])))
            if apply:
                df[col] = _remap(df[col], codes, new)
    return df, findings


def _null_placeholders(df: pd.DataFrame, apply: bool, ctx: dict) -> tuple[pd.DataFrame, list[dict]]:
    findings = []
    for col in _text_columns(df):
        codes, uniques, counts = _uniques(df[col])
        is_null = np.array([isinstance(u, str) and u.strip().casefold() in _NULL_TOKENS for u in uniques], dtype=bool)
        if is_null.any():
            findings.append(_finding(col, counts[is_null].sum(), _examples(f"'{u}'" for u in uniques[is_null])))
            if apply:
                new = uniques.copy()
                new[is_null] = np.nan
                df[col] = _remap(df[col], codes, new)
    return df, findings


def _drop_empty_rows(df: pd.DataFrame, apply: bool, ctx: dict) -> tuple[pd.DataFrame, list[dict]]:
    empty = df.isna().all(axis=1)
    n = int(empty.sum())
    if not n:
        return df, []
    if apply:
        df = df.loc[~empty]
    return df, [_finding(None, n)]


def _remove_total_rows(df: pd.DataFrame, apply: bool, ctx: dict) -> tuple[pd.DataFrame, list[dict]]:
    text_cols = _text_columns(df)
    if not text_cols or len(df) < 3:
        return df, []
    hit = pd.Series(False, index=df.index)
    for col in text_cols:
        labels = [u for u in df[col].dropna().unique() if isinstance(u, str) and _TOTAL_LABEL.match(u.strip())]
        if labels:
            hit |= df[col].isin(labels)
    if not hit.any():
        return df, []
    # A real total row labels one cell and leaves the other descriptive
    # cells empty. A "Total" that sits in an otherwise fully described row
    # is a legitimate category value - leave it.
    if len(text_cols) > 1:
        blank_share = df.loc[hit, text_cols].isna().sum(axis=1) / (len(text_cols) - 1)
        hit.loc[hit] = (blank_share >= 0.5).to_numpy()
    n = int(hit.sum())
    if not n or n > len(df) * 0.2:
        return df, []
    examples = _examples(" | ".join(_show(v) for v in row if pd.notna(v)) for row in df.loc[hit].head(_MAX_EXAMPLES).itertuples(index=False))
    if apply:
        df = df.loc[~hit]
    return df, [_finding(None, n, examples)]


_EU_BOTH = re.compile(r"\d\.\d{3}(\.\d{3})*,\d")  # 1.234,50
_US_BOTH = re.compile(r"\d,\d{3}(,\d{3})*\.\d")  # 1,234.50
_COMMA_DECIMAL = re.compile(r"^[^\d]*-?\d+,(\d{1,2}|\d{4,})[^\d]*$")  # 3,25 - not a thousands group
_DOT_DECIMAL = re.compile(r"^[^\d]*-?\d+\.(\d{1,2}|\d{4,})[^\d]*$")  # 3.25


def uses_decimal_comma(texts: list[str]) -> bool:
    """True when a column's numbers are written the European way - comma for
    decimals, dot (or space) for thousands: 1.234,50 and 3,25.

    Decided from the column as a whole, and only on unambiguous evidence: a
    value like "1,234" could be either, so it counts for neither side.
    """
    eu = us = 0
    for t in texts:
        if _EU_BOTH.search(t) or _COMMA_DECIMAL.match(t):
            eu += 1
        elif _US_BOTH.search(t) or _DOT_DECIMAL.match(t):
            us += 1
    return eu > 0 and us == 0


def _to_number(uniques: np.ndarray, decimal_comma: bool = False) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(numbers, was_text, had_percent_sign) per unique value; NaN where the
    value doesn't read as a number. With `decimal_comma`, "1.234,50" is
    1234.5 rather than 1.2345."""
    nums = np.full(len(uniques), np.nan)
    was_text = np.zeros(len(uniques), dtype=bool)
    pct = np.zeros(len(uniques), dtype=bool)
    for i, u in enumerate(uniques):
        if isinstance(u, str):
            was_text[i] = True
            t = u.strip()
            negative = t.startswith("(") and t.endswith(")")
            pct[i] = t.endswith("%")
            if decimal_comma:
                t = t.replace(".", "").replace(",", ".")
            t = _NUM_JUNK.sub("", t)
            if t.endswith("-"):  # trailing minus, as some ERPs export it
                t, negative = t[:-1], True
            try:
                v = float(t)
            except ValueError:
                continue
            if np.isfinite(v):
                nums[i] = -v if negative else v
        elif isinstance(u, (int, float, np.integer, np.floating)) and not isinstance(u, bool):
            nums[i] = float(u)
    return nums, was_text, pct


def _parse_numbers(df: pd.DataFrame, apply: bool, ctx: dict) -> tuple[pd.DataFrame, list[dict]]:
    findings = []
    for col in _text_columns(df):
        if _ID_NAME.search(col):
            continue
        codes, uniques, counts = _uniques(df[col])
        total = counts.sum()
        if not total:
            continue
        decimal_comma = uses_decimal_comma([u for u in uniques if isinstance(u, str)])
        nums, was_text, pct = _to_number(uniques, decimal_comma)
        ok = ~np.isnan(nums)
        share = counts[ok].sum() / total
        text_ok = ok & was_text
        if share < _MIXED_FLOOR or not was_text.any():
            continue
        # "00123" is a code, not the number 123.
        leading_zero = np.array([isinstance(u, str) and re.match(r"^\s*0\d", u) is not None for u in uniques], dtype=bool)
        if counts[leading_zero & ok].sum() > counts[ok].sum() * 0.2:
            continue
        bad = ~ok
        if share < _PARSE_THRESHOLD:
            ctx["mixed"].append(
                _finding(
                    col,
                    counts[bad].sum(),
                    _examples(uniques[bad]),
                    f"{int(counts[ok].sum()):,} values are numbers and {int(counts[bad].sum()):,} are text, so the column can't be totalled.",
                )
            )
            continue
        pct_share = counts[pct & ok].sum() / max(counts[text_ok].sum(), 1)
        if pct_share >= 0.8:
            ctx["unit_hints"][col] = "pct"
        formatted = text_ok & np.array([isinstance(u, str) and _NUM_JUNK.search(u.strip()) is not None for u in uniques], dtype=bool)
        examples = _examples(f"{u.strip()} → {nums[i]:g}" for i, u in enumerate(uniques) if formatted[i]) or _examples(
            f"'{u}' → {nums[i]:g}" for i, u in enumerate(uniques) if text_ok[i]
        )
        notes = []
        if decimal_comma:
            notes.append("Read with a comma as the decimal separator (1.234,50 = 1234.5).")
        if bad.any():
            notes.append(f"{int(counts[bad].sum()):,} value(s) weren't numbers and were left blank.")
        findings.append(
            _finding(
                col,
                counts[text_ok].sum(),
                examples,
                " ".join(notes) or None,
                invalid=int(counts[bad].sum()),
                invalid_examples=_examples(uniques[bad]),
                decimal_comma=decimal_comma,
            )
        )
        if apply:
            values = np.full(len(df), np.nan)
            hit = codes >= 0
            values[hit] = nums[codes[hit]]
            df[col] = values
    return df, findings


def _infer_dayfirst(texts: list[str]) -> tuple[bool, str | None]:
    """For 03/04/2024-style values: (day comes first?, why that's uncertain)."""
    day_first = month_first = slashed = 0
    for t in texts:
        m = _DMY.match(t)
        if not m:
            continue
        slashed += 1
        a, b = int(m.group(1)), int(m.group(2))
        if a > 12 >= b:
            day_first += 1
        elif b > 12 >= a:
            month_first += 1
    if not slashed:
        return True, None
    if day_first and month_first:
        return day_first >= month_first, "mixed"
    if not day_first and not month_first:
        return True, "ambiguous"
    return day_first > 0, None


def parse_datetimes(values: pd.Series, dayfirst: bool = False) -> pd.Series:
    """Text to naive datetimes, NaT where unreadable. Mixed time-zone offsets
    (+05:30 here, Z there), which pandas either rejects or returns as loose
    objects, are dropped: each value's own local date and time is what a
    business report means, so nothing is shifted to UTC."""
    try:
        parsed = pd.to_datetime(values, errors="coerce", format="mixed", dayfirst=dayfirst)
    except (ValueError, TypeError):
        parsed = None
    if parsed is None or not pd.api.types.is_datetime64_any_dtype(parsed):
        stripped = values.map(lambda v: _TZ_SUFFIX.sub("", v) if isinstance(v, str) else v)
        parsed = pd.to_datetime(stripped, errors="coerce", format="mixed", dayfirst=dayfirst)
    if getattr(parsed.dt, "tz", None) is not None:
        parsed = parsed.dt.tz_localize(None)
    return parsed


def _parse_date_uniques(uniques: np.ndarray) -> tuple[pd.DatetimeIndex, str | None]:
    texts = [u if isinstance(u, str) else "" for u in uniques]
    dayfirst, doubt = _infer_dayfirst(texts)
    parsed = parse_datetimes(pd.Series(uniques, dtype=object), dayfirst)
    missing = parsed.isna().to_numpy()
    if missing.any():
        rest = pd.Series([t.strip() for t in np.asarray(texts, dtype=object)[missing]], dtype=object)
        for fmt in _EXTRA_DATE_FORMATS:
            attempt = pd.to_datetime(rest, errors="coerce", format=fmt)
            if attempt.notna().mean() > 0.5:
                parsed.loc[missing] = attempt.to_numpy()
                break
    try:
        parsed = parsed.dt.tz_localize(None)
    except (AttributeError, TypeError):
        pass
    return pd.DatetimeIndex(parsed), doubt


def _parse_dates(df: pd.DataFrame, apply: bool, ctx: dict) -> tuple[pd.DataFrame, list[dict]]:
    findings = []
    for col in list(df.columns):
        series = df[col]
        hinted = bool(_DATE_NAME.search(col))

        if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
            if not _STRICT_DATE_NAME.search(col):
                continue
            valid = series.dropna()
            if valid.empty:
                continue
            converted, kind = None, None
            if valid.between(20_000, 80_000).all():  # spreadsheet serial day numbers (1954-2119)
                converted, kind = pd.to_datetime(series, unit="D", origin="1899-12-30", errors="coerce"), "spreadsheet serial numbers"
            elif valid.between(19_000_101, 21_001_231).all() and (valid % 1 == 0).all():
                attempt = pd.to_datetime(series.astype("Int64").astype("string"), format="%Y%m%d", errors="coerce")
                if attempt.notna().sum() >= len(valid) * _PARSE_THRESHOLD:
                    converted, kind = attempt, "YYYYMMDD numbers"
            if converted is not None:
                first = valid.iloc[0]
                findings.append(_finding(col, len(valid), [f"{first:g} → {converted[valid.index[0]]:%Y-%m-%d}"], f"Stored as {kind}."))
                if apply:
                    df[col] = converted
            continue

        if not _is_text(series):
            continue
        codes, uniques, counts = _uniques(series)
        total = counts.sum()
        texts = [u for u in uniques if isinstance(u, str)]
        if not total or not texts:
            continue
        sample = texts[:200]
        dateish = sum(1 for t in sample if _DATEISH.match(t)) / len(sample)
        if dateish < (0.5 if hinted else 0.8):
            continue
        parsed, doubt = _parse_date_uniques(uniques)
        ok = ~np.isnat(parsed.to_numpy())
        if counts[ok].sum() / total < _PARSE_THRESHOLD:
            continue
        first_ok = int(np.argmax(ok))
        note = None
        if doubt == "ambiguous":
            note = "Day/month order is ambiguous (e.g. 03/04/2024); read as day/month/year."
            ctx["date_doubts"].append(_finding(col, counts[ok].sum(), _examples(uniques[ok]), note, kind="ambiguous"))
        elif doubt == "mixed":
            note = "Both day/month and month/day orders appear in this column; the more common order was used for unclear values."
            ctx["date_doubts"].append(_finding(col, counts[ok].sum(), _examples(uniques[ok]), note, kind="mixed"))
        bad = ~ok
        findings.append(
            _finding(
                col,
                counts[ok].sum(),
                [f"{_show(uniques[first_ok])} → {parsed[first_ok]:%Y-%m-%d}"],
                note,
                invalid=int(counts[bad].sum()),
                invalid_examples=_examples(uniques[bad]),
            )
        )
        if apply:
            values = np.full(len(df), np.datetime64("NaT", "ns"), dtype="datetime64[ns]")
            hit = codes >= 0
            values[hit] = parsed.to_numpy()[codes[hit]]
            df[col] = values
    return df, findings


def _label_key(text: str) -> str:
    return _WS_RUN.sub(" ", text.strip()).casefold()


def _is_identifier_like(counts: np.ndarray, n_rows: int) -> bool:
    return len(counts) > 0.9 * max(n_rows, 1)


def _standardize_categories(df: pd.DataFrame, apply: bool, ctx: dict) -> tuple[pd.DataFrame, list[dict]]:
    findings = []
    for col in _text_columns(df):
        codes, uniques, counts = _uniques(df[col])
        if len(uniques) < 2 or _is_identifier_like(counts, len(df)):
            continue
        groups: dict[str, list[int]] = {}
        for i, u in enumerate(uniques):
            if isinstance(u, str):
                groups.setdefault(_label_key(u), []).append(i)
        new = uniques.copy()
        changed = np.zeros(len(uniques), dtype=bool)
        examples = []
        for members in groups.values():
            if len(members) < 2:
                continue
            # Keep the spelling most rows already use; on a tie prefer the
            # one that isn't all upper or all lower case.
            keep = max(members, key=lambda i: (counts[i], not (uniques[i].isupper() or uniques[i].islower())))
            canonical = _WS_RUN.sub(" ", uniques[keep].strip())
            for i in members:
                if uniques[i] != canonical:
                    new[i], changed[i] = canonical, True
            others = [uniques[i] for i in members if i != keep]
            examples.append(f"{', '.join(_show(o) for o in others[:3])} → {canonical}")
        if changed.any():
            findings.append(_finding(col, counts[changed].sum(), examples[:_MAX_EXAMPLES], variants=int(changed.sum())))
            if apply:
                df[col] = _remap(df[col], codes, new)
    return df, findings


def _digits(text: str) -> str:
    return re.sub(r"\D", "", text)


def _typo_ratio(a: str, b: str) -> float:
    """How strongly `a` looks like a misspelling of `b` (0 = it doesn't)."""
    # "Line 11" and "Line 12" differ by design, not by typo.
    if _digits(a) != _digits(b) or abs(len(a) - len(b)) > 2:
        return 0.0
    wa, wb = a.split(), b.split()
    if len(wa) != len(wb):
        ratio = difflib.SequenceMatcher(None, "".join(wa), "".join(wb), autojunk=False).ratio()
        return ratio if ratio >= 0.9 else 0.0
    worst = 1.0
    for x, y in zip(wa, wb):
        if x == y:
            continue
        # "Plan A" / "Plan B": a short word that differs is a different thing.
        if min(len(x), len(y)) < 4:
            return 0.0
        worst = min(worst, difflib.SequenceMatcher(None, x, y, autojunk=False).ratio())
    return worst if 0.8 <= worst < 1.0 else 0.0


def _merge_similar_labels(df: pd.DataFrame, apply: bool, ctx: dict) -> tuple[pd.DataFrame, list[dict]]:
    """A label used a handful of times that is one or two keystrokes from a
    label used far more often is very likely a typo ("Mumbay" vs "Mumbai")."""
    findings = []
    for col in _text_columns(df):
        codes, uniques, counts = _uniques(df[col])
        if not 3 <= len(uniques) <= 300 or _is_identifier_like(counts, len(df)):
            continue
        idx = [i for i, u in enumerate(uniques) if isinstance(u, str) and len(u) >= 5]
        common = [i for i in idx if counts[i] >= 10]
        if not common:
            continue
        new = uniques.copy()
        changed = np.zeros(len(uniques), dtype=bool)
        examples = []
        for i in idx:
            best, best_ratio = None, 0.0
            for j in common:
                if i == j or counts[j] < counts[i] * 10:
                    continue
                ratio = _typo_ratio(uniques[i].casefold(), uniques[j].casefold())
                if ratio > best_ratio:
                    best, best_ratio = j, ratio
            if best is not None:
                new[i], changed[i] = uniques[best], True
                examples.append(f"{_show(uniques[i])} ({int(counts[i]):,}) → {_show(uniques[best])} ({int(counts[best]):,})")
        if changed.any():
            findings.append(_finding(col, counts[changed].sum(), examples[:_MAX_EXAMPLES], variants=int(changed.sum())))
            if apply:
                df[col] = _remap(df[col], codes, new)
    return df, findings


def has_row_identifier(df: pd.DataFrame) -> bool:
    """True when some column (nearly) uniquely identifies each row - then an
    exact duplicate row can only be an accidental copy."""
    n = len(df)
    if n < 2:
        return False
    for col in df.columns:
        series = df[col]
        if pd.api.types.is_float_dtype(series) or pd.api.types.is_datetime64_any_dtype(series):
            continue
        if series.nunique(dropna=True) >= 0.9 * n:
            return True
    return False


def _drop_duplicates(df: pd.DataFrame, apply: bool, ctx: dict) -> tuple[pd.DataFrame, list[dict]]:
    dup = df.duplicated()
    n = int(dup.sum())
    if not n:
        return df, []
    if apply:
        df = df.loc[~dup]
    return df, [_finding(None, n)]


_STEP_FNS: dict[str, Callable[[pd.DataFrame, bool, dict], tuple[pd.DataFrame, list[dict]]]] = {
    "trim_text": _trim_text,
    "null_placeholders": _null_placeholders,
    "drop_empty_rows": _drop_empty_rows,
    "remove_total_rows": _remove_total_rows,
    "parse_numbers": _parse_numbers,
    "parse_dates": _parse_dates,
    "standardize_categories": _standardize_categories,
    "merge_similar_labels": _merge_similar_labels,
    "drop_duplicates": _drop_duplicates,
}
_ROW_STEPS = {"drop_empty_rows", "remove_total_rows", "drop_duplicates"}


def run(df: pd.DataFrame, options: dict[str, bool] | None = None) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Clean `df` (the caller's frame is left untouched) and describe what
    was done."""
    options = normalize_options(options)
    rows_before = len(df)
    work = df.copy(deep=False)  # copy-on-write: only columns we rewrite are duplicated
    ctx: dict[str, Any] = {"unit_hints": {}, "mixed": [], "date_doubts": []}
    steps = []

    for step_id, label, description, default in STEPS:
        note = None
        if step_id == "drop_duplicates":
            default = has_row_identifier(work)
            note = (
                "On by default: rows carry a unique identifier, so an exact copy is an accidental duplicate."
                if default
                else "Off by default: without a row identifier, two identical rows can be two real transactions."
            )
        enabled = options.get(step_id, bool(default))
        work, findings = _STEP_FNS[step_id](work, enabled, ctx)
        steps.append(
            {
                "id": step_id,
                "label": label,
                "description": description,
                "enabled": enabled,
                "default": bool(default),
                "unit": "rows" if step_id in _ROW_STEPS else "values",
                "found": int(sum(f["count"] for f in findings)),
                "note": note,
                "details": findings,
            }
        )

    work = work.reset_index(drop=True)
    return work, {
        "steps": steps,
        "rows_before": rows_before,
        "rows_after": len(work),
        "rows_removed": rows_before - len(work),
        "values_changed": int(sum(s["found"] for s in steps if s["enabled"] and s["unit"] == "values")),
        "customised": bool(options),
        # Not part of the API response - used by the analysis itself.
        "_unit_hints": ctx["unit_hints"],
        "_mixed": ctx["mixed"],
        "_date_doubts": ctx["date_doubts"],
    }
