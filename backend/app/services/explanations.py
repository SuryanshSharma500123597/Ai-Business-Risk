"""Layered explanations of a finished analysis (M8 P1 step 7; master spec §22).

Layers (frozen order) and what this step does with them:

- ``deterministic`` (L1, implemented): the exact additive decomposition of the
  composite score. Built from the run's stored ``composite`` and
  ``dimension_scores`` (composite = sum of dimension contributions; dimension
  score = sum of metric contributions), plus the stored ``risk_assessments``
  detail for metric values, units, statuses and band sources when available.
- ``shap`` (L2, implemented): the anomaly model's per-period driver attributions
  exactly as the run stored them in ``ml``, or an explicit ``unavailable`` layer
  saying why there are none (ML not requested, or skipped by the ML node).
- ``counterfactual`` (L3) and ``narrative`` (L4): deferred in M8 P1 (approved
  scope). Always listed as ``unavailable``; never stored.

Nothing is recomputed, estimated or produced by an LLM: every number comes from
the stored run. Persistence: ``write_explanations`` adds the implemented layers
once, in the transaction that saves the run's terminal status. ``GET`` never
writes; an analysis finished before this step gets its layers derived on read,
with a caveat saying so.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.agents.nodes.deterministic import run_ranges
from backend.agents.state import GuardrailEvent, RiskState
from backend.database.models import Analysis, Explanation, RiskAssessment
from backend.ml_engine.contracts import (
    ANOMALY_RISK_DISCLAIMER,
    CAUSALITY_DISCLAIMER,
    FALLBACK_METHOD,
    SHAP_METHOD,
    driver_direction,
)
from backend.risk_engine.contracts import get_severity_label

logger = logging.getLogger(__name__)

GENERATOR_VERSION = "explanations/1.0"
LAYER_ORDER: tuple[str, ...] = ("deterministic", "shap", "counterfactual", "narrative")
IMPLEMENTED_LAYERS: tuple[str, ...] = ("deterministic", "shap")
#: Analysis statuses whose run produced final results.
EXPLAINABLE_STATUSES: tuple[str, ...] = ("completed", "needs_review")

DETERMINISTIC_CAVEAT = (
    "Contributions are exact under the frozen additive aggregation: they show how the "
    "scoring model weighs each dimension and metric, not the business cause of the risk."
)
DETAIL_MISSING_CAVEAT = (
    "Metric values, units, statuses and band sources are unavailable: the run's risk "
    "detail was not stored (see /risks detail_available). Scores and contributions are "
    "complete."
)
FEATURE_VALUES_CAVEAT = (
    "Feature values are not stored with the attributions, and no second method was run to "
    "cross-check them."
)
SHAP_APPROXIMATE_CAVEAT = (
    "shap_permutation values are an approximate, seeded sampling estimate of Shapley values."
)
FALLBACK_CAVEAT = (
    "permutation_importance is the fallback: it measures the size of a feature's effect, "
    "so no direction is available."
)
METHOD_NOT_RECORDED_CAVEAT = (
    "The attribution method was not recorded for some periods (analyses stored before "
    "2026-12-03), so their direction is not available."
)
NO_DRIVERS_CAVEAT = "An explanation is unavailable for some flagged periods."
DERIVED_ON_READ_CAVEAT = (
    "Derived on request from the stored run state: this analysis finished before "
    "explanations were stored."
)
DEFERRED_REASONS: dict[str, str] = {
    "counterfactual": (
        "Scenario counterfactual (L3) explanations are deferred in M8 P1; stress-test "
        "results are available from /stress-tests and the analysis report, and what-if "
        "comparisons from /counterfactuals."
    ),
    "narrative": (
        "Agent narrative (L4) explanations are deferred in M8 P1. A separate on-demand "
        "explanation, not stored as a layer, is available from /ai-explanation."
    ),
}


@dataclass(frozen=True)
class ExplanationLayer:
    layer: str
    payload: dict[str, Any]
    caveats: list[str] = field(default_factory=list)


# --- L1: deterministic contributions --------------------------------------------------------


def _metric_detail(rows: Iterable[RiskAssessment]) -> dict[str, dict[str, dict[str, Any]]]:
    """Stored per-metric detail: dimension -> formula_id -> detail dict."""
    detail: dict[str, dict[str, dict[str, Any]]] = {}
    for row in rows:
        metrics = (row.metric_scores or {}).get("metrics") or []
        detail[row.dimension] = {
            str(m["formula_id"]): m for m in metrics if isinstance(m, dict) and "formula_id" in m
        }
    return detail


def deterministic_layer(
    state: RiskState,
    *,
    registry_version: str | None,
    metric_detail: Mapping[str, Mapping[str, Mapping[str, Any]]] | None,
) -> ExplanationLayer:
    """L1 from the run's stored composite and dimension scores (no recomputation)."""
    composite = state.composite
    if composite is None:
        return _unavailable("deterministic", "the run produced no composite score")
    detail_available = bool(metric_detail)
    dimensions: list[dict[str, Any]] = []
    for name, dim in state.dimension_scores.items():
        contribution = float(composite.contributions.get(name, 0.0))
        # C_d = w'_d * S_d (exact), so the effective weight is C_d / S_d.
        scale = contribution / dim.score if dim.score else 0.0
        stored = (metric_detail or {}).get(name, {})
        metrics: list[dict[str, Any]] = []
        for formula_id, to_dimension in dim.contributions.items():
            info = stored.get(formula_id, {})
            metrics.append(
                {
                    "formula_id": formula_id,
                    "name": info.get("name"),
                    "score": dim.metric_scores.get(formula_id),
                    "contribution_to_dimension": to_dimension,
                    "contribution_to_composite": to_dimension * scale,
                    "value": info.get("value"),
                    "unit": info.get("unit"),
                    "status": info.get("status"),
                    "band_source": info.get("band_source"),
                }
            )
        metrics.sort(key=lambda m: (-m["contribution_to_composite"], m["formula_id"]))
        dimensions.append(
            {
                "dimension": name,
                "score": dim.score,
                "weight": composite.weights.get(name),
                "effective_weight": scale if dim.score else None,
                "contribution": contribution,
                "share_of_composite": contribution / composite.score if composite.score else None,
                "metric_sum_residual": dim.score - sum(dim.contributions.values()),
                "metrics": metrics,
            }
        )
    dimensions.sort(key=lambda d: (-d["contribution"], d["dimension"]))
    total = sum(d["contribution"] for d in dimensions)
    missing = sorted(set(composite.weights) - set(state.dimension_scores))
    caveats = [DETERMINISTIC_CAVEAT]
    if missing:
        caveats.append(
            f"Dimensions without a score are excluded ({', '.join(missing)}); the composite "
            "renormalizes the weights over the scored dimensions."
        )
    if not detail_available:
        caveats.append(DETAIL_MISSING_CAVEAT)
    found, _ = run_ranges(composite, state.dimension_scores)
    severity = (
        None
        if found is not None and not found.category_determined
        else get_severity_label(composite.score)
    )
    if found is not None and found.indicators_left_out:
        caveats.append(
            f"Incomplete data: {found.indicators_left_out} indicator(s) were left out. The "
            f"composite could lie between {found.low:.1f} and {found.high:.1f}."
        )
    return ExplanationLayer(
        "deterministic",
        {
            "status": "available",
            "generator_version": GENERATOR_VERSION,
            "method": "exact additive decomposition: composite = sum of dimension "
            "contributions; dimension score = sum of metric contributions",
            "registry_version": registry_version,
            "weights_version": composite.weights_version,
            "composite": {
                "score": composite.score,
                "severity": str(severity) if severity is not None else None,
                "possible_range": None if found is None else found.as_dict(),
            },
            "dimensions": dimensions,
            "missing_dimensions": missing,
            "additivity": {
                "sum_of_dimension_contributions": total,
                "composite": composite.score,
                "residual": composite.score - total,
            },
            "metric_detail_available": detail_available,
        },
        caveats,
    )


