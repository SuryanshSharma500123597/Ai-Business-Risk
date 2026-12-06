"""Possible range of scores computed from incomplete data (risk-engine.md §1c). Synthetic only."""

from __future__ import annotations

from typing import Any

import pytest

from backend.agents.nodes.deterministic import _coverage, _map_dimension_result, run_ranges
from backend.agents.state import CompositeResult, DimensionScore
from backend.data_engine.contracts import SyntheticCompanyConfig
from backend.data_engine.ingest.synthetic import generate_company
from backend.risk_engine.contracts import REGISTRY_VERSION, RiskAssessmentReport
from backend.risk_engine.engine import QuantitativeRiskEngine
from backend.risk_engine.score_range import PossibleRange, composite_range, dimension_range

ENGINE = QuantitativeRiskEngine()


def _company(**blank: Any) -> dict[str, Any]:
    made = generate_company(SyntheticCompanyConfig(seed=1002, periods=24)).model_dump(mode="json")
    for period in made["periods"]:
        period.update(blank)
    return made


def _ranges(
    data: dict[str, Any], weights: dict[str, float] | None = None
) -> tuple[RiskAssessmentReport, PossibleRange, dict[str, PossibleRange]]:
    """The report and the ranges derived from it the way a stored run records it."""
    report = ENGINE.evaluate_company(data, custom_weights=weights)
    found = report.composite
    assert found.score is not None
    stored = CompositeResult(
        score=found.score,
        weights={name: d.weight for name, d in found.dimensions.items()},
        coverage={name: _coverage(d) for name, d in found.dimensions.items()},
    )
    scores: dict[str, DimensionScore] = {
        name: _map_dimension_result(d)
        for name, d in found.dimensions.items()
        if d.score is not None
    }
    composite, dimensions = run_ranges(stored, scores)
    assert composite is not None
    return report, composite, dimensions


SPARSE: dict[str, Any] = dict.fromkeys(
    (
        "inventory",
        "receivables",
        "payables",
        "total_debt",
        "st_debt",
        "lt_debt",
        "interest_expense",
        "ocf",
        "ebitda",
        "fx_exposure",
        "commodity_exposure",
        "suppliers",
        "customers",
        "products",
        "regions",
    )
)


def test_complete_input_has_no_width_and_a_definite_category() -> None:
    report, found, dimensions = _ranges(_company())
    assert found.indicators_left_out == 0 and found.category_determined
    assert found.low == found.high == pytest.approx(report.composite.score)
    for name, span in dimensions.items():
        assert span.low == span.high == pytest.approx(report.composite.dimensions[name].score)


def test_partial_input_gives_a_range_that_holds_both_scores() -> None:
    complete, _, _ = _ranges(_company())
    partial, found, _ = _ranges(_company(inventory=None))
    assert found.indicators_left_out == 3  # quick ratio, inventory days, cash conversion cycle
    assert found.low < partial.composite.score < found.high  # type: ignore[operator]
    assert found.low <= complete.composite.score <= found.high  # type: ignore[operator]


def test_the_range_is_exactly_the_scale_applied_to_what_was_left_out() -> None:
    span = dimension_range((40.0, 3, 1))
    assert span is not None and (span.low, span.high) == (30.0, 55.0)
    both = composite_range({"a": (40.0, 3, 1), "b": (10.0, 2, 0)}, {"a": 0.5, "b": 0.5})
    assert both is not None and (both.low, both.high) == (20.0, 32.5)
    assert both.indicators_left_out == 1


def test_a_dimension_with_nothing_scored_widens_the_composite() -> None:
    both = composite_range({"a": (30.0, 2, 0), "b": (None, 0, 3)}, {"a": 0.5, "b": 0.5})
    assert both is not None and (both.low, both.high) == (15.0, 65.0)
    assert (both.low_category, both.high_category) == ("Low", "High")
    assert not both.category_determined
    # nothing at all to say about a dimension that has no indicator of either kind
    assert dimension_range((None, 0, 0)) is None


def test_extensively_missing_input_is_wide_and_has_no_category() -> None:
    _, partial, _ = _ranges(_company(inventory=None))
    report, found, dimensions = _ranges(_company(**SPARSE))
    assert found.indicators_left_out > 10
    assert found.high - found.low > 3 * (partial.high - partial.low)
    assert found.low <= report.composite.score <= found.high  # type: ignore[operator]
    assert not found.category_determined
    assert any(not span.category_determined for span in dimensions.values())


@pytest.mark.parametrize(
    "blank",
    [{"st_debt": None}, {"ocf": None}, {"interest_expense": None}, {"net_income": None}, SPARSE],
)
def test_the_stored_score_always_lies_inside_its_range(blank: dict[str, Any]) -> None:
    report, found, _ = _ranges(_company(**blank))
    assert found.low - 1e-9 <= report.composite.score <= found.high + 1e-9  # type: ignore[operator]


def test_the_range_uses_the_run_s_own_weights() -> None:
    names = ("financial_strength", "liquidity", "market", "credit", "operational")
    weights = {name: 0.2 for name in names} | {"concentration": 0.0, "macro": 0.0}
    report, found, _ = _ranges(_company(inventory=None), weights)
    assert found.low <= report.composite.score <= found.high  # type: ignore[operator]


def test_a_run_that_did_not_record_coverage_gets_no_range() -> None:
    assert run_ranges(None, {}) == (None, {})
    assert run_ranges(CompositeResult(score=40.0), {}) == (None, {})
    old = CompositeResult(
        score=40.0,
        coverage={
            "credit": _coverage(
                ENGINE.evaluate_company(_company()).composite.dimensions["credit"]
            ).model_copy(update={"missing_input": None})
        },
    )
    assert run_ranges(old, {}) == (None, {})


def test_deriving_a_range_changes_no_score_and_no_version() -> None:
    data = _company(inventory=None)
    before = ENGINE.evaluate_company(data)
    report, _, _ = _ranges(data)
    assert report.model_dump(mode="json") == before.model_dump(mode="json")
    assert REGISTRY_VERSION == "3.0.0"
