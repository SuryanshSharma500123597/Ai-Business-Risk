"""Period basis of the period-sensitive indicators (risk-engine.md §1a, registry 2.0.0).

Expected values are worked by hand from small made-up statements.
"""

from __future__ import annotations

import math
from calendar import monthrange
from datetime import date
from typing import Any

import pytest

from backend.risk_engine import period_basis as basis
from backend.risk_engine.contracts import REGISTRY_VERSION, MetricStatus
from backend.risk_engine.engine import QuantitativeRiskEngine

MONTHS_PER = {"monthly": 1, "quarterly": 3, "annual": 12}
#: One year of activity; each period carries its share of it.
YEAR = {
    "revenue": 1200.0,
    "cogs": 600.0,
    "ebitda": 240.0,
    "ebit": 180.0,
    "net_income": 120.0,
    "interest_expense": 24.0,
    "ocf": -120.0,
}
BALANCES = {
    "receivables": 200.0,
    "inventory": 150.0,
    "payables": 100.0,
    "total_assets": 1000.0,
    "total_liabilities": 600.0,
    "current_assets": 500.0,
    "current_liabilities": 250.0,
    "equity": 400.0,
    "total_debt": 480.0,
    "st_debt": 96.0,
    "cash": 60.0,
}


def _end(year: int, month: int) -> date:
    return date(year, month, monthrange(year, month)[1])


