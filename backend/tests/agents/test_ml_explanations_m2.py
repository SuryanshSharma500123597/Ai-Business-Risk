"""Stage 3 M2: attributions are checked against the model, and only SHAP has a direction."""

from __future__ import annotations

from typing import Any

import pytest
import shap

from backend.agents.nodes import orchestration
from backend.agents.state import MLAnomaly, MLFindings, RunConfig
from backend.app.services.explanations import (
    FALLBACK_CAVEAT,
    METHOD_NOT_RECORDED_CAVEAT,
    SHAP_APPROXIMATE_CAVEAT,
    shap_layer,
)
from backend.ml_engine import explain
from backend.ml_engine.features import build_feature_frame
from backend.ml_engine.models import fit_isolation_forest
from backend.tests.agents.test_ml_anomaly_node import _dataset, _state
from backend.tests.unit.test_explanations import _state as _risk_state


def _scored() -> tuple[Any, Any, list[str]]:
    """The same fitted model and rows the node uses, with each row's period label."""
    periods = _dataset().periods
    built = build_feature_frame(periods)
    frame, _ = orchestration._impute_undefined_leverage(built, periods)
    labels = sorted(str(p.period_end) for p in periods)
    kept = list(frame.dropna().index)
    return (
        fit_isolation_forest(frame),
        frame.dropna().reset_index(drop=True),
        [labels[i] for i in kept],
    )


def _findings() -> MLFindings:
    return orchestration.make_ml_anomaly_node()(_state(_dataset()))["ml"]


def _layer(findings: MLFindings) -> Any:
    return shap_layer(_risk_state(config=RunConfig(include_ml=True), ml=findings))


def test_shap_values_add_up_to_the_model_output_for_the_flagged_row() -> None:
    fitted, scored, labels = _scored()
    decisions = fitted.decision_values(scored)
    findings = _findings()
    assert findings.anomalies
    for anomaly in findings.anomalies:
        row = labels.index(anomaly.period)
        attribution = explain.attribute_row(fitted, scored, row)
        assert attribution.explainer == "shap_permutation"
        assert attribution.base_value + sum(attribution.values) == pytest.approx(
            decisions[row], abs=1e-6
        )


def test_each_flagged_period_carries_the_drivers_of_its_own_row() -> None:
    fitted, scored, labels = _scored()
    for anomaly in _findings().anomalies:
        row = labels.index(anomaly.period)
        expected = explain.explain_flagged_period(fitted, scored, row, top_k=5)
        assert [(d.feature, d.value) for d in anomaly.top_drivers] == [
            (d.feature, d.attribution) for d in expected.drivers
        ]
        assert anomaly.explainer == "shap_permutation"
        assert anomaly.explainer_version == shap.__version__


def test_the_shap_explainer_is_the_permutation_explainer(monkeypatch: pytest.MonkeyPatch) -> None:
    built: list[str] = []
    real = shap.Explainer

    def spy(*args: Any, **kwargs: Any) -> Any:
        explainer = real(*args, **kwargs)
        built.append(type(explainer).__name__)
        return explainer

    monkeypatch.setattr(shap, "Explainer", spy)
    fitted, scored, _ = _scored()
    assert explain.attribute_row(fitted, scored, 0).explainer == "shap_permutation"
    assert built == ["PermutationExplainer"]


def test_the_fallback_never_reports_a_direction(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(explain, "_shap_row", lambda *a, **k: None)
    fitted, scored, _ = _scored()
    direct = explain.explain_flagged_period(fitted, scored, 0, top_k=5)
    assert {d.direction for d in direct.drivers} == {"not_available"}

    findings = _findings()
    assert {a.explainer for a in findings.anomalies} == {"permutation_importance"}
    assert {a.explainer_version for a in findings.anomalies} == {"permutation-builtin"}
    layer = _layer(findings)
    shown = layer.payload["anomalies"]
    assert {a["method"] for a in shown} == {"permutation_importance"}
    assert {d["direction"] for a in shown for d in a["drivers"]} == {"not_available"}
    assert FALLBACK_CAVEAT in layer.caveats
    assert SHAP_APPROXIMATE_CAVEAT not in layer.caveats


def test_analyses_stored_without_a_method_load_and_show_no_direction() -> None:
    old = MLAnomaly.model_validate(
        {
            "period": "2025-06-30",
            "score": 0.7,
            "top_drivers": [{"feature": "gross_margin", "value": -0.2}],
        }
    )
    assert (old.explainer, old.explainer_version) == (None, None)
    layer = _layer(MLFindings(anomalies=[old]))
    assert layer.payload["anomalies"][0]["method"] is None
    assert layer.payload["anomalies"][0]["drivers"][0]["direction"] == "not_available"
    assert METHOD_NOT_RECORDED_CAVEAT in layer.caveats
