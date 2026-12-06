"""Request/response schemas for analyses, scenarios and results (Phase E).

Field names follow docs/01_architecture/api.md §2. Documented additions:
``AnalysisStatus.pending_scenario_id`` (which scenario awaits /confirm),
``GET /analyses/{id}/anomalies`` and ``GET /analyses/{id}/report``.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ScenarioSpec(BaseModel):
    """``scenario`` of an analysis request: none | text | params | preset."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["none", "text", "params", "preset"] = "none"
    text: str | None = Field(default=None, min_length=1, max_length=2000)
    params: dict[str, Any] | None = None
    preset_id: str | None = Field(default=None, min_length=1, max_length=64)

    @model_validator(mode="after")
    def _fields_match_mode(self) -> ScenarioSpec:
        required = {"text": "text", "params": "params", "preset": "preset_id"}.get(self.mode)
        supplied = {
            name
            for name in ("text", "params", "preset_id")
            if getattr(self, name) is not None
        }
        expected = {required} if required else set()
        if supplied != expected:
            raise ValueError(
                f"scenario mode '{self.mode}' requires exactly {sorted(expected) or 'no'} "
                f"field(s); got {sorted(supplied)}"
            )
        return self


class AnalysisCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    include_ml: bool = False
    weights_id: str | None = None
    seed: int | None = Field(default=None, ge=0)
    scenario: ScenarioSpec = Field(default_factory=ScenarioSpec)


class AnalysisAccepted(BaseModel):
    model_config = ConfigDict(extra="forbid")

    analysis_id: str
    status: str
    scenario_confirmation_required: bool


class PossibleRangeOut(BaseModel):
    """Where a score could lie given the indicators left out (risk-engine.md §1c)."""

    model_config = ConfigDict(extra="forbid")

    low: float
    high: float
    low_category: str
    high_category: str
    category_determined: bool
    indicators_left_out: int


class AnalysisStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    company_id: str
    status: str
    composite_score: float | None
    severity: str | None
    engine_version: str | None
    registry_version: str | None
    graph_version: str | None
    started_at: str | None
    finished_at: str | None
    error: dict[str, Any] | None
    pending_scenario_id: str | None = None
    #: Indicators left out of the scores for lack of history; ``None`` when not recorded.
    indicators_missing_history: int | None = None
    indicators_missing_input: int | None = None  # None before registry 3.0.0
    #: None before registry 3.0.0. ``severity`` is null when the category is not determined.
    possible_range: PossibleRangeOut | None = None


class AnalysisList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total: int
    items: list[AnalysisStatus]


class MetricScore(BaseModel):
    """One scored metric: api.md ``{formula_id, value, score, band_source}`` + contribution.

    ``band_source``: ``anchors`` (interpolated on the frozen band anchors) or
    ``edge_case`` (frozen edge-case score applied verbatim). ``value`` and
    ``band_source`` are ``null`` only for runs whose engine detail was not stored.
    """

    model_config = ConfigDict(extra="forbid")

    formula_id: str
    value: float | None
    score: float
    band_source: str | None
    contribution: float | None = None


class WeightSensitivity(BaseModel):
    """Composite score with one dimension's weight at -20% and +20%."""

    model_config = ConfigDict(extra="forbid")

    dimension: str
    minus20: float | None
    plus20: float | None


class RankStabilityOut(BaseModel):
    """Dimension-rank stability under the frozen ±20% weight perturbation (D1).

    Four **independent** measures, never combined into one score, computed on
    weighted dimension contributions (effective weight x dimension score). Each
    is ``null`` when undefined: fewer than two available dimensions, no valid
    perturbation, an all-tied ranking (Spearman) or an indistinguishable top
    group (top driver). ``top_drivers_baseline`` lists the dimensions tied for
    the largest baseline contribution.
    """

    model_config = ConfigDict(extra="forbid")

    method: Literal["spearman_of_weighted_contributions"]
    perturbation: str
    scenarios_evaluated: int
    scenarios_excluded: int
    spearman_mean: float | None
    spearman_min: float | None
    top_driver_consistency: float | None
    severity_band_consistency: float | None
    top_drivers_baseline: list[str] | None
    caveats: list[str]


