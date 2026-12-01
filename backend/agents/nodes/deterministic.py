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

from collections.abc import Callable
from typing import Any

from backend.agents.graph_state import GraphState
from backend.agents.state import CompositeResult, DimensionScore, ValidatedData
from backend.core.errors import AppError, ErrorCode
from backend.data_engine.contracts import CompanyDataset
from backend.data_engine.validate.schema_checks import (
    enforce_coverage_gate,
    validate_dataset,
)
from backend.risk_engine.contracts import DimensionResult, SensitivityResult
from backend.risk_engine.engine import QuantitativeRiskEngine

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
