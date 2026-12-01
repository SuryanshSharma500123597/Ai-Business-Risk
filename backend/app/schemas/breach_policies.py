"""Breach-policy schemas (M8 P1; extension: no breach-policy contract in api.md).

A policy overrides the three configurable stress breach thresholds of the engine's
``BreachPolicy`` (simulation.md §5 defaults: runway < 6 months, DSCR < 1.2,
interest coverage < 1.5). ``null`` keeps the frozen default. The other §5 rules
(cash below buffer, funding gap, current-ratio proxy) are not configurable.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

#: Inclusive bounds per threshold (approved plan).
THRESHOLD_BOUNDS: dict[str, tuple[float, float]] = {
    "runway_months": (0.0, 36.0),
    "dscr": (0.0, 10.0),
    "interest_coverage": (0.0, 10.0),
}


class BreachPolicyIn(BaseModel):
    """Create or version a policy: at least one threshold, each finite and in range."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    runway_months: float | None = Field(default=None, allow_inf_nan=False)
    dscr: float | None = Field(default=None, allow_inf_nan=False)
    interest_coverage: float | None = Field(default=None, allow_inf_nan=False)

    @field_validator("runway_months", "dscr", "interest_coverage", mode="before")
    @classmethod
    def _numbers_only(cls, value: Any) -> Any:
        if isinstance(value, bool):  # True/False would otherwise coerce to 1.0/0.0
            raise ValueError("must be a number")
        return value

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("name must not be blank")
        return stripped

    @model_validator(mode="after")
    def _bounds_and_at_least_one(self) -> BreachPolicyIn:
        supplied = 0
        for field, (low, high) in THRESHOLD_BOUNDS.items():
            value = getattr(self, field)
            if value is None:
                continue
            supplied += 1
            if not low <= value <= high:
                raise ValueError(f"{field} must be between {low:g} and {high:g}")
        if supplied == 0:
            raise ValueError("set at least one threshold (others keep the frozen defaults)")
        return self


class ResolvedThresholds(BaseModel):
    """The thresholds a stress test would apply (frozen defaults filled in)."""

    model_config = ConfigDict(extra="forbid")

    runway_months: float
    dscr: float
    interest_coverage: float


class BreachPolicyOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    runway_months: float | None
    dscr: float | None
    interest_coverage: float | None
    resolved: ResolvedThresholds
    previous_id: str | None
    is_latest: bool
    created_at: str


class BreachPolicyList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total: int
    items: list[BreachPolicyOut]
