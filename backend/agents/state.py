"""The frozen 24-field ``RiskState`` contract and its nested models (Phase 9 M1a).

Authoritative source: ``docs/01_architecture/agents.md`` §1 (frozen at Phase 1).

Design constraints (approved Revision 7 plan):
- Exact 24 fields, names and declaration order as in the frozen table.
  Identifiers (``run_id``/``analysis_id``/``company_id``) are required; every
  other field is optional-until-filled (``None`` or an empty default), which
  implements the contract's ``total=False`` semantics.
- Status values are exactly ``running``/``completed``/``failed``/``needs_review``.
- Nested models are minimal but meaningful, grounded in the frozen field
  descriptions and the shapes already documented in agents.md §1/§3. This
  module deliberately imports **no** domain engine contracts: the
  orchestration state stays engine-independent (enforced by
  ``test_architecture_imports.test_agents_state_contract_avoids_domain_engine_imports``).
- ``extra="forbid"`` on every model: graph-private or unknown keys can never
  leak into public state (no ``_audit_base``-style metadata exists anywhere).
"""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

RunStatus = Literal["running", "completed", "failed", "needs_review"]


class ScenarioRequest(BaseModel):
    """``config.scenario_request`` — none | text | params (agents.md §1)."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["none", "text", "params"] = "none"
    text: str | None = None
    params: dict[str, Any] | None = None


class RunBudgets(BaseModel):
    """Per-run budgets: RUN_TIMEOUT_SECONDS (600 default) + RUN_BUDGET_TOKENS."""

    model_config = ConfigDict(extra="forbid")

    timeout_seconds: int = 600
    tokens: int | None = None


class RunConfig(BaseModel):
    """``config`` — filled at graph entry (agents.md §1)."""

    model_config = ConfigDict(extra="forbid")

    include_ml: bool = False
    weights_id: str | None = None
    scenario_request: ScenarioRequest = Field(default_factory=ScenarioRequest)
    budgets: RunBudgets = Field(default_factory=RunBudgets)
    seed: int | None = None
    versions: dict[str, str] = Field(default_factory=dict)


class ValidatedData(BaseModel):
    """``data`` — canonical financials + coverage report + source/license/currency.

    Coverage fields mirror the existing ``ValidationReport`` semantics
    (required_pct / optional_pct / blocked); ``financials`` carries the
    canonical period payload, precisely typed when M1b maps ``validate_dataset``.
    """

    model_config = ConfigDict(extra="forbid")

    required_pct: float = 0.0
    optional_pct: float = 0.0
    blocked: bool = False
    source: str = ""
    license: str = ""
    currency: str = ""
    financials: dict[str, Any] = Field(default_factory=dict)


class RatioEntry(BaseModel):
    """One registry output: ``{value, inputs_ref, period}`` (agents.md §1)."""

    model_config = ConfigDict(extra="forbid")

    value: float
    inputs_ref: str | None = None
    period: str | None = None


class RatioResults(BaseModel):
    """``ratios`` — mapping ``{formula_id → RatioEntry}``."""

    model_config = ConfigDict(extra="forbid")

    entries: dict[str, RatioEntry] = Field(default_factory=dict)


class DimensionScore(BaseModel):
    """One of the 7 dimensions: ``{score, metric_scores, contributions}``."""

    model_config = ConfigDict(extra="forbid")

    score: float
    metric_scores: dict[str, float] = Field(default_factory=dict)
    contributions: dict[str, float] = Field(default_factory=dict)


class MissingIndicator(BaseModel):
    """An indicator left out because there was not enough history."""

    model_config = ConfigDict(extra="forbid")

    formula_id: str
    name: str
    reason: str


class DimensionCoverage(BaseModel):
    """How many of a dimension's indicators its score rests on."""

    model_config = ConfigDict(extra="forbid")

    scored: int
    total: int
    insufficient_history: list[MissingIndicator] = Field(default_factory=list)
    #: Left out because an amount was never entered. ``None`` for runs before registry 3.0.0.
    missing_input: list[MissingIndicator] | None = None


class CompositeResult(BaseModel):
    """``composite`` — score, weights used + version, contributions, sensitivity."""

    model_config = ConfigDict(extra="forbid")

    score: float
    weights: dict[str, float] = Field(default_factory=dict)
    weights_version: str = ""
    contributions: dict[str, float] = Field(default_factory=dict)
    sensitivity_summary: dict[str, float] = Field(default_factory=dict)
    #: Every dimension, scored or not. ``None`` for runs made before registry 2.0.0.
    coverage: dict[str, DimensionCoverage] | None = None


