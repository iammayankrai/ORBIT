"""Which dates are "the current period" and which are "the previous period".

Every period-over-period number in Orbit - the KPI deltas on the dashboard,
Ask AI's "compared with the prior period" - must use the same windows, or
two parts of the product quote different changes for the same thing. These
rules are mirrored line for line in `frontend/src/lib/cube.js` (see
`defaultRange` and `priorWindow`); change both together.

The rules:

* **Default window** - the latest 12 calendar months when the data covers
  at least two years (so a full year can be compared with the year before);
  otherwise the latest half of the data, in whole months; with under ~4
  months of data, the two halves of the date range.
* **Previous period** - the same span immediately before:
  * data with one date per month/quarter/year (a "period" file): the same
    *number of periods*, so 6 monthly snapshots are compared with 6, never 7;
  * daily data in whole calendar months: the same calendar months shifted
    back (Oct-Dec vs Jul-Sep), keeping month ends on month ends;
  * any other range: the same number of days immediately before.
* A comparison is only made when the data covers at least 90% of the
  previous period. With too little history there is none - on the
  dashboard or anywhere else.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

_DAY = pd.Timedelta(days=1)
MIN_COVERAGE = 0.9


@dataclass(frozen=True)
class Grid:
    """The dates a dataset actually has."""

    stamps: pd.DatetimeIndex  # distinct dates, sorted
    granularity: int  # smallest gap between two dates, in days

    @property
    def is_periodic(self) -> bool:
        """One date per month (or coarser): each date stands for a period."""
        return self.granularity >= 28

    @property
    def period_months(self) -> int:
        return 12 if self.granularity >= 360 else 3 if self.granularity >= 85 else 1

    @property
    def first(self) -> pd.Timestamp:
        return self.stamps[0]

    @property
    def last(self) -> pd.Timestamp:
        return self.stamps[-1]


def grid(dates: pd.Series) -> Grid | None:
    days = pd.DatetimeIndex(dates.dropna().dt.normalize().unique()).sort_values()
    if len(days) == 0:
        return None
    gaps = np.diff(days.asi8) // (86_400 * 10**9) if len(days) > 1 else np.array([1])
    return Grid(stamps=days, granularity=int(max(gaps.min(), 1)))


def month_index(ts: pd.Timestamp) -> int:
    return ts.year * 12 + ts.month - 1


def shift_months(ts: pd.Timestamp, n: int) -> pd.Timestamp:
    """`ts` moved by `n` calendar months. A month end stays a month end
    (31 Mar -> 28/29 Feb); other days are clamped to the target month."""
    total = month_index(ts) + n
    year, month = divmod(total, 12)
    target = pd.Timestamp(year=year, month=month + 1, day=1)
    last = target.days_in_month
    return target.replace(day=last if ts.is_month_end else min(ts.day, last))


def _months_spanned(g: Grid) -> int:
    return month_index(g.last) - month_index(g.first) + (g.period_months if g.is_periodic else 1)


def default_window(g: Grid) -> tuple[pd.Timestamp, pd.Timestamp] | None:
    """The window the dashboard opens on, or None for "all dates"."""
    span_days = (g.last - g.first).days + 1
    if span_days < 120:
        return None
    total = _months_spanned(g)
    months = 12 if total >= 24 else total // 2
    if months < 1:
        return None
    return shift_months(g.last, -months) + _DAY, g.last


def _stamps_in(g: Grid, lo: pd.Timestamp, hi: pd.Timestamp) -> pd.DatetimeIndex:
    return g.stamps[(g.stamps >= lo) & (g.stamps <= hi)]


def prior_window(g: Grid, lo: pd.Timestamp, hi: pd.Timestamp) -> tuple[pd.Timestamp, pd.Timestamp, float] | None:
    """(start, end, coverage) of the period to compare [lo, hi] against."""
    if g.is_periodic:
        inside = _stamps_in(g, lo, hi)
        if len(inside) == 0:
            return None
        months = month_index(inside[-1]) - month_index(inside[0]) + g.period_months
        plo, phi = shift_months(lo, -months), shift_months(hi, -months)
        coverage = len(_stamps_in(g, plo, phi)) / len(inside)
        return plo, phi, coverage

    if lo.day == 1 and (hi.is_month_end or hi == g.last) and (hi - lo).days >= 27:
        months = month_index(hi) - month_index(lo) + 1
        plo, phi = shift_months(lo, -months), shift_months(hi, -months)
    else:
        length = (hi - lo).days + 1
        plo, phi = lo - length * _DAY, lo - _DAY
    overlap = (min(phi, g.last) - max(plo, g.first)).days + 1
    return plo, phi, max(0, overlap) / ((phi - plo).days + 1)


def label(lo: pd.Timestamp, hi: pd.Timestamp) -> str:
    """'Jan 2025 – Dec 2025' for whole months, else '3 Mar 2025 – 31 Jul 2025'."""
    if lo.day == 1 and hi.is_month_end:
        return f"{lo:%b %Y}" if (lo.year, lo.month) == (hi.year, hi.month) else f"{lo:%b %Y} – {hi:%b %Y}"
    return f"{lo.day} {lo:%b %Y} – {hi.day} {hi:%b %Y}"


def current_and_prior(dates: pd.Series) -> dict | None:
    """Masks for the dashboard's default current period and the period it is
    compared with, plus human-readable labels for both - or None when the
    dashboard makes no comparison (too little history), so nothing else
    quotes one either."""
    g = grid(dates)
    if g is None or len(g.stamps) < 2:
        return None
    window = default_window(g)
    if window is None:
        return None
    lo, hi = window
    prior = prior_window(g, lo, hi)
    if prior is None or prior[2] < MIN_COVERAGE:
        return None
    plo, phi, _ = prior
    days = dates.dt.normalize()
    return {
        "current_mask": days.between(lo, hi).fillna(False),
        "prior_mask": days.between(plo, phi).fillna(False),
        "current_label": label(lo, hi),
        "prior_label": label(plo, phi),
    }
