import io
import os
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Uploads are persisted to disk; tests get a throwaway directory. Set before
# anything imports app.config, which reads the environment once.
_DATA_DIR = tempfile.TemporaryDirectory(prefix="orbit-test-data-")
os.environ["DATASET_DIR"] = _DATA_DIR.name


def messy_frame(n: int = 600, seed: int = 7) -> pd.DataFrame:
    """A sales export with the usual real-world problems baked in."""
    rng = np.random.default_rng(seed)
    regions = ["North", "South", "East", "West"]
    products = ["Laptop", "Phone", "Tablet", "Monitor"]
    qty = rng.integers(1, 9, n)
    price = rng.choice([450.0, 1200.0, 300.0, 800.0], n)
    revenue = qty * price
    cost = (revenue * 0.7).round(2)
    dates = pd.Timestamp("2024-01-01") + pd.to_timedelta(rng.integers(0, 365, n), unit="D")
    df = pd.DataFrame(
        {
            "Order ID": [f"ORD-{i:05d}" for i in range(n)],
            "Order Date": dates.strftime("%d/%m/%Y"),
            "Region": rng.choice(regions, n),
            "Product": rng.choice(products, n),
            "Quantity": qty,
            "Unit Price": price,
            "Revenue": [f"₹{v:,.2f}" for v in revenue],  # numbers stored as text
            "Cost": cost,
            "Profit": (revenue - cost).round(2),
            "Notes": None,  # an empty column
        }
    )
    df.loc[3, "Region"] = " north "  # whitespace + case
    df.loc[4, "Region"] = "NORTH"
    df.loc[5, "Region"] = "N/A"  # blank marker
    df.loc[6, "Product"] = "Laptpo"  # typo
    df.loc[7, "Revenue"] = "TBD"  # not a number
    df.loc[8, "Profit"] = 999_999.0  # breaks profit = revenue - cost
    df.loc[9, "Order Date"] = "not a date"
    return df


def messy_csv_bytes(n: int = 600, title_rows: bool = True, total_row: bool = True, duplicates: int = 5, encoding: str = "utf-8") -> bytes:
    """Semicolon-delimited, with a title block above the header, duplicated
    rows and a Total row at the bottom."""
    lines = messy_frame(n).to_csv(index=False, sep=";").splitlines()
    out = (["Quarterly sales export;;;", "Generated 2025-01-05", ""] if title_rows else []) + lines
    out += lines[20 : 20 + duplicates]
    if total_row:
        out.append("Total;;;;4000;;;;;")
    return ("\n".join(out) + "\n").encode(encoding)


@pytest.fixture
def messy_csv() -> bytes:
    return messy_csv_bytes()


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.main import app
    from app.services.dataset_store import store
    from app.utils.security import general_limiter

    store.clear()
    general_limiter._hits.clear()
    with TestClient(app) as c:
        yield c