class SHAPDriver(BaseModel):
    """One top SHAP driver of an anomaly."""

    model_config = ConfigDict(extra="forbid")

    feature: str
    value: float


class MLAnomaly(BaseModel):
    """Anomaly: ``(period, score, top SHAP drivers)`` (agents.md §1 ``ml``)."""

    model_config = ConfigDict(extra="forbid")

    period: str
    score: float
    top_drivers: list[SHAPDriver] = Field(default_factory=list)
    # How the drivers were produced; None when not recorded or the explanation failed.
    explainer: Literal["shap_permutation", "permutation_importance"] | None = None
    explainer_version: str | None = None


class MLUnscoredPeriod(BaseModel):
    """A period the anomaly model did not score, and why."""

    model_config = ConfigDict(extra="forbid")

    period: str
    reason: Literal["insufficient_history", "missing_ratio"]
    missing_features: list[str] = Field(default_factory=list)


class MLRunMetadata(BaseModel):
    """How one anomaly-model run produced its findings (added 2026-12-03, agents.md §1)."""

    model_config = ConfigDict(extra="forbid", protected_namespaces=())

    model: str
    model_version: str
    feature_schema_version: str
    feature_count: int
    library_version: str
    n_estimators: int
    max_samples: str
    max_features: float
    random_state: int
    expected_anomaly_rate: float
    threshold: float  # applied to the negated decision function
    periods_total: int
    periods_scored: int
    unscored_periods: list[MLUnscoredPeriod] = Field(default_factory=list)
    imputed_periods: list[str] = Field(default_factory=list)
    input_fingerprint: str


class MLFindings(BaseModel):
    """``ml`` — anomaly findings; ``None`` when ML is disabled, skipped or failed."""

    model_config = ConfigDict(extra="forbid")

    anomalies: list[MLAnomaly] = Field(default_factory=list)
    run: MLRunMetadata | None = None  # None for analyses stored before 2026-12-03


class DriverRef(BaseModel):
    """Finding driver ``{ref, value, note}`` — must reference computed values."""

    model_config = ConfigDict(extra="forbid")

    ref: str
    value: float
    note: str = ""


class AgentFinding(BaseModel):
    """Frozen ``AgentFinding`` shape (agents.md §1 note / §3)."""

    model_config = ConfigDict(extra="forbid")

    agent: str
    dimensions: list[str] = Field(default_factory=list)
    severity: str = ""
    drivers: list[DriverRef] = Field(default_factory=list)
    narrative: str = ""
    tool_calls_summary: str = ""
    confidence: float = 0.0
    status: Literal["ok", "degraded"] = "ok"


class MacroSnapshot(BaseModel):
    """``macro`` — cached macro series values + as-of dates (agents.md §1)."""

    model_config = ConfigDict(extra="forbid")

    values: dict[str, float] = Field(default_factory=dict)
    as_of: dict[str, str] = Field(default_factory=dict)


class ValidatedScenario(BaseModel):
    """``scenario`` — validated bounded params + provenance (preset/form/ai)."""

    model_config = ConfigDict(extra="forbid")

    params: dict[str, Any] = Field(default_factory=dict)
    provenance: Literal["preset", "form", "ai"] = "form"
    mapping_notes: list[str] = Field(default_factory=list)


class TwinResult(BaseModel):
    """``sim_baseline``/``sim_stressed`` — trajectory + KPIs (agents.md §1)."""

    model_config = ConfigDict(extra="forbid")

    trajectory: list[dict[str, Any]] = Field(default_factory=list)
    kpis: dict[str, float] = Field(default_factory=dict)


class StressComparison(BaseModel):
    """``stress_comparison`` — deltas, breaches, waterfall (agents.md §1)."""

    model_config = ConfigDict(extra="forbid")

    deltas: dict[str, float] = Field(default_factory=dict)
    breaches: list[str] = Field(default_factory=list)
    waterfall: list[dict[str, Any]] = Field(default_factory=list)


class Mitigation(BaseModel):
    """Library-grounded mitigation candidate (agents.md §3 output schema)."""

    model_config = ConfigDict(extra="forbid")

    risk_addressed: str
    library_id: str
    action: str
    expected_effect: str
    assumptions: list[str] = Field(default_factory=list)
    trade_offs: list[str] = Field(default_factory=list)
    confidence: float = 0.0


