"""Stress-test schemas (M8 P1; api.md ``/analyses/{id}/stress-tests``, ``/stress-tests/{id}``).

The engine's own ``KPIImpact``, ``Breach`` and ``WaterfallComponent`` models are reused
for the comparison parts, so the API shows exactly what the frozen engine produced.
Extensions to api.md: the optional ``breach_policy_id`` in the request, and ``200`` with
the full result instead of ``202 {stress_test_id}`` (the run is synchronous).
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from backend.simulation.stress import Breach, KPIImpact, WaterfallComponent


class StressTestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str = Field(min_length=1, max_length=64)
    breach_policy_id: str | None = Field(default=None, min_length=1, max_length=64)


class TrajectoryPoint(BaseModel):
    """One month of the frozen simulation.md §5 series (ratios ``null`` when undefined)."""

    model_config = ConfigDict(extra="forbid")

    period_index: int
    period_end: str
    revenue: float
    gross_profit: float
    ebitda: float
    ebit: float
    net_income: float
    cash: float
    debt: float
    receivables: float
    inventory: float
    payables: float
    dscr: float | None
    interest_coverage: float | None
    runway_months: float | None
    funding_gap: bool


class SimulationOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trajectory: list[TrajectoryPoint]
    kpis: dict[str, Any]


class AppliedPolicy(BaseModel):
    """The thresholds this stress test applied (a copy: later policy changes never alter it)."""

    model_config = ConfigDict(extra="forbid")

    breach_policy_id: str | None
    thresholds: dict[str, float]


class StressTestOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    analysis_id: str
    scenario_id: str
    scenario_name: str
    horizon_months: int
    policy: AppliedPolicy
    baseline: SimulationOut
    stressed: SimulationOut
    kpi_comparison: list[KPIImpact]
    breaches: list[Breach]
    waterfall: list[WaterfallComponent]
    below_bridge: list[WaterfallComponent]
    interaction_residual: float
    dimension_deltas: Any | None = Field(
        description="Deferred (D-6-7): always null; see dimension_deltas_note."
    )
    dimension_deltas_note: dict[str, Any] | None
    versions: dict[str, str]
    notes: dict[str, str]
    dataset_sha256: str
    result_hash: str
    created_at: str


class StressTestSummary(BaseModel):
    """One stored stress test, without the trajectories (``GET /analyses/{id}/stress-tests``).

    The full result stays at ``GET /stress-tests/{id}``. ``breached_rules`` lists the rules
    whose status is ``breached``; ``rules_evaluated`` counts every breach rule the run
    reported (breached, not breached or unevaluable).
    """

    model_config = ConfigDict(extra="forbid")

    id: str
    analysis_id: str
    scenario_id: str
    scenario_name: str
    horizon_months: int
    breach_policy_id: str | None
    breached_rules: list[str]
    rules_evaluated: int
    result_hash: str
    created_at: str


class StressTestList(BaseModel):
    """Newest first (``{total, items}``, ``limit``/``offset`` as the other lists)."""

    model_config = ConfigDict(extra="forbid")

    total: int
    items: list[StressTestSummary]