# --- L2: anomaly-model attribution ----------------------------------------------------------


def _ml_events(events: Iterable[GuardrailEvent]) -> list[GuardrailEvent]:
    return [e for e in events if e.rule == "ml_anomaly" and e.action != "executed"]


def shap_layer(state: RiskState) -> ExplanationLayer:
    """L2 from the run's stored ``ml`` findings, or why there are none."""
    events = _ml_events(state.guardrail_events)
    if not state.config.include_ml:
        return _unavailable(
            "shap", "anomaly detection was not requested for this analysis (include_ml=false)"
        )
    if state.ml is None:
        skipped = next((e for e in events if e.action in ("skipped", "failed")), None)
        reason = (
            str(skipped.detail)
            if skipped is not None
            else "the anomaly model produced no findings for this run"
        )
        return _unavailable("shap", reason)
    anomalies = [
        {
            "period": anomaly.period,
            "score": anomaly.score,
            "method": anomaly.explainer,
            "drivers": [
                {
                    "rank": rank,
                    "feature": driver.feature,
                    "attribution": driver.value,
                    "direction": driver_direction(anomaly.explainer, driver.value),
                }
                for rank, driver in enumerate(anomaly.top_drivers, start=1)
            ],
        }
        for anomaly in sorted(state.ml.anomalies, key=lambda a: a.period)
    ]
    caveats = [CAUSALITY_DISCLAIMER, ANOMALY_RISK_DISCLAIMER, FEATURE_VALUES_CAVEAT]
    flagged = state.ml.anomalies
    if any(a.explainer == SHAP_METHOD for a in flagged):
        caveats.append(SHAP_APPROXIMATE_CAVEAT)
    if any(a.explainer == FALLBACK_METHOD for a in flagged):
        caveats.append(FALLBACK_CAVEAT)
    if any(a.explainer is None and a.top_drivers for a in flagged):
        caveats.append(METHOD_NOT_RECORDED_CAVEAT)
    if any(not a.top_drivers for a in flagged):
        caveats.append(NO_DRIVERS_CAVEAT)
    noted = ("imputed", "partial", "explanation_failed")
    caveats.extend(str(e.detail) for e in events if e.action in noted)
    return ExplanationLayer(
        "shap",
        {
            "status": "available",
            "generator_version": GENERATOR_VERSION,
            "model": "isolation_forest",
            "attribution": "local attribution of the anomaly model's decision function per "
            "flagged period (top drivers by absolute attribution)",
            "anomaly_count": len(anomalies),
            "anomalies": anomalies,
        },
        caveats,
    )


