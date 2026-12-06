"""M8 P1 step 7: explanation layer builders (pure; no database, no LLM)."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from backend.agents.graph import build_orchestration_graph
from backend.agents.runner import run_graph_compact
from backend.agents.state import (
    CompositeResult,
    DimensionScore,
    GuardrailEvent,
    MLAnomaly,
    MLFindings,
    RiskState,
    RunConfig,
    SHAPDriver,
)
from backend.app.services.explanations import (
    DETAIL_MISSING_CAVEAT,
    DETERMINISTIC_CAVEAT,
    FEATURE_VALUES_CAVEAT,
    GENERATOR_VERSION,
    LAYER_ORDER,
    METHOD_NOT_RECORDED_CAVEAT,
    NO_DRIVERS_CAVEAT,
    deferred_layer,
    deterministic_layer,
    shap_layer,
)
from backend.data_engine.ingest.synthetic import SyntheticCompanyConfig, generate_company
from backend.ml_engine.contracts import ANOMALY_RISK_DISCLAIMER, CAUSALITY_DISCLAIMER
from backend.risk_engine.contracts import get_severity_label

TOL = 1e-9


def _run_state(**config: Any) -> RiskState:
    graph = build_orchestration_graph(
        lambda: generate_company(SyntheticCompanyConfig(seed=1001, periods=24))
    )
    outcome = run_graph_compact(
        graph,
        run_id=uuid4(),
        analysis_id=uuid4(),
        company_id=uuid4(),
        config=RunConfig(seed=1001, **config),
    )
    assert outcome.state is not None and outcome.state.composite is not None
    return outcome.state


def _state(**fields: Any) -> RiskState:
    return RiskState(
        run_id=uuid4(),
        analysis_id=uuid4(),
        company_id=uuid4(),
        config=fields.pop("config", RunConfig()),
        **fields,
    )


@pytest.fixture(scope="module")
def run_state() -> RiskState:
    return _run_state()


# --- L1 deterministic ---------------------------------------------------------------------


def test_deterministic_layer_is_the_exact_decomposition_of_the_stored_scores(
    run_state: RiskState,
) -> None:
    layer = deterministic_layer(run_state, registry_version="1.2.0", metric_detail=None)
    payload = layer.payload
    composite = run_state.composite
    assert composite is not None
    assert (layer.layer, payload["status"], payload["generator_version"]) == (
        "deterministic",
        "available",
        GENERATOR_VERSION,
    )
    assert payload["composite"]["score"] == composite.score
    assert payload["composite"]["severity"] == str(get_severity_label(composite.score))
    assert payload["registry_version"] == "1.2.0"
    assert abs(payload["additivity"]["residual"]) < TOL
    assert {d["dimension"] for d in payload["dimensions"]} == set(run_state.dimension_scores)
    contributions = [d["contribution"] for d in payload["dimensions"]]
    assert contributions == sorted(contributions, reverse=True)
    for dim in payload["dimensions"]:
        stored = run_state.dimension_scores[dim["dimension"]]
        assert dim["score"] == stored.score
        assert dim["contribution"] == composite.contributions[dim["dimension"]]
        assert dim["weight"] == composite.weights[dim["dimension"]]
        assert abs(dim["metric_sum_residual"]) < TOL
        assert abs(sum(m["contribution_to_composite"] for m in dim["metrics"])
                   - dim["contribution"]) < TOL
        for metric in dim["metrics"]:
            assert metric["contribution_to_dimension"] == stored.contributions[metric["formula_id"]]
            assert metric["score"] == stored.metric_scores.get(metric["formula_id"])
            assert metric["value"] is None  # no stored detail passed in
    assert payload["metric_detail_available"] is False
    assert layer.caveats == [DETERMINISTIC_CAVEAT, DETAIL_MISSING_CAVEAT]


def test_stored_metric_detail_is_attached_not_recomputed(run_state: RiskState) -> None:
    name, dim = next(iter(run_state.dimension_scores.items()))
    formula_id = next(iter(dim.contributions))
    detail = {name: {formula_id: {"formula_id": formula_id, "name": "N", "value": 1.25,
                                  "unit": "ratio", "status": "valid",
                                  "band_source": "anchors"}}}
    payload = deterministic_layer(run_state, registry_version=None, metric_detail=detail).payload
    metric = next(
        m
        for d in payload["dimensions"] if d["dimension"] == name
        for m in d["metrics"] if m["formula_id"] == formula_id
    )
    assert (metric["name"], metric["value"], metric["unit"], metric["band_source"]) == (
        "N",
        1.25,
        "ratio",
        "anchors",
    )
    assert payload["metric_detail_available"] is True


def test_custom_weights_keep_the_decomposition_exact() -> None:
    weights = {"financial_strength": 0.5, "liquidity": 0.3, "market": 0.0, "credit": 0.2,
               "operational": 0.0, "concentration": 0.0, "macro": 0.0}
    graph = build_orchestration_graph(
        lambda: generate_company(SyntheticCompanyConfig(seed=1002, periods=24)),
        custom_weights=weights,
        weights_version="weights:test",
    )
    state = run_graph_compact(
        graph, run_id=uuid4(), analysis_id=uuid4(), company_id=uuid4(),
        config=RunConfig(seed=1002),
    ).state
    assert state is not None
    payload = deterministic_layer(state, registry_version=None, metric_detail=None).payload
    assert payload["weights_version"] == "weights:test"
    assert abs(payload["additivity"]["residual"]) < TOL
    zero_weight = [d for d in payload["dimensions"] if d["weight"] == 0.0]
    assert zero_weight and all(d["contribution"] == 0.0 for d in zero_weight)


def test_missing_and_zero_score_dimensions_are_explicit() -> None:
    state = _state(
        composite=CompositeResult(
            score=30.0,
            weights={"liquidity": 0.5, "credit": 0.25, "macro": 0.25},
            contributions={"liquidity": 30.0, "credit": 0.0, "macro": 0.0},
        ),
        dimension_scores={
            "liquidity": DimensionScore(score=45.0, metric_scores={"a": 60.0, "b": 30.0},
                                        contributions={"a": 30.0, "b": 15.0}),
            "credit": DimensionScore(score=0.0, metric_scores={"c": 0.0},
                                     contributions={"c": 0.0}),
        },
    )
    layer = deterministic_layer(state, registry_version=None, metric_detail=None)
    payload = layer.payload
    assert payload["missing_dimensions"] == ["macro"]
    assert any("macro" in caveat for caveat in layer.caveats)
    by_name = {d["dimension"]: d for d in payload["dimensions"]}
    liquidity = by_name["liquidity"]
    assert liquidity["effective_weight"] == pytest.approx(30.0 / 45.0)
    assert [m["contribution_to_composite"] for m in liquidity["metrics"]] == pytest.approx(
        [20.0, 10.0]
    )
    assert by_name["credit"]["effective_weight"] is None  # 0/0 is not invented
    assert by_name["credit"]["metrics"][0]["contribution_to_composite"] == 0.0
    assert payload["additivity"]["residual"] == 0.0


def test_no_composite_means_an_unavailable_layer() -> None:
    layer = deterministic_layer(_state(), registry_version=None, metric_detail=None)
    assert layer.payload["status"] == "unavailable"
    assert layer.payload["reason"] == "the run produced no composite score"


# --- L2 shap ------------------------------------------------------------------------------


def _ml_state(ml: MLFindings | None, *events: GuardrailEvent, include_ml: bool = True) -> RiskState:
    return _state(config=RunConfig(include_ml=include_ml), ml=ml, guardrail_events=list(events))


def test_shap_layer_reports_the_stored_attributions_exactly() -> None:
    ml = MLFindings(
        anomalies=[
            MLAnomaly(period="2025-06-30", score=0.71, explainer="shap_permutation", top_drivers=[
                SHAPDriver(feature="dso_delta", value=-0.42),
                SHAPDriver(feature="gross_margin", value=0.05),
            ]),
            MLAnomaly(period="2024-12-31", score=0.66, top_drivers=[]),
        ]
    )
    imputed = GuardrailEvent(seq=1, rule="ml_anomaly", severity="info", action="imputed",
                             detail="2 of 24 period(s) have EBITDA <= 0")
    layer = shap_layer(_ml_state(ml, imputed))
    payload = layer.payload
    assert (payload["status"], payload["model"], payload["anomaly_count"]) == (
        "available",
        "isolation_forest",
        2,
    )
    assert [a["period"] for a in payload["anomalies"]] == ["2024-12-31", "2025-06-30"]
    drivers = payload["anomalies"][1]["drivers"]
    assert drivers == [
        {"rank": 1, "feature": "dso_delta", "attribution": -0.42, "direction": "pushes_anomalous"},
        {"rank": 2, "feature": "gross_margin", "attribution": 0.05, "direction": "pushes_normal"},
    ]
    assert layer.caveats[:3] == [
        CAUSALITY_DISCLAIMER,
        ANOMALY_RISK_DISCLAIMER,
        FEATURE_VALUES_CAVEAT,
    ]
    assert NO_DRIVERS_CAVEAT in layer.caveats  # the second period has none
    assert METHOD_NOT_RECORDED_CAVEAT not in layer.caveats
    assert "2 of 24 period(s) have EBITDA <= 0" in layer.caveats


def test_shap_layer_with_no_flagged_period_is_available_and_empty() -> None:
    payload = shap_layer(_ml_state(MLFindings(anomalies=[]))).payload
    assert (payload["status"], payload["anomaly_count"], payload["anomalies"]) == (
        "available",
        0,
        [],
    )


def test_shap_layer_unavailable_when_ml_not_requested() -> None:
    layer = shap_layer(_ml_state(None, include_ml=False))
    assert layer.payload["status"] == "unavailable"
    assert "include_ml=false" in layer.payload["reason"]


def test_shap_layer_unavailable_with_the_ml_node_reason_when_skipped() -> None:
    skipped = GuardrailEvent(seq=4, rule="ml_anomaly", severity="degrade", action="skipped",
                             detail="anomaly detection skipped: 3 complete feature row(s)")
    payload = shap_layer(_ml_state(None, skipped)).payload
    assert payload == {
        "status": "unavailable",
        "generator_version": GENERATOR_VERSION,
        "reason": "anomaly detection skipped: 3 complete feature row(s)",
    }


def test_shap_layer_matches_a_real_run_with_ml() -> None:
    state = _run_state(include_ml=True)
    payload = shap_layer(state).payload
    if state.ml is None:  # pragma: no cover - this synthetic company has enough history
        pytest.fail("expected ML findings for a 24-period company")
    assert payload["anomaly_count"] == len(state.ml.anomalies)
    stored = {a.period: a for a in state.ml.anomalies}
    for anomaly in payload["anomalies"]:
        assert anomaly["score"] == stored[anomaly["period"]].score
        assert [(d["feature"], d["attribution"]) for d in anomaly["drivers"]] == [
            (d.feature, d.value) for d in stored[anomaly["period"]].top_drivers
        ]


# --- deferred layers ----------------------------------------------------------------------


@pytest.mark.parametrize("name", ["counterfactual", "narrative"])
def test_deferred_layers_are_explicitly_unavailable(name: str) -> None:
    layer = deferred_layer(name)
    assert layer.layer == name and layer.payload["status"] == "unavailable"
    assert "deferred in M8 P1" in layer.payload["reason"]
    assert LAYER_ORDER == ("deterministic", "shap", "counterfactual", "narrative")
