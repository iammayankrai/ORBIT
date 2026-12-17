"""Reading an uploaded spreadsheet into a DataFrame.

Real exports are messier than a tidy CSV: a title block above the header, a
semicolon delimiter, a Windows-1252 encoding, the data on the second sheet,
more rows than fit in memory. This module handles those and - importantly -
reports what it did, so nothing is dropped silently:

    load(fileobj, filename) -> LoadResult(df, meta)

`fileobj` is read straight from the (disk-spooled) upload; the file is never
copied into a bytes object.
"""

from __future__ import annotations

import codecs
import csv
import hashlib
import io
import math
import re
from dataclasses import dataclass, field
from typing import Any, BinaryIO

import numpy as np
import pandas as pd

from app.config import settings

_SNIFF_BYTES = 256 * 1024
_PEEK_ROWS = 40
_DELIMITERS = [",", ";", "\t", "|"]
_DELIMITER_NAMES = {",": "comma", ";": "semicolon", "\t": "tab", "|": "pipe"}
_NUMERIC_CELL = re.compile(r"^[\s₹$€£(+-]*\d[\d,.\s]*[%)]?$")


class DatasetError(Exception):
    """A problem with the uploaded file that the user can fix (wrong format,
    empty file, unreadable content). Routes turn this into a 400 with this
    message - never a 500."""


@dataclass
class LoadResult:
    df: pd.DataFrame
    meta: dict[str, Any] = field(default_factory=dict)


def file_digest(fileobj: BinaryIO) -> tuple[str, int]:
    """SHA-256 (truncated) and size of the upload, read in chunks."""
    fileobj.seek(0)
    digest, size = hashlib.sha256(), 0
    while chunk := fileobj.read(1024 * 1024):
        digest.update(chunk)
        size += len(chunk)
    fileobj.seek(0)
    return digest.hexdigest()[:24], size


