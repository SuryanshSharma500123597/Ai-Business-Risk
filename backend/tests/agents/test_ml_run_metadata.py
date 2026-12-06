"""Stage 3 M1: the anomaly node records how it ran and never fails the analysis."""

from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

import pytest

from backend.agents.graph import build_orchestration_graph
from backend.agents.nodes import orchestration
from backend.agents.runner import resume_graph_compact, run_graph_compact
from backend.agents.state import MLFindings, RunConfig, ScenarioRequest
from backend.ml_engine.features import FEATURE_NAMES
from backend.tests.agents.test_ml_anomaly_node import _dataset, _state
from backend.tests.agents.test_scenario_confirm_resume import DriftingModel

SECRET = "value 987654.32 of a company"


def _run(dataset: Any = None) -> dict[str, Any]:
    return orchestration.make_ml_anomaly_node()(_state(dataset or _dataset()))


def _boom(*_: Any, **__: Any) -> Any:
    raise ValueError(SECRET)


def _graph_run(config: RunConfig, **build: Any) -> Any:
    graph = build_orchestration_graph(dataset_factory=_dataset, **build)
    ids = {"run_id": uuid4(), "analysis_id": uuid4(), "company_id": uuid4()}
    return graph, ids, run_graph_compact(graph, config=config, **ids)


def test_metadata_describes_the_run() -> None:
    findings = _run()["ml"]
    run = findings.run
    assert (run.model, run.model_version, run.feature_schema_version) == (
        "isolation_forest",
        "1.0.0",
        "1.0.0",
    )
    assert run.feature_count == len(FEATURE_NAMES) == 27
    assert (run.n_estimators, run.max_samples, run.max_features, run.random_state) == (
        200,
        "auto",
        1.0,
        42,
    )
    assert run.expected_anomaly_rate == orchestration.EXPECTED_ANOMALY_RATE
    assert run.periods_total == 24
    assert run.periods_scored + len(run.unscored_periods) == run.periods_total
    assert {u.reason for u in run.unscored_periods} == {"insufficient_history"}
    assert all(u.missing_features == [] for u in run.unscored_periods)
    assert run.imputed_periods == []
    assert len(run.input_fingerprint) == 64
    assert findings.anomalies
    assert not {a.period for a in findings.anomalies} & {u.period for u in run.unscored_periods}


def test_same_input_gives_identical_findings_and_fingerprint() -> None:
    first, second = _run()["ml"], _run()["ml"]
    assert first.model_dump() == second.model_dump()
    other = _run(_dataset(seed=1002))["ml"]
    assert other.run.input_fingerprint != first.run.input_fingerprint


def test_missing_ratio_periods_are_named_with_the_ratios() -> None:
    dataset = _dataset()
    periods = list(dataset.periods)
    periods[15] = periods[15].model_copy(
        update={"total_debt": None, "st_debt": None, "lt_debt": None}
    )
    run = _run(dataset.model_copy(update={"periods": periods}))["ml"].run
    missing = [u for u in run.unscored_periods if u.reason == "missing_ratio"]
    assert [u.period for u in missing] == [str(periods[15].period_end)]
    assert "debt_to_ebitda" in missing[0].missing_features


def test_imputed_periods_are_listed() -> None:
    dataset = _dataset()
    periods = list(dataset.periods)
    periods[20] = periods[20].model_copy(update={"ebitda": -1000.0})
    run = _run(dataset.model_copy(update={"periods": periods}))["ml"].run
    assert run.imputed_periods == [str(periods[20].period_end)]


@pytest.mark.parametrize("target", ["fit_isolation_forest", "build_feature_frame"])
def test_failure_degrades_without_leaking_the_message(
    monkeypatch: pytest.MonkeyPatch, target: str
) -> None:
    monkeypatch.setattr(orchestration, target, _boom)
    result = _run()
    assert "ml" not in result
    lifecycle, failed = result["guardrail_events"]
    assert (failed.rule, failed.severity, failed.action) == ("ml_anomaly", "degrade", "failed")
    assert "ValueError" in failed.detail
    assert SECRET not in json.dumps([e.model_dump() for e in result["guardrail_events"]])


def test_explanation_failure_keeps_the_flags(monkeypatch: pytest.MonkeyPatch) -> None:
    expected = _run()["ml"]
    monkeypatch.setattr(orchestration, "explain_flagged_period", _boom)
    result = _run()
    findings = result["ml"]
    assert [(a.period, a.score) for a in findings.anomalies] == [
        (a.period, a.score) for a in expected.anomalies
    ]
    assert all(a.top_drivers == [] for a in findings.anomalies)
    note = result["guardrail_events"][-1]
    assert (note.severity, note.action) == ("degrade", "explanation_failed")
    assert SECRET not in note.detail


def test_graph_completes_with_the_same_score_when_the_model_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = RunConfig(include_ml=True, seed=1001)
    _, _, healthy = _graph_run(config, model=None)
    monkeypatch.setattr(orchestration, "fit_isolation_forest", _boom)
    _, _, broken = _graph_run(config, model=None)
    assert broken.status == "completed" and broken.state is not None
    assert broken.state.ml is None
    assert broken.state.composite == healthy.state.composite
    events = broken.state.guardrail_events
    assert [e.action for e in events if e.rule == "ml_anomaly"] == ["failed"]
    assert [e.seq for e in events] == list(range(len(events)))


def test_paused_and_resumed_run_keeps_the_metadata() -> None:
    config = RunConfig(
        include_ml=True,
        seed=1001,
        scenario_request=ScenarioRequest(kind="text", text="revenue falls"),
    )
    graph, ids, paused = _graph_run(config, model=DriftingModel())
    assert paused.status == "awaiting_confirmation"
    assert paused.state is not None and paused.state.ml is not None
    before = paused.state.ml.run
    resumed = resume_graph_compact(graph, config=config, decision="cancel", **ids)
    assert resumed.status == "completed"
    assert resumed.state is not None and resumed.state.ml is not None
    assert before is not None and resumed.state.ml.run == before


def test_findings_stored_before_this_change_still_load() -> None:
    old = MLFindings.model_validate(
        {"anomalies": [{"period": "2025-06-30", "score": 0.7, "top_drivers": []}]}
    )
    assert old.run is None
