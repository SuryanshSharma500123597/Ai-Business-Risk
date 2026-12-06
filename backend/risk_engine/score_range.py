"""Possible range of a score computed from incomplete data (risk-engine.md §1c).

Derived from a run's own scores and coverage; it changes no score and is not part of the formula
registry. The only assumption is the scale itself: an indicator that was left out could have scored
anything from 0 to 100. No value is invented and none is chosen within that range.

It covers indicators left out for lack of data. It does not cover fixed assumptions or substitutes
inside indicators that were scored, nor series the application never connects.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass

from backend.risk_engine.contracts import get_severity_label

#: One dimension: (score or None, indicators scored, indicators left out for lack of data).
Part = tuple[float | None, int, int]


@dataclass(frozen=True)
class PossibleRange:
    low: float
    high: float
    low_category: str
    high_category: str
    category_determined: bool
    indicators_left_out: int

    def as_dict(self) -> dict[str, float | str | bool | int]:
        return asdict(self)


def _label(score: float) -> str:
    label = get_severity_label(score)
    return label.value if label else ""


def _build(low: float, high: float, left_out: int) -> PossibleRange:
    # rounding noise must not push a bound across the scale or a category boundary
    low, high = (round(min(100.0, max(0.0, value)), 9) for value in (low, high))
    return PossibleRange(
        low, high, _label(low), _label(high), _label(low) == _label(high), left_out
    )


def dimension_range(part: Part) -> PossibleRange | None:
    """The range of one dimension's mean, or ``None`` when it has no indicator at all."""
    score, scored, left_out = part
    if scored + left_out == 0:
        return None
    known = (score or 0.0) * scored
    total = scored + left_out
    return _build(known / total, (known + 100.0 * left_out) / total, left_out)


def composite_range(
    parts: Mapping[str, Part], weights: Mapping[str, float]
) -> PossibleRange | None:
    """The range of the weighted composite.

    A dimension with nothing scored but something left out is included from 0 to 100 with its
    weight, because with complete data it would have counted.
    """
    low = high = weight_sum = 0.0
    left_out = 0
    for name, part in parts.items():
        bounds = dimension_range(part)
        weight = weights.get(name, 0.0)
        if bounds is None or weight <= 0:
            continue
        low += weight * bounds.low
        high += weight * bounds.high
        weight_sum += weight
        left_out += bounds.indicators_left_out
    if weight_sum <= 0:
        return None
    return _build(low / weight_sum, high / weight_sum, left_out)