def series(frequency: str, count: int, **overrides: Any) -> list[dict[str, Any]]:
    """``count`` consecutive periods ending December 2025, oldest first."""
    step = MONTHS_PER[frequency]
    share = step / 12.0
    periods = []
    for back in range(count - 1, -1, -1):
        months = 2025 * 12 + 11 - back * step  # zero-based month of the period's end
        end = _end(months // 12, months % 12 + 1)
        first = months - step + 1
        periods.append(
            {
                "frequency": frequency,
                "period_start": date(first // 12, first % 12 + 1, 1),
                "period_end": end,
                **{k: v * share for k, v in YEAR.items()},
                **BALANCES,
                **overrides,
            }
        )
    return periods


def value(metric_id: str, periods: list[dict[str, Any]]) -> float:
    result = basis.calculate(metric_id, periods, {"sector": "manufacturing"})
    assert result.value is not None, result.message
    return result.value


EXPECTED = {
    "dso": 200 / 1200 * 365,
    "dio": 150 / 600 * 365,
    "dpo": 100 / 600 * 365,
    "ccc": 200 / 1200 * 365 + 150 / 600 * 365 - 100 / 600 * 365,
    "debt_to_ebitda": 480 / 240,
    "roa": 12.0,
    "roe": 30.0,
    "rate_sensitivity": 480 * 0.5 * 0.01 / 240 * 100,
    "dscr": 240 / (24 + 96),
    "altman_z_distance": (
        0.717 * 0.25 + 0.847 * 0.12 + 3.107 * 0.18 + 0.420 * (400 / 600) + 0.998 * 1.2
    ),
    "cash_runway_months": 6.0,
}


@pytest.mark.parametrize("frequency", ["monthly", "quarterly", "annual"])
@pytest.mark.parametrize("metric_id", sorted(EXPECTED))
def test_one_year_gives_the_same_value_at_every_frequency(metric_id: str, frequency: str) -> None:
    periods = series(frequency, {"monthly": 12, "quarterly": 4, "annual": 1}[frequency])
    assert value(metric_id, periods) == pytest.approx(EXPECTED[metric_id])


def test_annual_flows_are_never_multiplied_or_summed() -> None:
    periods = series("annual", 3)
    periods[0]["revenue"] = 999_999.0  # an earlier year takes no part
    assert value("dso", periods) == pytest.approx(200 / 1200 * 365)
    result = basis.calculate("roa", periods, {})
    assert result.inputs_used["period_basis"] == "annual"
    assert result.inputs_used["net_income"] == 120.0


def test_only_flows_are_summed_and_balances_are_the_latest_figures() -> None:
    periods = series("monthly", 12)
    for index, period in enumerate(periods[:-1]):
        period["receivables"] = 10_000.0 + index  # earlier balances must not be added or used
    view, reason, _ = basis.annual_view("dso", periods)
    assert reason == "" and view is not None
    assert view["revenue"] == pytest.approx(1200.0)
    for name in BALANCES:
        assert view[name] == periods[-1][name]


def test_only_the_latest_twelve_months_are_summed() -> None:
    periods = series("monthly", 15)
    for period in periods[:3]:
        period["revenue"] = 1_000_000.0
    assert value("dso", periods) == pytest.approx(200 / 1200 * 365)


@pytest.mark.parametrize(("frequency", "count"), [("monthly", 11), ("quarterly", 3)])
@pytest.mark.parametrize("metric_id", sorted(set(basis.FLOWS_USED) | {"ccc"}))
def test_less_than_a_year_is_unavailable_not_scaled(
    metric_id: str, frequency: str, count: int
) -> None:
    result = basis.calculate(metric_id, series(frequency, count), {})
    assert result.status is MetricStatus.INSUFFICIENT_HISTORY
    assert result.value is None and result.score is None
    assert result.message is not None and "twelve months" in result.message


@pytest.mark.parametrize(("frequency", "count"), [("monthly", 14), ("quarterly", 6)])
def test_a_missing_period_inside_the_year_breaks_the_window(frequency: str, count: int) -> None:
    periods = series(frequency, count)
    del periods[-2]
    assert basis.calculate("dso", periods, {}).status is MetricStatus.INSUFFICIENT_HISTORY


def test_a_gap_before_the_latest_year_does_not_matter() -> None:
    periods = series("monthly", 20)
    del periods[2]
    assert value("dso", periods) == pytest.approx(200 / 1200 * 365)


def test_a_part_month_or_a_different_frequency_breaks_the_window() -> None:
    part = series("monthly", 12)
    part[-1]["period_end"] = date(2025, 12, 10)
    assert basis.calculate("roa", part, {}).status is MetricStatus.INSUFFICIENT_HISTORY
    mixed = series("monthly", 12)
    mixed[5]["frequency"] = "quarterly"
    assert basis.calculate("roa", mixed, {}).status is MetricStatus.INSUFFICIENT_HISTORY


def test_a_flow_blank_in_part_of_the_year_is_not_counted_as_zero() -> None:
    periods = series("monthly", 12)
    periods[3]["interest_expense"] = None
    result = basis.calculate("dscr", periods, {})
    assert result.status is MetricStatus.INSUFFICIENT_HISTORY
    assert "interest_expense is blank in 1 of the latest 12" in str(result.message)
    periods[3]["revenue"] = None
    assert basis.calculate("ccc", periods, {}).status is MetricStatus.INSUFFICIENT_HISTORY


def test_a_flow_never_reported_keeps_the_calculators_own_rule() -> None:
    periods = series("monthly", 12, revenue=None)
    assert basis.calculate("dso", periods, {}).status is MetricStatus.MISSING_INPUT


@pytest.mark.parametrize(
    ("metric_id", "flow"), [("debt_to_ebitda", "ebitda"), ("rate_sensitivity", "ebitda")]
)
def test_zero_or_negative_yearly_denominators_take_the_edge_score(
    metric_id: str, flow: str
) -> None:
    for monthly in (0.0, -5.0):
        result = basis.calculate(metric_id, series("monthly", 12, **{flow: monthly}), {})
        assert result.status is MetricStatus.FLAGGED and result.forced_score == 100.0


def test_the_sign_follows_the_year_not_the_latest_month() -> None:
    periods = series("monthly", 12)
    periods[-1]["net_income"] = -50.0  # one bad month inside a profitable year
    assert value("roa", periods) == pytest.approx((11 * 10.0 - 50.0) / 1000 * 100)
    losses = series("monthly", 12, net_income=-10.0)
    assert value("roe", losses) == pytest.approx(-30.0)
    assert basis.calculate("dso", series("monthly", 12, revenue=0.0), {}).value == 365.0


def test_non_positive_balances_keep_their_edge_rules() -> None:
    assert basis.calculate("roa", series("monthly", 12, total_assets=0.0), {}).forced_score == 100
    assert basis.calculate("roe", series("monthly", 12, equity=-1.0), {}).forced_score == 100


# ------------------------------------------------------------------------------- cash runway
def test_cash_runway_reads_the_burn_per_month_at_every_frequency() -> None:
    for frequency, count in (("monthly", 6), ("quarterly", 2), ("annual", 3)):
        assert value("cash_runway_months", series(frequency, count)) == pytest.approx(6.0)


def test_cash_runway_with_positive_cash_flow_is_unconstrained_and_missing_is_unknown() -> None:
    positive = basis.calculate("cash_runway_months", series("quarterly", 4, ocf=30.0), {})
    assert positive.forced_score == 5.0
    missing = basis.calculate("cash_runway_months", series("quarterly", 4, ocf=None), {})
    assert missing.status is MetricStatus.MISSING_INPUT and missing.value is None


# ------------------------------------------------------------------- volatility and trend
def _alternating(frequency: str, count: int) -> list[dict[str, Any]]:
    periods = series(frequency, count)
    level = 100.0
    for index, period in enumerate(periods):
        period["revenue"] = level
        level *= 1.02 if index % 2 == 0 else 0.98
    return periods


@pytest.mark.parametrize(
    ("frequency", "per_year"), [("monthly", 12), ("quarterly", 4), ("annual", 1)]
)
def test_revenue_volatility_uses_the_steps_per_year(frequency: str, per_year: int) -> None:
    result = value("revenue_volatility", _alternating(frequency, 25))
    assert result == pytest.approx(0.02 * math.sqrt(per_year) * 100)


@pytest.mark.parametrize("frequency", ["monthly", "quarterly", "annual"])
def test_revenue_volatility_needs_24_consecutive_periods(frequency: str) -> None:
    short = basis.calculate("revenue_volatility", _alternating(frequency, 23), {})
    assert short.status is MetricStatus.INSUFFICIENT_HISTORY
    assert (
        basis.calculate("revenue_volatility", _alternating(frequency, 24), {}).status
        is MetricStatus.VALID
    )
    gapped = _alternating(frequency, 30)
    del gapped[-10]
    assert (
        basis.calculate("revenue_volatility", gapped, {}).status
        is MetricStatus.INSUFFICIENT_HISTORY
    )


def test_receivable_trend_is_the_slope_of_the_latest_twelve_months() -> None:
    periods = series("monthly", 20)
    for index, period in enumerate(periods):
        period["revenue"] = 100.0
        # DSO rises by one day a month over the latest year; earlier months are wild
        period["receivables"] = (30.0 + index) * 100.0 * 12 / 365 if index >= 8 else 9999.0
    assert value("receivable_trend", periods) == pytest.approx(12.0)


def test_receivable_trend_needs_eight_consecutive_months() -> None:
    assert basis.calculate("receivable_trend", series("monthly", 8), {}).status is (
        MetricStatus.VALID
    )
    assert basis.calculate("receivable_trend", series("monthly", 7), {}).status is (
        MetricStatus.INSUFFICIENT_HISTORY
    )
    blank = series("monthly", 12)
    blank[-6]["receivables"] = None
    assert basis.calculate("receivable_trend", blank, {}).status is (
        MetricStatus.INSUFFICIENT_HISTORY
    )


@pytest.mark.parametrize("frequency", ["quarterly", "annual"])
def test_receivable_trend_cannot_be_met_by_longer_periods(frequency: str) -> None:
    result = basis.calculate("receivable_trend", series(frequency, 12), {})
    assert result.status is MetricStatus.INSUFFICIENT_HISTORY
    assert "within 12 months" in str(result.message)


# ----------------------------------------------------------------------------------- engine
def _dataset(periods: list[dict[str, Any]]) -> dict[str, Any]:
    return {"profile": {"name": "Made up", "sector": "manufacturing"}, "periods": periods}


def test_engine_reports_coverage_and_does_not_change_other_metrics() -> None:
    engine = QuantitativeRiskEngine()
    full = engine.evaluate_company(_dataset(series("monthly", 24)))
    short = engine.evaluate_company(_dataset(series("monthly", 6)))
    assert full.registry_version == REGISTRY_VERSION == "3.0.0"
    metrics = {m.metric_id: m for m in short.metrics}
    for metric_id in basis.FLOWS_USED:
        assert metrics[metric_id].status is MetricStatus.INSUFFICIENT_HISTORY
        assert metrics[metric_id].score is None
    for metric_id in ("current_ratio", "gross_margin", "interest_coverage", "debt_to_equity"):
        assert metrics[metric_id].value == next(
            m.value for m in full.metrics if m.metric_id == metric_id
        )
    dimension = short.composite.dimensions["financial_strength"]
    assert dimension.available_count < dimension.total_count
    # no unavailable metric contributes anything
    assert all(m.contribution_to_dimension == 0 for m in short.metrics if m.score is None)


def test_the_calculators_themselves_are_unchanged() -> None:
    """Anomaly features and the digital twin call them on single periods."""
    from backend.risk_engine.metrics import calc_dscr, calc_dso

    month = series("monthly", 1)[0]
    assert calc_dso(month).value == pytest.approx(200 / 100 * 365)
    assert calc_dscr(month).value == pytest.approx(20 / (2 + 96))


def test_periods_without_a_frequency_are_passed_through() -> None:
    period = {k: v for k, v in series("monthly", 1)[0].items() if k != "frequency"}
    assert value("roa", [period]) == pytest.approx(10.0 / 1000 * 100)
