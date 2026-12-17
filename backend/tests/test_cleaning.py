import io

import numpy as np
import pandas as pd

from app.services import cleaning, ingest
from conftest import messy_csv_bytes


def _step(report, step_id):
    return next(s for s in report["steps"] if s["id"] == step_id)


def _load():
    return ingest.load(io.BytesIO(messy_csv_bytes()), "export.csv").df


def test_default_cleaning_repairs_the_messy_export():
    raw = _load()
    before = raw.copy()
    df, report = cleaning.run(raw)

    pd.testing.assert_frame_equal(raw, before)  # the upload itself is never modified

    assert len(df) == 600  # total row and 5 duplicates gone
    assert report["rows_removed"] == 6
    assert pd.api.types.is_float_dtype(df["Revenue"])
    assert df["Revenue"].isna().sum() == 1  # "TBD"
    assert pd.api.types.is_datetime64_any_dtype(df["Order Date"])
    assert df["Order Date"].isna().sum() == 1  # "not a date"
    assert set(df["Region"].dropna().unique()) == {"North", "South", "East", "West"}
    assert df["Region"].isna().sum() == 1  # "N/A"

    assert _step(report, "remove_total_rows")["found"] == 1
    assert _step(report, "drop_duplicates")["enabled"] is True  # Order ID identifies rows
    numbers = _step(report, "parse_numbers")["details"][0]
    assert numbers["column"] == "Revenue" and numbers["invalid"] == 1 and "TBD" in numbers["invalid_examples"]
    # The typo is detected but not merged unless asked for.
    typos = _step(report, "merge_similar_labels")
    assert typos["enabled"] is False and typos["found"] == 1
    assert "Laptpo" in set(df["Product"])


def test_steps_can_be_switched_off_and_on():
    raw = _load()
    df, report = cleaning.run(raw, {"parse_numbers": False, "drop_duplicates": False, "merge_similar_labels": True, "bogus": True, "trim_text": "yes"})
    assert not pd.api.types.is_numeric_dtype(df["Revenue"])
    assert _step(report, "parse_numbers")["found"] > 0  # still detected
    assert len(df) == 605  # only the total row was removed
    assert "Laptpo" not in set(df["Product"])
    assert _step(report, "trim_text")["enabled"] is True  # non-boolean override ignored
    assert report["customised"] is True


def test_number_formats():
    df = pd.DataFrame(
        {
            "Amount": ["₹1,23,456.50", "$2,000", "(300)", "45-", " 12 ", "Rs. 99"] * 5,
            "Growth": ["12%", "-3.5%", "0%", "7%", "8%", "9%"] * 5,
            "Pin Code": ["00123", "04567", "11001", "00001", "56001", "02134"] * 5,
            "Part": ["0012", "0345", "1200", "0007", "0800", "0101"] * 5,
            "Mixed": ["10", "20", "abc", "def", "30", "ghi"] * 5,
        }
    )
    out, report = cleaning.run(df)
    assert out["Amount"].tolist()[:6] == [123456.5, 2000.0, -300.0, -45.0, 12.0, 99.0]
    assert out["Growth"].tolist()[:3] == [12.0, -3.5, 0.0]
    assert report["_unit_hints"] == {"Growth": "pct"}
    assert out["Pin Code"].tolist()[0] == "00123"  # identifier by name
    assert out["Part"].tolist()[0] == "0012"  # leading zeros mean it's a code
    assert out["Mixed"].tolist()[2] == "abc"  # half text: left alone, reported
    assert [m["column"] for m in report["_mixed"]] == ["Mixed"]


def test_date_formats_and_day_month_order():
    df = pd.DataFrame(
        {
            "Clear": ["25/01/2024", "03/02/2024", "14/03/2024"] * 4,  # 25 can only be a day
            "US": ["01/25/2024", "02/03/2024", "03/14/2024"] * 4,
            "Ambiguous": ["01/02/2024", "03/04/2024", "05/06/2024"] * 4,
            "Iso": ["2024-01-25", "2024-02-03", "2024-03-14"] * 4,
            "Month": ["Jan-24", "Feb-24", "Mar-24"] * 4,
            "Invoice Date": [45316, 45325, 45365] * 4,  # spreadsheet serials
            "Posting Date": [20240125, 20240203, 20240314] * 4,
            "Label": ["Q1 2024", "Q2 2024", "Q3 2024"] * 4,
            "Year": ["2022", "2023", "2024"] * 4,
        }
    )
    out, report = cleaning.run(df)
    assert out["Clear"].iloc[1] == pd.Timestamp("2024-02-03")
    assert out["US"].iloc[1] == pd.Timestamp("2024-02-03")
    assert out["Ambiguous"].iloc[0] == pd.Timestamp("2024-02-01")  # read day-first, and flagged
    assert out["Iso"].iloc[0] == pd.Timestamp("2024-01-25")
    assert out["Month"].iloc[2] == pd.Timestamp("2024-03-01")
    assert out["Invoice Date"].iloc[0] == pd.Timestamp("2024-01-25")
    assert out["Posting Date"].iloc[2] == pd.Timestamp("2024-03-14")
    assert out["Label"].iloc[0] == "Q1 2024"
    assert not pd.api.types.is_datetime64_any_dtype(out["Year"])
    assert [(d["column"], d["kind"]) for d in report["_date_doubts"]] == [("Ambiguous", "ambiguous")]


def test_blank_markers_and_empty_rows():
    df = pd.DataFrame({"a": ["x", "N/A", "-", None, "y", "#N/A"], "b": [1.0, 2.0, 3.0, np.nan, 5.0, 6.0]})
    out, report = cleaning.run(df)
    assert out["a"].isna().sum() == 3
    assert len(out) == 5
    assert _step(report, "null_placeholders")["found"] == 3
    assert _step(report, "drop_empty_rows")["found"] == 1


def test_total_in_a_fully_described_row_is_a_category_not_a_total_row():
    df = pd.DataFrame({"Metric": ["Total", "Online", "Offline"] * 10, "Region": ["N", "S", "E"] * 10, "Value": range(30)})
    out, report = cleaning.run(df)
    assert len(out) == 30
    assert _step(report, "remove_total_rows")["found"] == 0


def test_duplicates_are_kept_when_nothing_identifies_a_row():
    df = pd.DataFrame({"Region": ["N", "S"] * 20, "Qty": [1, 2] * 20})
    out, report = cleaning.run(df)
    step = _step(report, "drop_duplicates")
    assert step["default"] is False and step["enabled"] is False and step["found"] == 38
    assert len(out) == 40
    out2, _ = cleaning.run(df, {"drop_duplicates": True})
    assert len(out2) == 2


def test_typo_matching_is_conservative():
    assert cleaning._typo_ratio("laptpo", "laptop") >= 0.8
    assert cleaning._typo_ratio("mumbay", "mumbai") >= 0.8
    assert cleaning._typo_ratio("plan a", "plan b") == 0
    assert cleaning._typo_ratio("line 11", "line 12") == 0
    assert cleaning._typo_ratio("north", "south") == 0
