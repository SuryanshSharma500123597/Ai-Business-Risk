"""Manual financial-period rules: invalid, suspicious and valid input."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from backend.data_engine.contracts import PeriodFinancials
from backend.data_engine.validate.manual_input import (
    NON_NEGATIVE_FIELDS,
    check_manual_periods,
)

TODAY = date(2026, 6, 30)


def period(start: str = "2026-01-01", end: str = "2026-01-31", **values: Any) -> PeriodFinancials:
    base: dict[str, Any] = {
        "period_start": start,
        "period_end": end,
        "frequency": "monthly",
        "source": "manual",
        "revenue": 1000.0,
        "cogs": 600.0,
        "cash": 100.0,
        "current_assets": 300.0,
        "current_liabilities": 150.0,
        "total_assets": 900.0,
        "total_liabilities": 400.0,
        "equity": 500.0,
        "interest_expense": 5.0,
    }
    return PeriodFinancials.model_validate({**base, **values})


def feb(**values: Any) -> PeriodFinancials:
    return period("2026-02-01", "2026-02-28", **values)


def codes(
    new: list[PeriodFinancials], existing: list[PeriodFinancials] | None = None
) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {"error": set(), "warning": set()}
    for issue in check_manual_periods(new, existing or [], today=TODAY):
        found[issue.severity].add(issue.code)
    return found


def test_clean_consecutive_periods_have_no_findings() -> None:
    assert codes([period(), feb()]) == {"error": set(), "warning": set()}


@pytest.mark.parametrize("field", NON_NEGATIVE_FIELDS)
def test_negative_revenue_and_balance_amounts_are_invalid(field: str) -> None:
    negative: dict[str, Any] = {field: -1.0}
    assert "NEGATIVE_VALUE" in codes([period(**negative)])["error"]


@pytest.mark.parametrize(
    "field", ["net_income", "equity", "ebitda", "ebit", "gross_profit", "tax", "ocf", "fcf"]
)
def test_legitimately_negative_values_are_accepted(field: str) -> None:
    negative: dict[str, Any] = {field: -50.0}
    assert codes([period(**negative)]) == {"error": set(), "warning": set()}


@pytest.mark.parametrize("field", ["cogs", "opex", "interest_expense", "da"])
def test_unusual_negative_values_are_flagged_not_rejected(field: str) -> None:
    negative: dict[str, Any] = {field: -1.0}
    found = codes([period(**negative)])
    assert found == {"error": set(), "warning": {"NEGATIVE_VALUE_REVIEW"}}


def test_future_period_is_invalid_and_ending_today_is_not() -> None:
    assert "PERIOD_IN_FUTURE" in codes([period("2026-07-01", "2026-07-31")])["error"]
    assert not codes([period("2026-06-01", "2026-06-30")])["error"]


@pytest.mark.parametrize(
    ("frequency", "start", "end", "severity", "code"),
    [
        ("monthly", "2026-01-01", "2026-01-24", "warning", "PERIOD_DURATION_UNUSUAL"),
        ("monthly", "2026-01-01", "2026-01-10", "error", "PERIOD_DURATION"),
        ("monthly", "2026-01-01", "2026-03-31", "error", "PERIOD_DURATION"),
        ("quarterly", "2026-01-01", "2026-04-08", "warning", "PERIOD_DURATION_UNUSUAL"),
        ("annual", "2025-01-01", "2025-06-30", "error", "PERIOD_DURATION"),
        ("annual", "2024-07-01", "2025-05-31", "warning", "PERIOD_DURATION_UNUSUAL"),
    ],
)
def test_period_duration(
    frequency: str, start: str, end: str, severity: str, code: str
) -> None:
    assert code in codes([period(start, end, frequency=frequency)])[severity]


@pytest.mark.parametrize(
    ("frequency", "start", "end"),
    [
        ("monthly", "2026-02-01", "2026-02-28"),
        ("quarterly", "2026-01-01", "2026-03-31"),
        ("annual", "2025-01-01", "2025-12-31"),
        ("annual", "2024-01-01", "2024-12-31"),
    ],
)
def test_calendar_periods_are_valid(frequency: str, start: str, end: str) -> None:
    assert codes([period(start, end, frequency=frequency)]) == {"error": set(), "warning": set()}


def test_overlap_with_supplied_or_existing_period_is_invalid() -> None:
    shifted = period("2026-01-15", "2026-02-14")
    assert "PERIOD_OVERLAP" in codes([period(), shifted])["error"]
    assert "PERIOD_OVERLAP" in codes([shifted], [period()])["error"]


def test_exact_repeat_is_left_to_the_duplicate_check() -> None:
    assert "PERIOD_OVERLAP" not in codes([period()], [period()])["error"]


def test_mixed_frequencies_are_invalid() -> None:
    annual = period("2025-01-01", "2025-12-31", frequency="annual")
    assert "MIXED_FREQUENCY" in codes([annual, period()])["error"]
    assert "MIXED_FREQUENCY" in codes([period()], [annual])["error"]
    assert "MIXED_FREQUENCY" not in codes([feb()], [period()])["error"]


def test_period_without_any_values_is_invalid() -> None:
    empty = PeriodFinancials(
        period_start=date(2026, 1, 1),
        period_end=date(2026, 1, 31),
        frequency="monthly",
        source="manual",
    )
    assert codes([empty, feb()])["error"] == {"EMPTY_PERIOD"}


def test_sparse_historical_period_is_flagged() -> None:
    sparse = period(
        cogs=None,
        cash=None,
        current_assets=None,
        current_liabilities=None,
        interest_expense=None,
    )
    assert "PERIOD_COVERAGE_LOW" in codes([sparse, feb()])["warning"]


@pytest.mark.parametrize("source", ["synthetic", "EDGAR", " Synthetic "])
def test_system_source_names_are_reserved(source: str) -> None:
    assert "SOURCE_RESERVED" in codes([period(source=source)])["error"]


@pytest.mark.parametrize(
    ("values", "code"),
    [
        ({"revenue": 0.0}, "ZERO_VALUE"),
        ({"current_assets": 1000.0}, "PART_EXCEEDS_TOTAL"),
        ({"total_debt": 401.0}, "PART_EXCEEDS_TOTAL"),
        ({"fiscal_year": 2019}, "FISCAL_YEAR_MISMATCH"),
    ],
)
def test_suspicious_values_are_flagged(values: dict[str, Any], code: str) -> None:
    assert code in codes([period(**values)])["warning"]


def test_large_change_and_gap_are_flagged() -> None:
    assert "LARGE_CHANGE" in codes([period(), feb(revenue=1_000_000.0)])["warning"]
    assert "PERIOD_GAP" in codes([period("2026-04-01", "2026-04-30")], [period()])["warning"]


def test_values_are_never_modified() -> None:
    original = period(interest_expense=-5.0, revenue=0.0)
    before = original.model_dump()
    check_manual_periods([original], today=TODAY)
    assert original.model_dump() == before