def row_limit(n_columns: int) -> int:
    return max(1_000, min(settings.MAX_ROWS, settings.MAX_CELLS // max(n_columns, 1)))


# --------------------------------------------------------------------------
# Header detection
# --------------------------------------------------------------------------


def _is_blank(cell: Any) -> bool:
    return cell is None or (isinstance(cell, float) and math.isnan(cell)) or cell is pd.NaT or (isinstance(cell, str) and not cell.strip())


def _is_label(cell: Any) -> bool:
    """A header cell is text that doesn't read as a number or a date."""
    return isinstance(cell, str) and not _NUMERIC_CELL.match(cell)


def find_header_row(rows: list[list[Any]]) -> int:
    """Index of the row that holds the column names.

    Exports often start with a title, a date range or blank lines. The header
    is the first row that is about as wide as the table and made of distinct
    text labels. Falls back to the first row, which is pandas' own default.
    """
    filled = [[c for c in row if not _is_blank(c)] for row in rows]
    width = max((len(r) for r in filled), default=0)
    if width == 0:
        return 0
    need = max(1, math.ceil(width * 0.7))
    for i, cells in enumerate(filled[:25]):
        if len(cells) < need:
            continue
        labels = [c.strip() for c in cells if _is_label(c)]
        if len(labels) >= len(cells) * 0.8 and len(set(labels)) == len(labels):
            return i
    return 0


def _tidy_columns(df: pd.DataFrame, meta: dict[str, Any]) -> pd.DataFrame:
    """Drop empty columns, name unnamed ones that do hold data, and make
    duplicate headers distinct."""
    names: list[str] = []
    seen: dict[str, int] = {}
    keep: list[int] = []
    removed = 0
    for i, col in enumerate(df.columns):
        name = "" if _is_blank(col) else str(col).strip()
        if df.iloc[:, i].isna().all():
            removed += 1
            continue
        if not name or name.startswith("Unnamed:"):
            name = f"Column {i + 1}"
        if name in seen:
            seen[name] += 1
            name = f"{name} ({seen[name]})"
        else:
            seen[name] = 1
        names.append(name)
        keep.append(i)
    out = df.iloc[:, keep]
    out.columns = names
    meta["empty_columns_removed"] = removed
    return out


# --------------------------------------------------------------------------
# CSV
# --------------------------------------------------------------------------


def _detect_encoding(sample: bytes) -> str:
    if sample.startswith(codecs.BOM_UTF8):
        return "utf-8-sig"
    if sample.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return "utf-16"
    try:
        # Incremental, so a multi-byte character cut off at the end of the
        # sample isn't mistaken for a bad encoding.
        codecs.getincrementaldecoder("utf-8")().decode(sample, final=False)
        return "utf-8"
    except UnicodeDecodeError:
        return "cp1252"


def _detect_delimiter(text: str) -> str:
    lines = [ln for ln in text.splitlines()[:60] if ln.strip()]
    if not lines:
        return ","
    try:
        return csv.Sniffer().sniff("\n".join(lines[:30]), delimiters="".join(_DELIMITERS)).delimiter
    except csv.Error:
        pass
    # Fall back to whichever delimiter splits the most lines the same way.
    best, best_score = ",", 0.0
    for d in _DELIMITERS:
        counts = [ln.count(d) for ln in lines]
        top = max(set(counts), key=counts.count)
        score = top * counts.count(top) / len(counts)
        if top > 0 and score > best_score:
            best, best_score = d, score
    return best


def _count_lines(fileobj: BinaryIO) -> int:
    fileobj.seek(0)
    lines = 0
    last = b"\n"
    while chunk := fileobj.read(1024 * 1024):
        lines += chunk.count(b"\n")
        last = chunk[-1:]
    return lines + (0 if last == b"\n" else 1)


def _read_csv(fileobj: BinaryIO, meta: dict[str, Any]) -> pd.DataFrame:
    fileobj.seek(0)
    sample = fileobj.read(_SNIFF_BYTES)
    encoding = _detect_encoding(sample)
    text = sample.decode(encoding, errors="replace")
    delimiter = _detect_delimiter(text)

    peek = []
    try:
        for row in csv.reader(io.StringIO(text), delimiter=delimiter):
            peek.append(row)
            if len(peek) >= _PEEK_ROWS:
                break
    except csv.Error:
        peek = peek or []
    header_row = find_header_row(peek)
    n_columns = max((len(r) for r in peek), default=1)
    limit = row_limit(n_columns)

    kwargs = dict(sep=delimiter, encoding=encoding, encoding_errors="replace", skiprows=header_row, nrows=limit + 1, low_memory=False)
    fileobj.seek(0)
    try:
        df = pd.read_csv(fileobj, **kwargs)
    except pd.errors.ParserError:
        # One ragged line shouldn't sink the whole file.
        fileobj.seek(0)
        df = pd.read_csv(fileobj, on_bad_lines="skip", **kwargs)
        meta["notes"].append("Some rows had the wrong number of columns and were skipped.")

    meta.update(encoding=encoding, delimiter=_DELIMITER_NAMES.get(delimiter, delimiter), header_row=header_row, row_limit=limit)
    if len(df) > limit:
        df = df.iloc[:limit]
        meta["truncated"] = True
        meta["rows_in_file"] = max(_count_lines(fileobj) - header_row - 1, limit + 1)
        meta["rows_in_file_exact"] = False
    return df


# --------------------------------------------------------------------------
# Excel
# --------------------------------------------------------------------------


def _excel_engine(ext: str) -> str:
    try:
        import python_calamine  # noqa: F401 - several times faster than openpyxl on big sheets

        return "calamine"
    except ImportError:
        return "xlrd" if ext == "xls" else "openpyxl"


def _looks_like_table(raw: pd.DataFrame) -> bool:
    body = raw.dropna(how="all")
    return len(body) >= 3 and body.dropna(axis=1, how="all").shape[1] >= 2


def _read_excel(fileobj: BinaryIO, ext: str, sheet: str | None, meta: dict[str, Any]) -> pd.DataFrame:
    fileobj.seek(0)
    xl = pd.ExcelFile(fileobj, engine=_excel_engine(ext))
    try:
        sheets = [str(s) for s in xl.sheet_names]
        if not sheets:
            raise DatasetError("That workbook doesn't have any sheets.")
        if sheet is not None and sheet not in sheets:
            raise DatasetError(f"That workbook has no sheet called '{sheet}'.")

        # Unless told which sheet, take the first one that holds a table - a
        # cover or notes sheet in front of the data is common.
        chosen, raw, hard_cap = None, None, 0
        for name in [sheet] if sheet else sheets:
            # Size the read from the sheet's width first, so a wide sheet is
            # capped by cells (MAX_CELLS) before it is loaded, as CSVs are.
            width = xl.parse(name, header=None, nrows=_PEEK_ROWS).shape[1]
            cap = row_limit(width) + _PEEK_ROWS + 1
            candidate = xl.parse(name, header=None, nrows=cap)
            if raw is None:
                chosen, raw, hard_cap = name, candidate, cap
            if _looks_like_table(candidate):
                chosen, raw, hard_cap = name, candidate, cap
                break
    finally:
        xl.close()

    peek = raw.head(_PEEK_ROWS).astype(object).values.tolist()
    header_row = find_header_row(peek)
    df = raw.iloc[header_row + 1 :].reset_index(drop=True)
    df.columns = raw.iloc[header_row].tolist() if len(raw) else []
    df = df.infer_objects()

    limit = row_limit(df.shape[1])
    meta.update(sheet=chosen, sheets=sheets, header_row=header_row, row_limit=limit)
    if len(df) > limit:
        meta["truncated"] = True
        # Only a lower bound: reading stopped at the cap.
        meta["rows_in_file"] = len(df)
        meta["rows_in_file_exact"] = len(raw) < hard_cap
        df = df.iloc[:limit]
    return df


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------


def _share_repeated_text(df: pd.DataFrame) -> pd.DataFrame:
    """Make every repeat of a text value point at one string object.

    Excel readers build a separate Python string for each cell, so a
    "Region" column with four distinct values still costs one string per
    row. Re-pointing the cells at a single copy per distinct value cuts a
    typical file's memory several times over, with no change to the data.
    """
    for col in df.columns:
        series = df[col]
        if not pd.api.types.is_object_dtype(series):
            continue
        codes, uniques = pd.factorize(series, use_na_sentinel=True)
        if len(uniques) > 0.5 * len(series):
            continue
        values = np.empty(len(series), dtype=object)
        values[:] = np.nan
        hit = codes >= 0
        values[hit] = np.asarray(uniques, dtype=object)[codes[hit]]
        df[col] = values
    return df



def load(fileobj: BinaryIO, filename: str, sheet: str | None = None) -> LoadResult:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    meta: dict[str, Any] = {
        "file_type": ext,
        "encoding": None,
        "delimiter": None,
        "sheet": None,
        "sheets": [],
        "header_row": 0,
        "truncated": False,
        "rows_in_file": None,
        "rows_in_file_exact": True,
        "row_limit": settings.MAX_ROWS,
        "empty_columns_removed": 0,
        "notes": [],
    }
    try:
        if ext in ("csv", "txt", "tsv"):
            df = _read_csv(fileobj, meta)
        elif ext in ("xlsx", "xlsm", "xls"):
            df = _read_excel(fileobj, ext, sheet, meta)
        else:
            raise DatasetError("Please upload a .csv, .xlsx or .xls file.")
    except DatasetError:
        raise
    except MemoryError as exc:
        raise DatasetError("That file is too large to analyse on this server.") from exc
    except Exception as exc:  # noqa: BLE001 - any parse failure becomes a friendly 400
        raise DatasetError("We couldn't read that file. Please check it's a valid Excel or CSV export.") from exc

    df = _tidy_columns(df, meta)
    infinite = 0
    for col in df.columns:
        if pd.api.types.is_float_dtype(df[col]):
            bad = np.isinf(df[col].to_numpy())
            if bad.any():
                infinite += int(bad.sum())
                df[col] = df[col].mask(bad)
    if infinite:
        meta["notes"].append(f"{infinite:,} infinite value(s), typically a spreadsheet division by zero, were treated as blank.")
    if df.shape[1] == 0 or df.dropna(how="all").empty:
        raise DatasetError("That file doesn't have any data we can analyse.")

    if meta["header_row"] > 0:
        meta["notes"].append(f"Skipped {meta['header_row']} line(s) above the header row.")
    if meta["empty_columns_removed"]:
        meta["notes"].append(f"Removed {meta['empty_columns_removed']} empty column(s).")
    meta["rows_read"] = len(df)
    if meta["rows_in_file"] is None:
        meta["rows_in_file"] = len(df)
    return LoadResult(df=_share_repeated_text(df.reset_index(drop=True)), meta=meta)
