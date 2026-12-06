"""The SHAP check's reference estimator and pass limits, tested on small made-up functions.

None of this runs the check itself (``docs/05_ml_engine/shap-check-protocol.md``).
"""

from __future__ import annotations

from itertools import combinations
from math import factorial

import numpy as np

from scripts.check_shap_attributions import SEEDS, cases, judge, reference_shapley


def _exact_shapley(predict, row: np.ndarray, background: np.ndarray) -> np.ndarray:  # type: ignore[no-untyped-def]
    n = row.size

    def value(chosen: tuple[int, ...]) -> float:
        rows = background.copy()
        rows[:, list(chosen)] = row[list(chosen)]
        return float(np.mean(predict(rows)))

    out = np.zeros(n)
    for i in range(n):
        others = [j for j in range(n) if j != i]
        for size in range(n):
            weight = factorial(size) * factorial(n - size - 1) / factorial(n)
            for chosen in combinations(others, size):
                out[i] += weight * (value((*chosen, i)) - value(chosen))
    return out


def test_reference_is_exact_for_a_linear_function() -> None:
    rng = np.random.default_rng(1)
    weights = np.array([2.0, -3.0, 0.5, 0.0])
    background, row = rng.normal(size=(7, 4)), rng.normal(size=4)
    values, base, error = reference_shapley(lambda m: m @ weights, row, background, pairs=60)
    np.testing.assert_allclose(values, weights * (row - background.mean(axis=0)), atol=1e-12)
    assert base == float(np.mean(background @ weights))
    assert error.max() < 1e-12


def test_reference_matches_exact_enumeration_with_interactions() -> None:
    rng = np.random.default_rng(2)
    background, row = rng.normal(size=(6, 5)), rng.normal(size=5)

    def predict(m: np.ndarray) -> np.ndarray:
        return m[:, 0] * m[:, 1] + np.maximum(m[:, 2], m[:, 3]) + m[:, 0] * m[:, 3] * m[:, 4]

    exact = _exact_shapley(predict, row, background)
    values, base, error = reference_shapley(predict, row, background, pairs=2000)
    assert np.all(np.abs(values - exact) <= 5 * error + 1e-12)
    assert error.max() < 0.02 * np.abs(exact).max()
    np.testing.assert_allclose(base + values.sum(), predict(row[None, :])[0], atol=1e-10)


def test_judge_applies_each_limit() -> None:
    reference = np.array([1.0, 0.8, 0.6, 0.4, 0.3, 0.1, 0.05])
    assert judge(reference.copy(), reference)["passed"]

    sixth_in_top3 = reference.copy()
    sixth_in_top3[5] = 0.9  # also a large difference
    assert not judge(sixth_in_top3, reference)["top3_in_reference_top5"]

    flipped = reference.copy()
    flipped[4] = -0.3
    assert not judge(flipped, reference)["top5_signs_match"]

    far = reference.copy()
    far[6] = 0.05 + 0.26
    result = judge(far, reference)
    assert result["top3_in_reference_top5"] and result["max_difference_share"] > 0.25
    assert not result["passed"]


def test_cases_follow_the_protocol() -> None:
    found = cases()
    assert len(found) == 18
    assert {seed for seed, _, _ in found} == set(range(40001, 40010)) == set(SEEDS)
    assert not set(SEEDS) & set(range(20001, 20091))  # M4's reserved seeds
    assert sum(variant == "clean" for _, variant, _ in found) == 9
    assert len({(c.sector, c.health) for _, _, c in found}) == 9