class SensitivityOut(BaseModel):
    """Weight sensitivity (risk-engine.md §1 frozen method: ±20% per weight).

    ``per_weight`` is the frozen api.md shape. ``score_range`` (max - min of the
    perturbed composites) and ``rank_stability`` are the composite range and
    dimension-rank stability the frozen method requires (additive fields; api.md
    has none). ``rank_stability`` is ``null`` for runs stored before D1.
    """

    model_config = ConfigDict(extra="forbid")

    per_weight: list[WeightSensitivity]
    score_range: float | None
    rank_stability: RankStabilityOut | None


class RiskFactorOut(BaseModel):
    """A scored metric as a risk factor (database.md ``risk_factors``), riskiest first."""

    model_config = ConfigDict(extra="forbid")

    dimension: str
    factor: str
    formula_id: str | None
    value: float | None
    score: float | None
    severity: str | None
    explanation: str | None


class DimensionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    score: float
    severity: str  # "" when the possible range spans more than one category
    metrics: list[MetricScore]
    possible_range: PossibleRangeOut | None = None


class CompositeOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    score: float
    severity: str
    weights_used: dict[str, float]
    weights_version: str
    contributions: dict[str, float]
    sensitivity: SensitivityOut
    possible_range: PossibleRangeOut | None = None


class MissingIndicatorOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    formula_id: str
    name: str
    reason: str


class CoverageOut(BaseModel):
    """What a dimension's score rests on: ``scored`` of ``total`` indicators."""

    model_config = ConfigDict(extra="forbid")

    scored: int
    total: int
    insufficient_history: list[MissingIndicatorOut]
    missing_input: list[MissingIndicatorOut] | None = None


class RisksOut(BaseModel):
    """api.md ``/risks`` plus ``detail_available``.

    ``detail_available`` is ``false`` when the per-metric detail could not be
    shown to match the run and was not stored: metric ``value``/``band_source``
    are then ``null`` and ``factors``/``per_weight`` are empty *because they are
    unknown*, not because there are none. Scores and contributions are always
    the run's own values.
    """

    model_config = ConfigDict(extra="forbid")

    detail_available: bool
    dimensions: dict[str, DimensionOut]
    composite: CompositeOut
    factors: list[RiskFactorOut]
    #: Every dimension, including any left unscored; ``None`` for runs made before registry 2.0.0.
    coverage: dict[str, CoverageOut] | None = None


class BankruptcyModelOut(BaseModel):
    """One supervised model's own output. ``model_score`` is not a dependable probability."""

    model_config = ConfigDict(extra="forbid", protected_namespaces=())

    name: str
    chosen: bool
    status: str  # scored | unavailable
    flagged: bool | None
    model_score: float | None
    flag_threshold: float | None
    recall: float
    precision: float
    error: str | None


class BankruptcyModelsOut(BaseModel):
    """Experimental supervised models: separate from the risk score and the anomaly detector."""

    model_config = ConfigDict(extra="forbid")

    version: str
    experimental: bool
    task: str
    horizon_days: int
    status: str  # scored | insufficient_inputs | unavailable
    reason: str
    missing_inputs: list[str]
    basis: str
    period_end: str
    warnings: list[str]
    limitations: list[str]
    models: list[BankruptcyModelOut]


class AnomalyOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    period: str
    score: float
    top_drivers: list[dict[str, Any]]
    explainer: str | None = None
    explainer_version: str | None = None


class AnomaliesOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool
    items: list[AnomalyOut]
    status: Literal["not_requested", "completed", "skipped", "failed"]
    reason: str | None = None
    run: dict[str, Any] | None = None


class MitigationOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    risk_addressed: str
    library_id: str
    action: str
    expected_effect: str
    assumptions: list[str]
    trade_offs: list[str]
    confidence: float
    verified_numbers: bool


class MitigationsOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[MitigationOut]


class ReportOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str
    summary: str
    sections: list[dict[str, Any]]
    disclaimers: list[str]
    result_pack_ref: str | None
    verification: dict[str, Any] | None
    stress: dict[str, Any] | None


class TraceOut(BaseModel):
    """api.md ``/trace`` plus additive fields (M8 P1 step 6): step ``error``, LLM-call
    ``seq``/``status``, and the run's ``usage`` summary. Token totals cover only calls
    that reported usage; ``calls_without_usage`` counts the rest (never estimated)."""

    model_config = ConfigDict(extra="forbid")

    run: dict[str, Any]
    steps: list[dict[str, Any]]
    llm_calls: list[dict[str, Any]]
    guardrail_events: list[dict[str, Any]]
    usage: dict[str, Any]


class ProgressOut(BaseModel):
    """``GET /analyses/{id}/progress``: events after a ``seq`` cursor (the polling fallback).

    ``events`` are the same wire objects the SSE stream sends in ``data``; ``last_seq`` is the
    cursor to pass as ``after`` next; ``terminal`` means nothing will ever follow.
    """

    model_config = ConfigDict(extra="forbid")

    events: list[dict[str, Any]]
    last_seq: int
    status: str | None
    terminal: bool


class PresetOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    preset_id: str
    name: str
    params: dict[str, float]
    description: str


class ScenarioConfirmed(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    validated_params: dict[str, Any]
    clamped: list[str]


class ScenarioCancelled(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    status: Literal["cancelled"]


class AnalysisScenarioCreate(BaseModel):
    """``POST /analyses/{id}/scenarios`` (api.md: ``text`` or ``params`` only)."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["text", "params"]
    text: str | None = Field(default=None, min_length=1, max_length=2000)
    params: dict[str, Any] | None = None

    @model_validator(mode="after")
    def _fields_match_mode(self) -> AnalysisScenarioCreate:
        required = "text" if self.mode == "text" else "params"
        supplied = {name for name in ("text", "params") if getattr(self, name) is not None}
        if supplied != {required}:
            raise ValueError(
                f"scenario mode '{self.mode}' requires exactly ['{required}']; "
                f"got {sorted(supplied)}"
            )
        return self


class ScenarioValidatedOut(BaseModel):
    """api.md: params scenario created (``201 {scenario_id, validated_params, clamped}``)."""

    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    validated_params: dict[str, Any]
    clamped: list[str]


class ScenarioTranslatedOut(BaseModel):
    """api.md: text scenario created, awaiting ``/confirm``."""

    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    translated_params: dict[str, Any]
    mapping_notes: list[str]
    status: Literal["awaiting_confirmation"]


class ScenarioHistoryItem(BaseModel):
    """One stored scenario of an analysis (``GET /analyses/{id}/scenarios``).

    Read from the ``scenarios`` table as stored. ``origin`` tells how it came to be:
    ``run`` (sent with the analysis request, or created by the run's confirmation pause)
    or ``standalone`` (added later through ``POST /analyses/{id}/scenarios``).
    ``status`` is the stored status: ``validated`` (ready for a stress test),
    ``awaiting_confirmation`` (an AI translation the user has not confirmed yet) or
    ``cancelled``. An ``ai`` scenario that is ``validated`` has been confirmed.
    ``params`` are the validated parameters, or for ``awaiting_confirmation`` the
    translated parameters to review before ``POST /scenarios/{id}/confirm``.
    """

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str | None
    type: Literal["preset", "form", "ai"]
    origin: Literal["run", "standalone"]
    status: Literal["validated", "awaiting_confirmation", "cancelled"]
    params: dict[str, Any]
    clamped: list[str]
    mapping_notes: list[str]
    source_text: str | None
    created_at: str
    updated_at: str


class ScenarioHistoryList(BaseModel):
    """Newest first (``{total, items}``, ``limit``/``offset`` as the other lists)."""

    model_config = ConfigDict(extra="forbid")

    total: int
    items: list[ScenarioHistoryItem]