class ReportSection(BaseModel):
    """One report section ``{title, body_md, figures_ref[]}`` (agents.md §3)."""

    model_config = ConfigDict(extra="forbid")

    title: str
    body_md: str
    figures_ref: list[str] = Field(default_factory=list)


class ReportPack(BaseModel):
    """``report`` — sections + summary + disclaimers + result_pack reference."""

    model_config = ConfigDict(extra="forbid")

    sections: list[ReportSection] = Field(default_factory=list)
    summary: str = ""
    disclaimers: list[str] = Field(default_factory=list)
    result_pack_ref: str | None = None


class VerificationResult(BaseModel):
    """``verification`` — numeric-verifier pass/fail + mismatch list (agents.md §6)."""

    model_config = ConfigDict(extra="forbid")

    passed: bool = False
    mismatches: list[str] = Field(default_factory=list)
    attempts: int = 0


class PlanItem(BaseModel):
    """One supervisor plan step: ``{agent, ask}`` (agents.md §3)."""

    model_config = ConfigDict(extra="forbid")

    agent: str
    ask: str


class SupervisorPlan(BaseModel):
    """``plan`` — ordered agent sequence + per-agent asks (agents.md §1)."""

    model_config = ConfigDict(extra="forbid")

    items: list[PlanItem] = Field(default_factory=list)


class GuardrailEvent(BaseModel):
    """Frozen audit record shape (agents.md §1): ``{seq, rule, severity, action, detail}``.

    Event identity is the pair ``(run_id, seq)``: ``seq`` is strictly
    contiguous per run under the enforced sequential-execution model, so it
    is unique within the run. No extra stored field is added because the
    frozen contract fixes this record's shape.
    """

    model_config = ConfigDict(extra="forbid")

    seq: int
    rule: str
    severity: Literal["info", "degrade", "block"]
    action: str
    detail: str


class RunCounters(BaseModel):
    """``counters`` — all-nodes counters (agents.md §1)."""

    model_config = ConfigDict(extra="forbid")

    llm_calls: int = 0
    tool_calls: int = 0
    retries: int = 0
    replans: int = 0
    tokens_in: int = 0
    tokens_out: int = 0


class RunError(BaseModel):
    """``errors`` — structured, non-fatal issue (agents.md §1).

    ``code`` uses the stable ``backend.core.errors.ErrorCode`` values; the
    record carries no ``seq``/ID (frozen names only), so the wrapper — the
    sole generator — plus the pure append reducer are the integrity story.
    """

    model_config = ConfigDict(extra="forbid")

    code: str
    message: str
    detail: str | None = None


class RiskState(BaseModel):
    """The frozen 24-field run state (agents.md §1) — the Phase 9 state contract.

    - Identifiers are required and immutable after graph entry; every other
      field is optional-until-filled (contract ``total=False`` semantics).
    - ``extra="forbid"`` rejects any key outside the frozen inventory, so no
      internal graph metadata (e.g. a hypothetical ``_audit_base``) can ever
      appear in — or be smuggled into — public state.
    - Field order equals the frozen table order; the inventory is pinned by
      ``test_field_inventory_matches_frozen_24``.
    """

    model_config = ConfigDict(extra="forbid")

    run_id: UUID
    analysis_id: UUID
    company_id: UUID
    config: RunConfig = Field(default_factory=RunConfig)
    data: ValidatedData | None = None
    ratios: RatioResults | None = None
    dimension_scores: dict[str, DimensionScore] = Field(default_factory=dict)
    composite: CompositeResult | None = None
    ml: MLFindings | None = None
    findings: dict[str, AgentFinding] = Field(default_factory=dict)
    macro: MacroSnapshot | None = None
    scenario: ValidatedScenario | None = None
    sim_baseline: TwinResult | None = None
    sim_stressed: TwinResult | None = None
    stress_comparison: StressComparison | None = None
    mitigations: list[Mitigation] = Field(default_factory=list)
    report: ReportPack | None = None
    verification: VerificationResult | None = None
    plan: SupervisorPlan | None = None
    next_agent: str | None = None
    guardrail_events: list[GuardrailEvent] = Field(default_factory=list)
    counters: RunCounters = Field(default_factory=RunCounters)
    errors: list[RunError] = Field(default_factory=list)
    status: RunStatus = "running"
