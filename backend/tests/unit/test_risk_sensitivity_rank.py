"""Spearman rank correlation used by the weight-sensitivity analysis (Phase C fix).

The denominator used to be n*(n^3 - n) instead of n*(n^2 - 1), a factor n too large, so a fully
reversed ranking of 3 items returned 0.33 instead of -1 and every value was compressed toward 1.
"""

from __future__ import annotations

import itertools
import random

import pytest
from scipy.stats import spearmanr

from backend.risk_engine.sensitivity import _calculate_spearman_rank as rho


def _names(n: int) -> list[str]:
    return [f"d{i}" for i in range(n)]


@pytest.mark.parametrize("n", [2, 3, 4, 5, 7])
def test_identical_ordering_is_plus_one(n: int) -> None:
    assert rho(_names(n), _names(n)) == pytest.approx(1.0)


@pytest.mark.parametrize("n", [2, 3, 4, 5, 7])
def test_fully_reversed_ordering_is_minus_one(n: int) -> None:
    assert rho(_names(n), list(reversed(_names(n)))) == pytest.approx(-1.0)


def test_known_values() -> None:
    # One adjacent swap in 5 items: sum d^2 = 2 -> 1 - 6*2/(5*24) = 0.9
    assert rho(list("abcde"), list("bacde")) == pytest.approx(0.9)
    # Two adjacent swaps: sum d^2 = 4 -> 1 - 24/120 = 0.8
    assert rho(list("abcde"), list("badce")) == pytest.approx(0.8)
    # n = 3, rotate by one: d = (1, 1, 2) -> sum d^2 = 6 -> 1 - 36/24 = -0.5
    assert rho(list("abc"), list("bca")) == pytest.approx(-0.5)


def test_matches_scipy_on_every_permutation_of_five() -> None:
    base = _names(5)
    for perm in itertools.permutations(base):
        expected = spearmanr(range(5), [base.index(x) for x in perm]).statistic
        assert rho(base, list(perm)) == pytest.approx(float(expected), abs=1e-12)


def test_matches_scipy_on_random_larger_permutations() -> None:
    rng = random.Random(0)
    for n in (6, 7, 9):
        base = _names(n)
        for _ in range(40):
            perm = base[:]
            rng.shuffle(perm)
            expected = spearmanr(range(n), [base.index(x) for x in perm]).statistic
            assert rho(base, perm) == pytest.approx(float(expected), abs=1e-12)


def test_values_stay_within_minus_one_and_one() -> None:
    base = _names(7)
    rng = random.Random(1)
    for _ in range(200):
        perm = base[:]
        rng.shuffle(perm)
        assert -1.0 - 1e-12 <= rho(base, perm) <= 1.0 + 1e-12


@pytest.mark.parametrize(
    ("rank1", "rank2"),
    [([], []), (["a"], ["a"]), (["a", "b"], ["a"])],
)
def test_degenerate_inputs_keep_the_documented_default_of_one(
    rank1: list[str], rank2: list[str]
) -> None:
    assert rho(rank1, rank2) == 1.0
