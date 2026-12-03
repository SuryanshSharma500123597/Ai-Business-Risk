"""Stage 3 M3: the rolling z-score / IQR rule against hand-calculated values.

Reference history 1..8: mean 4.5, sample standard deviation sqrt(6), Q1 2.75, Q3 6.25,
IQR 3.5, so the Tukey limits are -2.5 and 11.5.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from backend.data_engine.contracts import SyntheticCompanyConfig
from backend.data_engine.ingest.synthetic import generate_company
from backend.external_data.evaluation import FROZEN_RULE_PARAMETERS
from backend.ml_engine import baseline
from backend.ml_engine.baseline import rolling_rule_baseline
from backend.ml_engine.features import build_feature_frame

HISTORY = [float(v) for v in range(1, 9)]


def _last(values: list[float], **parameters: float) -> tuple[bool, float, list[str]]:
    result = rolling_rule_baseline(pd.DataFrame({"x": values}), **parameters)  # type: ignore[arg-type]
    return result.flags[-1], result.scores[-1], result.breached_features[-1]


def _hand_z(current: float) -> float:
    return abs(current - 4.5) / math.sqrt(6)


@pytest.mark.parametrize(
    ("current", "flagged"),
    [
        (12.0, True),  # z above 3 and above the upper limit
        (11.6, True),  # z below 3: the IQR rule alone flags it
        (11.5, False),  # exactly on the upper limit
        (-2.6, True),
        (-2.5, False),  # exactly on the lower limit
        (4.5, False),
    ],
)
def test_hand_calculated_flags_and_scores(current: float, flagged: bool) -> None:
    flag, score, breached = _last([*HISTORY, current])
    assert flag is flagged
    assert score == pytest.approx(_hand_z(current))
    assert breached == (["x"] if flagged else [])


def test_z_rule_alone_flags_at_the_threshold() -> None:
    wide = {"iqr_multiplier": 100.0}  # the IQR rule cannot fire
    at = _hand_z(12.0)
    assert _last([*HISTORY, 12.0], z_threshold=at, **wide)[0] is True
    assert _last([*HISTORY, 12.0], z_threshold=at + 1e-9, **wide)[0] is False


def test_score_is_the_z_value_even_when_only_the_iqr_rule_fires() -> None:
    flag, score, _ = _last([*HISTORY, 11.6])
    assert flag is True and score < baseline.RULE_Z_THRESHOLD


def test_eight_earlier_values_are_required() -> None:
    assert _last([*HISTORY[:7], 1000.0]) == (False, 0.0, [])
    assert _last([*HISTORY, 1000.0])[0] is True


def test_missing_values_do_not_count_towards_the_minimum() -> None:
    assert _last([*HISTORY[:7], np.nan, 1000.0]) == (False, 0.0, [])
    assert _last([*HISTORY, np.nan]) == (False, 0.0, [])


def test_only_the_previous_twelve_values_are_used() -> None:
    previous = [*HISTORY, *HISTORY[:4]]  # exactly 12
    expected = _last([*previous, 12.0])
    assert _last([1000.0, *previous, 12.0]) == expected  # 13th value back is ignored
    assert _last([*previous[1:], 1000.0, 12.0]) != expected


def test_a_jump_after_a_constant_history_is_not_flagged() -> None:
    """Documented limitation: both spread measures are zero."""
    assert _last([5.0] * 8 + [500.0]) == (False, 0.0, [])


def test_one_unusual_column_flags_the_period_and_scores_take_the_maximum() -> None:
    frame = pd.DataFrame({"quiet": [*HISTORY, 4.5], "loud": [*HISTORY, 12.0]})
    result = rolling_rule_baseline(frame)
    assert result.flags[-1] is True
    assert result.breached_features[-1] == ["loud"]
    assert result.scores[-1] == pytest.approx(_hand_z(12.0))


def test_later_values_never_change_earlier_results() -> None:
    values = [float(v) for v in np.random.default_rng(1).normal(size=24)]
    first = rolling_rule_baseline(pd.DataFrame({"x": values}))
    second = rolling_rule_baseline(pd.DataFrame({"x": [*values[:15], *[1e6] * 9]}))
    assert first.scores[:15] == second.scores[:15]
    assert first.flags[:15] == second.flags[:15]
    assert first.breached_features[:15] == second.breached_features[:15]


def test_later_periods_never_change_earlier_features_or_results() -> None:
    periods = generate_company(SyntheticCompanyConfig(seed=3001, periods=24)).periods
    changed = [
        period if i < 18 else period.model_copy(update={"revenue": (period.revenue or 0.0) * 9})
        for i, period in enumerate(periods)
    ]
    first, second = build_feature_frame(periods), build_feature_frame(changed)
    assert not first.iloc[18:].equals(second.iloc[18:])  # the change is real
    pd.testing.assert_frame_equal(first.iloc[:18], second.iloc[:18])
    assert rolling_rule_baseline(first).scores[:18] == rolling_rule_baseline(second).scores[:18]


def test_feature_rows_are_put_in_period_order() -> None:
    periods = generate_company(SyntheticCompanyConfig(seed=3001, periods=24)).periods
    pd.testing.assert_frame_equal(
        build_feature_frame(periods), build_feature_frame(list(reversed(periods)))
    )


def test_external_evaluation_uses_the_same_settings() -> None:
    assert FROZEN_RULE_PARAMETERS == {
        "window": baseline.RULE_WINDOW,
        "min_periods": baseline.RULE_MIN_PERIODS,
        "z_threshold": baseline.RULE_Z_THRESHOLD,
        "iqr_multiplier": baseline.RULE_IQR_MULTIPLIER,
    }
