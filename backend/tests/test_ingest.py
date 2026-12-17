import io

import pandas as pd
import pytest

from app.config import settings
from app.services import ingest
from conftest import messy_csv_bytes, messy_frame


def test_csv_with_title_rows_semicolons_and_empty_column():
    raw = ingest.load(io.BytesIO(messy_csv_bytes()), "export.csv")
    assert raw.meta["delimiter"] == "semicolon"
    assert raw.meta["header_row"] == 3
    assert raw.meta["empty_columns_removed"] == 1
    assert list(raw.df.columns)[:3] == ["Order ID", "Order Date", "Region"]
    assert "Notes" not in raw.df.columns
    assert len(raw.df) == 600 + 5 + 1  # data + duplicates + total row
    assert raw.meta["truncated"] is False


def test_windows_encoding_is_detected():
    data = "Name,City,Amount\nJosé,Málaga,10\nZoë,Köln,20\n".encode("cp1252")
    raw = ingest.load(io.BytesIO(data), "names.csv")
    assert raw.meta["encoding"] == "cp1252"
    assert raw.df["Name"].tolist() == ["José", "Zoë"]


def test_utf8_bom_and_tab_delimiter():
    data = "﻿A\tB\n1\t2\n3\t4\n".encode("utf-8")
    raw = ingest.load(io.BytesIO(data), "t.csv")
    assert raw.meta["delimiter"] == "tab"
    assert list(raw.df.columns) == ["A", "B"]


def test_rows_over_the_limit_are_reported_not_hidden(monkeypatch):
    monkeypatch.setattr(settings, "MAX_ROWS", 1_000)
    df = pd.DataFrame({"a": range(2_500), "b": range(2_500)})
    raw = ingest.load(io.BytesIO(df.to_csv(index=False).encode()), "big.csv")
    assert len(raw.df) == 1_000
    assert raw.meta["truncated"] is True
    assert raw.meta["rows_in_file"] == 2_500


def test_ragged_line_does_not_fail_the_file():
    data = b"a,b\n1,2\n3,4,5,6\n7,8\n"
    raw = ingest.load(io.BytesIO(data), "ragged.csv")
    assert len(raw.df) == 2
    assert any("skipped" in n for n in raw.meta["notes"])


def test_unnamed_column_with_data_is_kept():
    raw = ingest.load(io.BytesIO(b"a,,c\n1,x,3\n2,y,4\n"), "u.csv")
    assert list(raw.df.columns) == ["a", "Column 2", "c"]


def test_excel_picks_the_sheet_with_the_table_and_finds_the_header():
    buf = io.BytesIO()
    data = messy_frame(50).drop(columns=["Notes"])
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        pd.DataFrame([["Sales report"], ["Confidential"]]).to_excel(writer, sheet_name="Cover", header=False, index=False)
        data.to_excel(writer, sheet_name="Data", index=False, startrow=2)
        data.head(10).to_excel(writer, sheet_name="Other", index=False)
    raw = ingest.load(buf, "book.xlsx")
    assert raw.meta["sheets"] == ["Cover", "Data", "Other"]
    assert raw.meta["sheet"] == "Data"
    assert raw.meta["header_row"] == 2
    assert list(raw.df.columns) == list(data.columns)
    assert len(raw.df) == 50
    assert pd.api.types.is_numeric_dtype(raw.df["Quantity"])

    buf.seek(0)
    other = ingest.load(buf, "book.xlsx", sheet="Other")
    assert other.meta["sheet"] == "Other" and len(other.df) == 10

    buf.seek(0)
    with pytest.raises(ingest.DatasetError):
        ingest.load(buf, "book.xlsx", sheet="Nope")


@pytest.mark.parametrize("name,data", [("x.pdf", b"%PDF"), ("x.csv", b""), ("x.xlsx", b"not a workbook"), ("x.csv", b"a,b\n")])
def test_unreadable_files_raise_a_friendly_error(name, data):
    with pytest.raises(ingest.DatasetError):
        ingest.load(io.BytesIO(data), name)
