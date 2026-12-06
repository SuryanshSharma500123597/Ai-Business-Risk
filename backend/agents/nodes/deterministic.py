"""Deterministic M1b nodes: the frozen validate -> aggregate -> finalize path.

Every node is engine-backed and synchronous: validation and the coverage gate
come from ``backend.data_engine.validate.schema_checks``; quantitative scoring
comes from ``backend.risk_engine``. No LLM calls, no persistence, no
scenario/stress logic (those belong to later, separately gated milestones).

Nodes close over their injected dependencies at graph-build time because the
24-field ``RiskState`` intentionally carries no raw-dataset channel — this
mirrors the frozen topology, where ``validate_data`` is the entry point that
fills ``data`` for every downstream node. The canonical fixture seam is the
``dataset_factory`` (M1b tests inject the seed-1001 fixture and a
low-coverage fixture; a later milestone wires real ingestion).

Failure semantics (Revision 7): the coverage gate raises the existing
``AppError``; the ``validate_data`` node converts that expected failure into
the frozen terminal ``failed`` status with the coverage evidence recorded in
``data`` — never a fabricated composite. ``errors``/``guardrail_events`` stay
system-managed (nodes cannot write them).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from backend.agents.graph_state import GraphState
from backend.agents.state import (
    CompositeResult,
    DimensionCoverage,
    DimensionScore,
    MissingIndicator,
    ValidatedData,
)
from backend.core.errors import AppError, ErrorCode
from backend.data_engine.contracts import CompanyDataset
from backend.data_engine.validate.schema_checks import (
    enforce_coverage_gate,
    validate_dataset,
)
from backend.risk_engine.contracts import DimensionResult, MetricStatus, SensitivityResult
from backend.risk_engine.engine import QuantitativeRiskEngine
from backend.risk_engine.score_range import (
    Part,
    PossibleRange,
    composite_range,
    dimension_range,
)

#: Supplies the canonical ``CompanyDataset`` for one graph run.
DatasetFactory = Callable[[], CompanyDataset]


def make_validate_data_node(
    dataset_factory: DatasetFactory,
) -> Callable[[GraphState], dict[str, Any]]:
    """Build the ``validate_data`` node (owner of ``data``; may set ``failed``)."""

    def validate_data(state: GraphState) -> dict[str, Any]:
        del state  # input comes from the injected factory in M1b
        dataset = dataset_factory()
        report = validate_dataset(dataset)
        latest_source = dataset.periods[-1].source if dataset.periods else ""
        validated = ValidatedData(
            required_pct=report.required_pct,
            optional_pct=report.optional_pct,
            blocked=report.blocked,
            source=latest_source,
            license="",
            currency=str(dataset.profile.currency),
            financials=dataset.model_dump(mode="json"),
        )
        try:
            enforce_coverage_gate(report)
        except AppError:
            # Frozen gate behavior: fail fast with the existing `failed`
            # status. The typed error is not re-raised (that would abort the
            # linear graph); `data.blocked` + the coverage numbers carry the
            # structured evidence, and `errors` stays system-managed.
            return {"data": validated, "status": "failed"}
        return {"data": validated}

    return validate_data


#: Read from market or economic series the application does not connect, not from company input,
#: so their absence is not reported as missing company data.
_SERIES_METRICS = frozenset({"inflation_passthrough", "rate_environment"})


def _coverage(dimension: DimensionResult) -> DimensionCoverage:
    def left_out(status: MetricStatus) -> list[MissingIndicator]:
        return [
            MissingIndicator(formula_id=m.metric_id, name=m.name, reason=m.message or "")
            for m in dimension.metrics
            if m.status is status and m.metric_id not in _SERIES_METRICS
        ]

    return DimensionCoverage(
        scored=dimension.available_count,
        total=dimension.total_count,
        insufficient_history=left_out(MetricStatus.INSUFFICIENT_HISTORY),
        missing_input=left_out(MetricStatus.MISSING_INPUT),
    )


def run_ranges(
    composite: CompositeResult | None, dimension_scores: Mapping[str, DimensionScore]
) -> tuple[PossibleRange | None, dict[str, PossibleRange]]:
    """Possible ranges of a run's composite and dimensions (registry 3.0.0 runs and later).

    ``(None, {})`` for a run whose coverage was not fully recorded: its completeness is unknown,
    so nothing is claimed about it either way.
    """
    if composite is None or composite.coverage is None:
        return None, {}
    if any(c.missing_input is None for c in composite.coverage.values()):
        return None, {}
    parts: dict[str, Part] = {}
    for name, cover in composite.coverage.items():
        dimension = dimension_scores.get(name)
        left_out = len(cover.insufficient_history) + len(cover.missing_input or [])
        parts[name] = (None if dimension is None else dimension.score, cover.scored, left_out)
    ranges = {name: found for name, part in parts.items() if (found := dimension_range(part))}
    return composite_range(parts, composite.weights), ranges


def _map_dimension_result(dimension: DimensionResult) -> DimensionScore:
    """Map one engine ``DimensionResult`` onto the state ``DimensionScore``.

    ``metric_scores`` carries only metrics the engine actually scored (an
    unscored metric stays absent — never fabricated); metric contributions are
    the engine's exact ``contribution_to_dimension`` values.
    """
    score = dimension.score
    if score is None:
        raise AppError(
            ErrorCode.RUN_STATE_INVALID,
            f"dimension '{dimension.dimension_id}' has no score; refusing to fabricate",
        )
    return DimensionScore(
        score=score,
        metric_scores={
            metric.metric_id: metric.score
            for metric in dimension.metrics
            if metric.score is not None
        },
        contributions={
            metric.metric_id: metric.contribution_to_dimension for metric in dimension.metrics
        },
    )


def _sensitivity_summary(sensitivity: SensitivityResult) -> dict[str, float]:
    """Map the engine sensitivity result onto the state summary fields.

    The frozen state type is ``dict[str, float]``: an undefined rank-stability
    measure is an **omitted key** (never a placeholder value). The scenario counts
    are always present; their presence marks the contribution-based method (D1).
    """
    summary: dict[str, float] = {
        "score_range": sensitivity.score_range,
        "scenarios_evaluated": float(sensitivity.scenarios_evaluated),
        "scenarios_excluded": float(sensitivity.scenarios_excluded),
    }
    measures = {
        "rank_spearman_mean": sensitivity.rank_spearman_mean,
        "rank_spearman_min": sensitivity.rank_spearman_min,
        "top_driver_consistency": sensitivity.top_driver_consistency,
        "severity_band_consistency": sensitivity.severity_band_consistency,
    }
    summary.update({key: value for key, value in measures.items() if value is not None})
    if sensitivity.baseline_score is not None:
        summary["baseline_score"] = sensitivity.baseline_score
    if sensitivity.min_score is not None:
        summary["min_score"] = sensitivity.min_score
    if sensitivity.max_score is not None:
        summary["max_score"] = sensitivity.max_score
    return summary


def make_aggregator_node(
    engine: QuantitativeRiskEngine,
    custom_weights: dict[str, float] | None = None,
    weights_version: str | None = None,
) -> Callable[[GraphState], dict[str, Any]]:
    """Build the ``aggregator`` node (owner of ``dimension_scores``/``composite``).

    Reads only committed state (the frozen aggregator contract): the canonical
    dataset payload stored by ``validate_data`` under ``data.financials``.
    When validation failed, the node performs no computation — the linear
    topology runs every node, but a failed run never gains a fabricated score.

    ``custom_weights`` (dimension -> weight, Σ=1) are passed to the engine's
    composite; ``weights_version`` then labels them in ``composite``
    (default: the registry version, i.e. the registry's default weights).
    """

    def aggregator(state: GraphState) -> dict[str, Any]:
        data = state.get("data")
        if state.get("status") == "failed" or data is None or data.blocked:
            return {}
        dataset = CompanyDataset.model_validate(data.financials)
        report = engine.evaluate_company(dataset, custom_weights=custom_weights)
        engine_composite = report.composite
        if engine_composite.score is None:
            raise AppError(
                ErrorCode.RUN_STATE_INVALID,
                "risk engine produced no composite score; refusing to fabricate",
            )
        dimension_scores = {
            key: _map_dimension_result(dimension)
            for key, dimension in engine_composite.dimensions.items()
            if dimension.score is not None
        }
        composite = CompositeResult(
            score=engine_composite.score,
            weights={key: dim.weight for key, dim in engine_composite.dimensions.items()},
            weights_version=weights_version or engine_composite.registry_version,
            contributions={
                key: dim.contribution for key, dim in engine_composite.dimensions.items()
            },
            sensitivity_summary=_sensitivity_summary(report.sensitivity),
            coverage={
                key: _coverage(dimension) for key, dimension in engine_composite.dimensions.items()
            },
        )
        return {"dimension_scores": dimension_scores, "composite": composite}

    return aggregator


def finalize(state: GraphState) -> dict[str, Any]:
    """Terminal node: set ``completed`` unless the run already reached a terminal
    non-success status (``failed``, or ``needs_review`` set by the numeric
    verifier), which is preserved."""
    if state.get("status") in ("failed", "needs_review"):
        return {}
    return {"status": "completed"}
