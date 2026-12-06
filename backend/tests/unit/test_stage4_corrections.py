"""Registry 3.0.0: recent-window cash runway and absent inputs (risk-engine.md §1b).

Regression tests for the two high-severity defects of the Stage 4 gate audit. Synthetic data only.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pytest

from backend.agents.nodes.deterministic import _coverage
from backend.agents.tools import financial as tools
from backend.data_engine.contracts import CompanyDataset, SyntheticCompanyConfig
from backend.data_engine.ingest.synthetic import generate_company
from backend.data_engine.normalize.periods import to_frequency
from backend.risk_engine import period_basis
from backend.risk_engine.contracts import REGISTRY_VERSION, MetricResult, MetricStatus
from backend.risk_engine.engine import QuantitativeRiskEngine
from backend.simulation.contracts import SimulationOverrides
from backend.simulation.twin import simulate

ENGINE = QuantitativeRiskEngine()


def _company(periods: int = 24) -> dict[str, Any]:
    made = generate_company(SyntheticCompanyConfig(seed=1002, periods=periods))
    return made.model_dump(mode="json")


def _metrics(data: dict[str, Any]) -> dict[str, MetricResult]:
    return {m.metric_id: m for m in ENGINE.evaluate_company(data).metrics}


def _flows(ocf: Sequence[float | None], cash: float | None = 3e6) -> dict[str, Any]:
    data = _company(36)
    data["periods"] = data["periods"][-len(ocf) :]
    for period, value in zip(data["periods"], ocf, strict=True):
        period["ocf"], period["cash"] = value, cash
    return data


def _quarters(ocf: list[float]) -> dict[str, Any]:
    made = generate_company(SyntheticCompanyConfig(seed=1002, periods=36))
    grouped, _ = to_frequency(list(made.periods), "quarterly")
    data = made.model_dump(mode="json")
    data["periods"] = [p.model_dump(mode="json") for p in grouped][-len(ocf) :]
    for period, value in zip(data["periods"], ocf, strict=True):
        period["ocf"], period["cash"] = value, 3e6
    return data


def _runway(data: dict[str, Any]) -> MetricResult:
    return _metrics(data)["cash_runway_months"]


def _blanked(**changes: Any) -> dict[str, Any]:
    data = _company()
    for period in data["periods"]:
        period.update(changes)
    return data


def test_the_version_is_new() -> None:
    assert REGISTRY_VERSION == "3.0.0"


# --- cash runway ------------------------------------------------------------------------------


def test_recent_burn_is_not_hidden_by_older_good_months() -> None:
    found = _runway(_flows([1e6] * 30 + [-2e6] * 6))
    assert found.value == pytest.approx(1.5) and found.score == pytest.approx(95.0)
    assert found.inputs_used["period_basis"] == "latest_6_monthly_periods"


def test_old_burn_does_not_count_once_cash_flow_has_recovered() -> None:
    found = _runway(_flows([-2e6] * 24 + [1e6] * 12))
    assert found.status is MetricStatus.FLAGGED and found.score == 5.0


def test_the_window_averages_good_and_bad_months() -> None:
    found = _runway(_flows([5e6] * 6 + [1e6, -3e6, 1e6, -3e6, 1e6, -3e6]))
    assert found.value == pytest.approx(3.0)  # average of the last six is -1e6


def test_quarterly_data_uses_two_quarters_restated_per_month() -> None:
    found = _runway(_quarters([3e6] * 10 + [-6e6] * 2))
    assert found.value == pytest.approx(1.5)  # 6e6 a quarter is 2e6 a month


def test_annual_data_uses_the_latest_year() -> None:
    periods = [
        {
            "period_start": f"{y}-01-01",
            "period_end": f"{y}-12-31",
            "frequency": "annual",
            "cash": 1200.0,
            "ocf": ocf,
        }
        for y, ocf in ((2023, 5000.0), (2024, 5000.0), (2025, -1200.0))
    ]
    found = period_basis.calculate("cash_runway_months", periods)
    assert found.value == pytest.approx(12.0)


@pytest.mark.parametrize(
    ("ocf", "status"),
    [
        ([None] * 24, MetricStatus.MISSING_INPUT),
        ([1e6] * 23 + [None], MetricStatus.INSUFFICIENT_HISTORY),
        ([-5e5] * 5, MetricStatus.INSUFFICIENT_HISTORY),
    ],
)
def test_absent_or_short_cash_flow_gives_no_runway(
    ocf: list[float | None], status: MetricStatus
) -> None:
    found = _runway(_flows(ocf))
    assert found.status is status and found.value is None and found.score is None


def test_a_gap_inside_the_window_gives_no_runway() -> None:
    data = _flows([-5e5] * 12)
    del data["periods"][-3]
    assert _runway(data).status is MetricStatus.INSUFFICIENT_HISTORY


def test_exactly_six_months_is_enough() -> None:
    assert _runway(_flows([-5e5] * 6)).value == pytest.approx(6.0)


def test_zero_average_and_no_cash_left() -> None:
    assert _runway(_flows([0.0] * 12)).score == 5.0
    assert _runway(_flows([-5e5] * 12, cash=0.0)).score == 100.0
    assert _runway(_flows([-5e5] * 12, cash=None)).status is MetricStatus.MISSING_INPUT


# --- absent inputs ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("changes", "metric_ids"),
    [
        ({"fx_exposure": None}, ["fx_exposure_score"]),
        ({"commodity_exposure": None}, ["commodity_exposure_score"]),
        ({"suppliers": None}, ["single_source_flags"]),
        ({"inventory": None}, ["quick_ratio"]),
        (
            {"total_debt": None, "st_debt": None, "lt_debt": None},
            ["rate_sensitivity", "debt_to_equity", "debt_to_ebitda", "dscr"],
        ),
        (
            {"total_debt": None, "st_debt": None},
            ["rate_sensitivity", "debt_to_equity", "debt_to_ebitda", "dscr"],
        ),
        ({"interest_expense": None}, ["dscr", "interest_coverage"]),
        ({"st_debt": None}, ["dscr"]),
    ],
)
def test_an_absent_input_gives_no_score(changes: dict[str, Any], metric_ids: list[str]) -> None:
    found = _metrics(_blanked(**changes))
    for metric_id in metric_ids:
        metric = found[metric_id]
        assert metric.status is MetricStatus.MISSING_INPUT, metric_id
        assert (metric.value, metric.score, metric.severity) == (None, None, None)
        assert metric.message


@pytest.mark.parametrize(
    ("changes", "metric_id", "value"),
    [
        (
            {"fx_exposure": {"import_cost_share": 0.0, "foreign_revenue_share": 0.0}},
            "fx_exposure_score",
            0.0,
        ),
        ({"inventory": 0.0}, "quick_ratio", None),
        ({"total_debt": 0.0, "st_debt": 0.0, "lt_debt": 0.0}, "rate_sensitivity", 0.0),
        ({"total_debt": 0.0, "st_debt": 0.0, "lt_debt": 0.0}, "debt_to_equity", 0.0),
        ({"st_debt": 0.0}, "dscr", None),
    ],
)
def test_an_entered_zero_is_still_scored(
    changes: dict[str, Any], metric_id: str, value: float | None
) -> None:
    found = _metrics(_blanked(**changes))[metric_id]
    assert found.status is MetricStatus.VALID and found.score is not None
    if value is not None:
        assert found.value == value


def test_both_debt_parts_stand_in_for_the_total() -> None:
    complete = _metrics(_company())
    built = _metrics(_blanked(total_debt=None))
    for metric_id in ("rate_sensitivity", "debt_to_equity", "debt_to_ebitda"):
        assert built[metric_id].value == pytest.approx(complete[metric_id].value, rel=5e-3)


def test_a_bad_result_is_not_removed_by_a_missing_amount() -> None:
    found = _metrics(_blanked(ebitda=-1e6, total_debt=None, st_debt=None, lt_debt=None))
    assert found["rate_sensitivity"].score == 100.0
    assert found["debt_to_ebitda"].status is MetricStatus.MISSING_INPUT
    # interest alone is known and is not covered by negative earnings
    assert found["dscr"].value is not None and found["dscr"].value < 0
    assert found["dscr"].score == pytest.approx(95.0)


def test_removing_an_input_never_leaves_a_favourable_score_behind() -> None:
    bare = _blanked(
        fx_exposure=None,
        commodity_exposure=None,
        suppliers=None,
        inventory=None,
        total_debt=None,
        st_debt=None,
        lt_debt=None,
        interest_expense=None,
        ocf=None,
    )
    report = ENGINE.evaluate_company(bare)
    for metric_id in (
        "fx_exposure_score",
        "commodity_exposure_score",
        "single_source_flags",
        "quick_ratio",
        "rate_sensitivity",
        "dscr",
        "cash_runway_months",
    ):
        assert next(m for m in report.metrics if m.metric_id == metric_id).score is None


def test_coverage_names_what_was_not_entered_but_not_unconnected_series() -> None:
    report = ENGINE.evaluate_company(_blanked(fx_exposure=None))
    market = _coverage(report.composite.dimensions["market"])
    assert [m.formula_id for m in market.missing_input or []] == ["fx_exposure_score"]
    macro = _coverage(report.composite.dimensions["macro"])
    assert macro.missing_input == []


def test_unaffected_indicators_are_unchanged_by_the_new_layer() -> None:
    data = _company()
    found = _metrics(data)
    latest = data["periods"][-1]
    assert found["current_ratio"].value == pytest.approx(
        latest["current_assets"] / latest["current_liabilities"]
    )
    assert found["quick_ratio"].value == pytest.approx(
        (latest["current_assets"] - latest["inventory"]) / latest["current_liabilities"]
    )


def test_the_agent_tool_follows_the_engine() -> None:
    data = _blanked(ocf=None)
    result = tools.compute_ratios(
        tools.ComputeRatiosInput(financials=data, metric_ids=["cash_runway_months"])
    )
    assert [r.status for r in result.results] == [MetricStatus.MISSING_INPUT]


# --- the twin's simulated runway (twin 1.1.0) ---------------------------------------------------


def test_twin_runway_averages_the_latest_six_months_including_its_own() -> None:
    data = CompanyDataset.model_validate(_company())
    run = simulate(
        data,
        horizon_months=24,
        overrides=SimulationOverrides(revenue_change=-0.3, cogs_change=0.3, ramp_months=12),
    )
    assert run.provenance.twin_version == "1.1.0"
    for index, month in enumerate(run.months):
        flows = [m.ocf for m in run.months[max(0, index - 5) : index + 1]]
        mean = sum(flows) / len(flows)
        if mean < 0:
            assert month.cash_runway_months.value == pytest.approx(month.cash / -mean)
        else:
            assert month.cash_runway_months.value is None or month.cash_runway_months.value == 999.0