# --- deferred and unavailable layers ------------------------------------------------------


def _unavailable(layer: str, reason: str) -> ExplanationLayer:
    return ExplanationLayer(
        layer,
        {"status": "unavailable", "generator_version": GENERATOR_VERSION, "reason": reason},
        [],
    )


def deferred_layer(layer: str) -> ExplanationLayer:
    return ExplanationLayer(
        layer,
        {
            "status": "unavailable",
            "generator_version": GENERATOR_VERSION,
            "reason": DEFERRED_REASONS[layer],
        },
        ["Not generated: this layer is outside the M8 P1 scope."],
    )


# --- build, write, read ---------------------------------------------------------------------


def build_layers(
    state: RiskState, *, registry_version: str | None, assessments: Iterable[RiskAssessment]
) -> list[ExplanationLayer]:
    """The implemented layers (L1, L2) of one finished run."""
    return [
        deterministic_layer(
            state,
            registry_version=registry_version,
            metric_detail=_metric_detail(assessments),
        ),
        shap_layer(state),
    ]


def _assessments(session: Session, analysis: Analysis) -> list[RiskAssessment]:
    return list(
        session.scalars(select(RiskAssessment).where(RiskAssessment.analysis_id == analysis.id))
    )


def write_explanations(session: Session, analysis: Analysis, state: RiskState) -> bool:
    """Add the implemented layers for a finished run (no commit).

    Called once, in the transaction that saves the run's terminal status, after the
    risk detail. Layers are built before anything is added, so a failure writes nothing:
    it is logged and ``GET`` derives the layers on read. The run's result is never
    affected.
    """
    try:
        layers = build_layers(
            state,
            registry_version=analysis.registry_version,
            assessments=_assessments(session, analysis),
        )
    except Exception:  # noqa: BLE001 - explanations are optional; the run's result stands
        logger.exception("analysis %s: building explanations failed; not stored", analysis.id)
        return False
    session.add_all(
        Explanation(
            analysis_id=analysis.id,
            layer=layer.layer,
            payload=layer.payload,
            caveats=list(layer.caveats),
        )
        for layer in layers
    )
    return True


def read_explanations(
    session: Session, analysis: Analysis, state: RiskState
) -> list[ExplanationLayer]:
    """All four layers in frozen order: stored ones, else derived on read; deferred ones."""
    rows = session.scalars(
        select(Explanation)
        .where(Explanation.analysis_id == analysis.id)
        .order_by(Explanation.created_at, Explanation.id)
    ).all()
    stored: dict[str, ExplanationLayer] = {}
    for row in rows:  # the latest row of a layer wins (only one is ever written)
        stored[row.layer] = ExplanationLayer(row.layer, dict(row.payload), list(row.caveats))
    if any(name not in stored for name in IMPLEMENTED_LAYERS):
        derived = build_layers(
            state,
            registry_version=analysis.registry_version,
            assessments=_assessments(session, analysis),
        )
        for layer in derived:
            if layer.layer not in stored:
                stored[layer.layer] = ExplanationLayer(
                    layer.layer, layer.payload, [*layer.caveats, DERIVED_ON_READ_CAVEAT]
                )
    return [stored.get(name) or deferred_layer(name) for name in LAYER_ORDER]
