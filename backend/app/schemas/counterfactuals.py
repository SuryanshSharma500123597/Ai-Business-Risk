"""Requests and responses of the what-if (counterfactual) endpoints. Nothing here is stored."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.simulation.counterfactual import (
    DEFAULT_HORIZON,
    DEFAULT_RAMP,
    MAX_HORIZON,
    MIN_HORIZON,
)


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    horizon_months: int = Field(default=DEFAULT_HORIZON, ge=MIN_HORIZON, le=MAX_HORIZON)
    ramp_months: int = Field(default=DEFAULT_RAMP, ge=0, le=MAX_HORIZON)


class CounterfactualRequest(_Request):
    #: field -> value; the permitted fields and ranges come from the options endpoint
    changes: dict[str, float]


class GoalIn(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    type: Literal["clear_breaches", "target"]
    rules: list[str] = Field(default_factory=list, max_length=10)
    metric: str = ""
    value: float | None = None


class MinimumInterventionRequest(_Request):
    goal: GoalIn
    levers: list[str] | None = Field(default=None, max_length=10)


class LeverOut(BaseModel):
    field: str
    label: str
    unit: str
    minimum: float
    maximum: float
    meaning: str


class TargetOut(BaseModel):
    metric: str
    label: str


class CounterfactualOptionsOut(BaseModel):
    levers: list[LeverOut]
    targets: list[TargetOut]
    horizon_months: int
    min_horizon_months: int
    max_horizon_months: int
    default_ramp_months: int
    currency: str
    baseline_breaches: list[str]
    baseline_summary: dict[str, float | None]


class ChangeOut(BaseModel):
    field: str
    label: str
    unit: str
    value: float


class IndicatorOut(BaseModel):
    metric: str
    scope: str
    unit: str
    baseline: float | None
    simulated: float | None
    difference: float | None


class WarningOut(BaseModel):
    rule: str
    threshold: float | None
    baseline_status: str
    simulated_status: str
    baseline_months: int
    simulated_months: int


class CounterfactualOut(BaseModel):
    label: str
    score_note: str
    horizon_months: int
    ramp_months: int
    currency: str
    changes: list[ChangeOut]
    indicators: list[IndicatorOut]
    warnings: list[WarningOut]


class MinimumInterventionOut(BaseModel):
    status: Literal["found", "already_met", "not_feasible"]
    goal: str
    explanation: str
    method_note: str
    label: str
    changes: list[ChangeOut]
    tried: int
    unmet_at_maximum: list[str]
    comparison: CounterfactualOut | None
