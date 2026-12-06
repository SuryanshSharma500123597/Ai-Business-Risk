"""Research-only helpers: currency restatement and 12-month aggregation of monthly periods.

Neither is used by the application.
"""

from __future__ import annotations

from datetime import date
from functools import lru_cache
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
FLOWS = ("revenue", "interest_expense", "ocf", "capex")
STOCKS = ("total_assets", "current_assets", "cash", "receivables", "inventory",
          "total_liabilities", "current_liabilities", "payables", "lt_debt", "equity")


@lru_cache
def _rates() -> pd.DataFrame:
    return pd.read_csv(HERE / "fx-month-end.csv", dtype={"month": str}).set_index("month")


def per_usd(currency: str, on: date) -> float:
    """Units of ``currency`` per US dollar at the end of the month of ``on``.

    No fallback: a month outside the table is an error, never a nearby or current rate.
    """
    if currency == "USD":
        return 1.0
    month = f"{on.year:04d}-{on.month:02d}"
    table = _rates()
    if month not in table.index:
        raise ValueError(f"no documented {currency} rate for {month}")
    if currency == "INR":
        return float(table.loc[month, "inr_per_usd"])
    if currency == "EUR":
        return 1.0 / float(table.loc[month, "usd_per_eur"])
    raise ValueError(f"unsupported currency {currency!r}")


def to_usd(amount: float, currency: str, period_end: date) -> float:
    return amount / per_usd(currency, period_end)


def trailing_year(months: pd.DataFrame, as_of: date) -> dict[str, float | None] | None:
    """One annual statement from the latest 12 consecutive months ended by ``as_of``.

    ``months`` has ``period_end`` plus amount columns, one row per month. Flows are summed only if
    all 12 months have a value; balances are the last month's. Returns None unless 12 consecutive
    months exist. Months ending after ``as_of`` are never read.
    """
    known = months[pd.to_datetime(months.period_end) <= pd.Timestamp(as_of)]
    known = known.sort_values("period_end")
    if len(known) < 12:
        return None
    window = known.tail(12)
    index = pd.to_datetime(window.period_end).dt.to_period("M")
    if index.duplicated().any() or (index.iloc[-1] - index.iloc[0]).n != 11:
        return None
    out: dict[str, float | None] = {}
    for field in FLOWS:
        values = window[field] if field in window else pd.Series([None] * 12)
        out[field] = None if values.isna().any() else float(values.sum())
    for field in STOCKS:
        value = window[field].iloc[-1] if field in window else None
        out[field] = None if value is None or pd.isna(value) else float(value)
    out["period_end"] = pd.to_datetime(window.period_end.iloc[-1]).date()
    return out
