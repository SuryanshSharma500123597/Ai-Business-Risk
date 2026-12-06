"""Counterfactual comparison and minimum-change search over the frozen digital twin."""

from __future__ import annotations

from typing import Any

import pytest

from backend.core.errors import AppError
from backend.data_engine.contracts import CompanyDataset, SyntheticCompanyConfig
from backend.data_engine.ingest.synthetic import generate_company
from backend.simulation import counterfactual as cf
from backend.simulation import scenarios as sc
from backend.simulation.twin import simulate


def _dataset(health: str = "stable") -> CompanyDataset:
    return generate_company(SyntheticCompanyConfig(seed=1001, periods=24, health=health))


def _values(result: dict[str, Any]) -> dict[tuple[str, str], tuple[float, float]]:
    return {
        (i["metric"], i["scope"]): (i["baseline"], i["simulated"]) for i in result["indicators"]
    }


def test_compare_matches_the_twin_and_leaves_the_data_untouched() -> None:
    dataset = _dataset()
    before = dataset.model_dump(mode="json")
    result = cf.compare(dataset, {"opex_change_pct": -6.0, "ar_days_change": -9.0})
    assert dataset.model_dump(mode="json") == before

    baseline = simulate(dataset, horizon_months=12)
    validated = sc.validate_params(
        {"name": "x", "horizon_months": 12, "ramp_months": 3,
         "opex_change_pct": -6.0, "ar_days_change": -9.0},
        origin=sc.ScenarioOrigin.FORM,
    )
    simulated = simulate(dataset, horizon_months=12, overrides=sc.to_overrides(validated))
    values = _values(result)
    assert values[("min_cash", "end")] == (
        baseline.summary.final_cash,
        simulated.summary.final_cash,
    )
    base, new = values[("ebitda", "end")]
    assert new > base  # lower operating expenses raise EBITDA
    assert all(
        i["difference"] == pytest.approx(i["simulated"] - i["baseline"])
        for i in result["indicators"]
        if i["difference"] is not None
    )
    assert [c["field"] for c in result["changes"]] == ["opex_change_pct", "ar_days_change"]
    assert result["label"].startswith("Simulated") and "not recalculated" in result["score_note"]


def test_compare_is_deterministic() -> None:
    changes = {"revenue_change_pct": 1.0}
    assert cf.compare(_dataset(), changes) == cf.compare(_dataset(), changes)


@pytest.mark.parametrize(
    "changes",
    [
        {"opex_change_pct": -15.1},  # beyond the bound
        {"opex_change_pct": 3.0},  # a worsening change is not offered here
        {"revenue_change_pct": 2.5},
        {"ar_days_change": float("nan")},
        {"interest_rate_change_pp": -1.0},  # not a permitted field
        {"opex_change_pct": 0.0},  # nothing to compare
        {},
    ],
)
def test_changes_outside_the_permitted_set_are_refused(changes: dict[str, float]) -> None:
    with pytest.raises(AppError):
        cf.compare(_dataset(), changes)


def test_levers_stay_within_the_frozen_scenario_bounds() -> None:
    for lever in cf.LEVERS:
        low, high = sc.FIELD_BOUNDS[lever.field]
        assert low <= lever.minimum and high is not None and lever.maximum <= high


def test_search_returns_the_smallest_step_that_meets_the_goal() -> None:
    dataset = _dataset("stressed")
    start = cf.options(dataset)["baseline_summary"]["min_dscr"]
    goal = cf.Goal("target", metric="min_dscr", value=start + 0.05)
    result = cf.minimum_intervention(dataset, goal)
    assert result["status"] == "found" and len(result["changes"]) == 1
    change = result["changes"][0]
    lever = cf.LEVERS_BY_FIELD[change["field"]]
    assert change["value"] in lever.steps[1:]
    # the previous, smaller step of the same change does not meet the goal
    smaller = lever.steps[lever.steps.index(change["value"]) - 1]
    if smaller:
        run = cf._run(dataset, {lever.field: smaller}, 12, 3)
        assert run.summary.min_dscr is not None and run.summary.min_dscr < goal.value
    assert result["comparison"]["changes"] == result["changes"]
    assert "not a proven optimum" in result["method_note"]
    assert result == cf.minimum_intervention(dataset, goal)


def test_search_respects_the_chosen_levers() -> None:
    dataset = _dataset("stressed")
    start = cf.options(dataset)["baseline_summary"]["min_dscr"]
    goal = cf.Goal("target", metric="min_dscr", value=start + 0.05)
    result = cf.minimum_intervention(dataset, goal, ["opex_change_pct"])
    assert {c["field"] for c in result["changes"]} <= {"opex_change_pct"}


def test_candidates_are_ordered_by_number_of_changes_then_size() -> None:
    ordered = cf._candidates(list(cf.LEVERS_BY_FIELD))
    assert len(ordered) == 5 * 6 * 6 * 6 - 1
    counts = [len(c) for c in ordered]
    assert counts == sorted(counts)


def test_no_feasible_intervention_is_stated() -> None:
    result = cf.minimum_intervention(_dataset(), cf.Goal("target", metric="final_cash", value=1e15))
    assert result["status"] == "not_feasible"
    assert result["changes"] == [] and result["comparison"] is None
    assert result["unmet_at_maximum"] == ["final_cash"]
    assert result["explanation"].startswith("No combination")


def test_a_goal_already_met_needs_no_change() -> None:
    dataset = _dataset("healthy")
    assert cf.options(dataset)["baseline_breaches"] == []
    result = cf.minimum_intervention(dataset, cf.Goal("clear_breaches"))
    assert result["status"] == "already_met" and result["changes"] == []


@pytest.mark.parametrize(
    "goal",
    [
        cf.Goal("clear_breaches", rules=("current_ratio_proxy_below_1",)),  # never evaluable
        cf.Goal("clear_breaches", rules=("made_up",)),
        cf.Goal("target", metric="composite_score", value=1.0),
    ],
)
def test_unsupported_goals_are_refused(goal: cf.Goal) -> None:
    with pytest.raises(AppError):
        cf.minimum_intervention(_dataset(), goal)
