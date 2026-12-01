"""D1: contribution-based rank stability (four independent measures).

The earlier measure ranked raw dimension scores, which do not depend on the
weights, so it was 1.0 by construction. These tests pin the redesigned method:
tie-aware Spearman on weighted contributions, top-driver consistency,
severity-band consistency, valid-scenario accounting and null semantics.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from statistics import mean

import pytest
from scipy.stats import spearmanr

from backend.data_engine.contracts import HealthStatus, Sector, SyntheticCompanyConfig
from backend.data_engine.ingest.synthetic import generate_company
from backend.risk_engine.contracts import DimensionResult
from backend.risk_engine.engine import QuantitativeRiskEngine
from backend.risk_engine.registry import DEFAULT_DIMENSION_WEIGHTS
from backend.risk_engine.scoring import aggregate_composite
from backend.risk_engine.sensitivity import (
    RANK_TIE_REL_TOL,
    run_sensitivity_analysis,
    tie_aware_spearman,
    tie_groups,
    top_driver_group,
)

DIMS = sorted(DEFAULT_DIMENSION_WEIGHTS)


def _dims(scores: dict[str, float | None]) -> dict[str, DimensionResult]:
    return {
        key: DimensionResult(
            dimension_id=key, name=key, score=score, weight=DEFAULT_DIMENSION_WEIGHTS[key]
        )
        for key, score in scores.items()
    }


def _scores(values: Sequence[float | None]) -> dict[str, float | None]:
    return dict(zip(DIMS, values, strict=True))


def _scipy_reference(scores: dict[str, float | None], weights: dict[str, float] | None) -> float:
    """Mean scipy Spearman (average ranks for ties) over the same valid scenarios."""
    result = run_sensitivity_analysis(_dims(scores), base_weights=weights)
    base = aggregate_composite(_dims(scores), custom_weights=weights)
    available = sorted(k for k, v in scores.items() if v is not None)
    base_c = [base.dimensions[k].contribution for k in available]
    values = []
    for scenario in result.scenarios:
        perturbed = aggregate_composite(_dims(scores), custom_weights=scenario.weights)
        values.append(
            float(spearmanr(base_c, [perturbed.dimensions[k].contribution for k in available])[0])
        )
    return mean(values)


# --- helpers ---------------------------------------------------------------------------


def test_tie_groups_are_scale_relative_and_deterministic() -> None:
    values = {"a": 10.0, "b": 10.0 * (1 + 0.5 * RANK_TIE_REL_TOL), "c": 5.0, "d": 0.0, "e": 0.0}
    assert tie_groups(values) == [["a", "b"], ["c"], ["d", "e"]]
    scaled = {k: v * 1e6 for k, v in values.items()}
    assert tie_groups(scaled) == tie_groups(values)
    shrunk = {k: v * 1e-6 for k, v in values.items()}
    assert tie_groups(shrunk) == tie_groups(values)
    assert tie_groups({"x": 1.0, "y": 1.0 + 1e-6}) == [["y"], ["x"]]  # well above tolerance


def test_tie_aware_spearman_matches_scipy_with_ties() -> None:
    rng = random.Random(7)
    for _ in range(200):
        a = {k: float(rng.choice([0, 1, 2, 3, 3, 5])) for k in DIMS}
        b = {k: float(rng.choice([0, 1, 2, 2, 4, 6])) for k in DIMS}
        ours = tie_aware_spearman(a, b)
        if len(set(a.values())) == 1 or len(set(b.values())) == 1:
            assert ours is None  # no variance: undefined
            continue
        expected = float(spearmanr([a[k] for k in DIMS], [b[k] for k in DIMS])[0])
        assert ours == pytest.approx(expected, abs=1e-12)


def test_top_driver_group_semantics() -> None:
    assert top_driver_group({"a": 3.0, "b": 2.0, "c": 1.0}) == ["a"]
    assert top_driver_group({"a": 3.0, "b": 3.0, "c": 1.0}) == ["a", "b"]  # tie group
    assert top_driver_group({"a": 2.0, "b": 2.0}) is None  # every value ties
    assert top_driver_group({"a": 2.0}) is None  # fewer than two


# --- the four measures -----------------------------------------------------------------------


def test_well_separated_contributions_are_fully_stable() -> None:
    result = run_sensitivity_analysis(_dims(_scores([1, 3, 9, 27, 81, 2, 6])))
    assert result.scenarios_evaluated == 14 and result.scenarios_excluded == 0
    assert result.rank_spearman_mean == pytest.approx(1.0)
    assert result.rank_spearman_min == pytest.approx(1.0)
    assert result.top_driver_consistency == pytest.approx(1.0)
    assert result.severity_band_consistency == pytest.approx(1.0)


def test_near_tie_lowers_correlation_and_matches_scipy() -> None:
    scores = _scores([50.0, 51.0, 10.0, 20.0, 30.0, 70.0, 90.0])
    result = run_sensitivity_analysis(_dims(scores))
    assert result.rank_spearman_mean is not None and result.rank_spearman_min is not None
    assert result.rank_spearman_min < 1.0
    assert result.rank_spearman_mean == pytest.approx(_scipy_reference(scores, None), abs=1e-12)


def test_top_driver_change_is_counted() -> None:
    # Two leading dimensions 2% apart: a +20% weight on the runner-up overtakes the leader.
    result = run_sensitivity_analysis(_dims(_scores([60.0, 61.2, 10.0, 12.0, 14.0, 16.0, 18.0])))
    assert result.top_driver_consistency is not None
    assert 0.0 < result.top_driver_consistency < 1.0


def test_measures_are_independent_of_score_scale() -> None:
    base = [5.0, 20.0, 35.0, 36.0, 60.0, 80.0, 95.0]
    reference = run_sensitivity_analysis(_dims(_scores(base)))
    for factor in (1e-6, 0.5):
        scaled = run_sensitivity_analysis(_dims(_scores([v * factor for v in base])))
        assert scaled.rank_spearman_mean == pytest.approx(reference.rank_spearman_mean)
        assert scaled.rank_spearman_min == pytest.approx(reference.rank_spearman_min)
        assert scaled.top_driver_consistency == pytest.approx(reference.top_driver_consistency)
    # Severity band depends on absolute level by definition; it is not scale-invariant.


def test_all_tied_contributions_leave_rank_measures_undefined() -> None:
    result = run_sensitivity_analysis(_dims(_scores([40.0] * 7)))
    assert result.rank_spearman_mean is None and result.rank_spearman_min is None
    assert result.top_driver_consistency is None
    assert result.severity_band_consistency == pytest.approx(1.0)  # composite stays 40


def test_fewer_than_two_dimensions_gives_all_four_null() -> None:
    result = run_sensitivity_analysis(_dims(_scores([45.0, None, None, None, None, None, None])))
    assert result.rank_spearman_mean is None
    assert result.rank_spearman_min is None
    assert result.top_driver_consistency is None
    assert result.severity_band_consistency is None
    assert result.score_range == pytest.approx(0.0)


def test_non_renormalizable_scenarios_are_excluded_and_counted() -> None:
    weights = {k: 0.0 for k in DIMS}
    weights[DIMS[0]], weights[DIMS[1]] = 0.9, 0.1
    scores = _scores([20.0, 60.0, None, None, None, None, None])
    result = run_sensitivity_analysis(_dims(scores), base_weights=weights)
    # DIMS[0] x1.2 = 1.08 > 1 cannot be renormalized: excluded, not computed.
    assert result.scenarios_excluded == 1
    assert result.scenarios_evaluated == 3
    for scenario in result.scenarios:
        assert sum(scenario.weights.values()) == pytest.approx(1.0)


def test_zero_weight_dimensions_are_not_perturbed() -> None:
    weights = dict(DEFAULT_DIMENSION_WEIGHTS)
    weights[DIMS[0]] = 0.0
    total = sum(weights.values())
    weights = {k: v / total for k, v in weights.items()}
    result = run_sensitivity_analysis(_dims(_scores([10, 20, 30, 40, 50, 60, 70])), weights)
    assert result.scenarios_evaluated == 12 and result.scenarios_excluded == 0
    assert DIMS[0] not in {s.perturbed_dimension for s in result.scenarios}


def test_every_scenario_keeps_weights_summing_to_one() -> None:
    result = run_sensitivity_analysis(_dims(_scores([10, 20, 30, 40, 50, 60, 70])))
    assert all(sum(s.weights.values()) == pytest.approx(1.0) for s in result.scenarios)


def test_composite_near_a_band_boundary_flips_band() -> None:
    # Composite 49.8 (Moderate); +20% on the 100-score dimension lifts it past 50 (High).
    near = run_sensitivity_analysis(_dims(_scores([0.0, 100.0, 49.0, 49.0, 49.0, 49.0, 52.6])))
    assert near.baseline_score == pytest.approx(49.8)
    assert near.severity_band_consistency is not None and near.severity_band_consistency < 1.0
    far = run_sensitivity_analysis(_dims(_scores([26.0, 28.0, 30.0, 30.0, 32.0, 32.0, 32.0])))
    assert far.severity_band_consistency == pytest.approx(1.0)


def test_real_companies_give_informative_varying_values() -> None:
    """Regression guard: the old measure was 1.0 for every company."""
    means = []
    for health in HealthStatus:
        for sector in Sector:
            config = SyntheticCompanyConfig(seed=1001, periods=24, health=health, sector=sector)
            report = QuantitativeRiskEngine().evaluate_company(generate_company(config))
            assert report.sensitivity.scenarios_evaluated == 14
            assert report.sensitivity.rank_spearman_mean is not None
            means.append(round(report.sensitivity.rank_spearman_mean, 6))
    assert len(set(means)) > 1
    assert min(means) < 1.0
