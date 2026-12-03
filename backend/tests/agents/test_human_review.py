"""Stage 4B, guardrail 11: human-review triggers evaluated by the orchestration graph's finalize.

Pure-function tests pin the trigger definitions; node tests pin status and event handling; graph
tests drive the real compiled orchestration graph (both the scenario and the no-scenario path).
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from backend.agents.graph import build_orchestration_graph
from backend.agents.nodes import human_review
from backend.agents.nodes.human_review import (
    AGENT_DISAGREEMENT_NOTE,
    COMPOSITE_REVIEW_THRESHOLD,
    EVENT_COUNT_REVIEW_THRESHOLD,
    TRIGGER_COMPOSITE,
    TRIGGER_COVERAGE,
    TRIGGER_EVENTS,
    applicable_events,
    evaluate_human_review,
    make_finalize_node,
)
from backend.agents.runner import run_graph_compact
from backend.agents.state import (
    CompositeResult,
    GuardrailEvent,
    RunConfig,
    ScenarioRequest,
    ValidatedData,
)
from backend.data_engine.contracts import COVERAGE_GATE_PCT, CompanyDataset, SyntheticCompanyConfig
from backend.data_engine.ingest.synthetic import generate_company
from backend.tests.agents.fakes import FakeChatModel


def _event(seq: int, rule: str = "x", severity: str = "degrade", action: str = "a") -> Any:
    return GuardrailEvent(seq=seq, rule=rule, severity=severity, action=action, detail="d")


def _lifecycle(seq: int) -> Any:
    return _event(seq, "node_execution", "info", "executed")


def _state(**fields: Any) -> Any:
    return dict(fields)


# --- thresholds -----------------------------------------------------------------------------


def test_spec_thresholds_are_the_frozen_values() -> None:
    assert COMPOSITE_REVIEW_THRESHOLD == 85.0
    assert EVENT_COUNT_REVIEW_THRESHOLD == 3
    assert COVERAGE_GATE_PCT == 70.0  # guardrail 11 reuses the data-coverage gate's figure


def test_composite_must_be_strictly_above_85() -> None:
    def codes(score: float) -> tuple[str, ...]:
        return evaluate_human_review(_state(composite=CompositeResult(score=score))).codes

    assert codes(85.0) == ()
    assert codes(84.99) == ()
    assert codes(85.01) == (TRIGGER_COMPOSITE,)
    assert codes(100.0) == (TRIGGER_COMPOSITE,)


def test_an_absent_composite_never_triggers() -> None:
    assert evaluate_human_review(_state()).codes == ()
    assert evaluate_human_review(_state(composite=None)).codes == ()


def test_three_or_more_applicable_events_trigger() -> None:
    two = [_event(0), _event(1, severity="block")]
    three = [*two, _event(2)]
    assert evaluate_human_review(_state(guardrail_events=two)).codes == ()
    decision = evaluate_human_review(_state(guardrail_events=three))
    assert decision.codes == (TRIGGER_EVENTS,) and decision.applicable_event_count == 3


def test_node_execution_lifecycle_events_are_never_counted() -> None:
    events = [_lifecycle(i) for i in range(30)] + [_event(30), _event(31)]
    decision = evaluate_human_review(_state(guardrail_events=events))
    assert decision.applicable_event_count == 2 and decision.codes == ()


def test_info_domain_events_are_not_violations() -> None:
    events = [_event(i, f"rule{i}", "info", "passed") for i in range(5)]
    assert evaluate_human_review(_state(guardrail_events=events)).applicable_event_count == 0


def test_a_review_event_is_never_counted_towards_itself() -> None:
    events = [_event(0), _event(1), _event(2, human_review.RULE, "degrade", "human_review")]
    assert evaluate_human_review(_state(guardrail_events=events)).applicable_event_count == 2


def test_block_and_degrade_both_count_and_a_seq_is_counted_once() -> None:
    events = [_event(0, severity="block"), _event(1), _event(1), _event(2, severity="block")]
    assert [e.seq for e in applicable_events(events)] == [0, 1, 2]  # duplicate seq 1 counted once


def test_coverage_below_the_gate_triggers_and_equal_does_not() -> None:
    def codes(pct: float) -> tuple[str, ...]:
        return evaluate_human_review(_state(data=ValidatedData(required_pct=pct))).codes

    assert codes(69.9) == (TRIGGER_COVERAGE,)
    assert codes(COVERAGE_GATE_PCT) == ()  # the gate passes at exactly 70
    assert codes(100.0) == ()


def test_all_triggers_are_reported_together_and_nothing_is_double_counted() -> None:
    state = _state(
        composite=CompositeResult(score=90.0),
        data=ValidatedData(required_pct=50.0),
        guardrail_events=[_event(0), _event(1), _event(2), _lifecycle(3)],
    )
    decision = evaluate_human_review(state)
    assert decision.codes == (TRIGGER_COMPOSITE, TRIGGER_EVENTS, TRIGGER_COVERAGE)
    assert decision.applicable_event_count == 3  # the coverage trigger is not also an "event"


def test_agent_disagreement_is_always_not_evaluable() -> None:
    decision = evaluate_human_review(_state())
    assert decision.agent_disagreement == "not_evaluable"
    assert not decision.required
    node = make_finalize_node()
    update = node(_state(composite=CompositeResult(score=99.0), guardrail_events=[]))
    review = [e for e in update["guardrail_events"] if e.rule == human_review.RULE]
    assert review and AGENT_DISAGREEMENT_NOTE in review[0].detail  # said every time, never computed


# --- the finalize node ---------------------------------------------------------------------


def test_finalize_without_a_trigger_completes_and_records_only_its_lifecycle() -> None:
    update = make_finalize_node()(_state(guardrail_events=[_lifecycle(0)], status="running"))
    assert update["status"] == "completed"
    assert [(e.seq, e.rule) for e in update["guardrail_events"]] == [(1, "node_execution")]


def test_finalize_with_a_trigger_sets_needs_review_and_explains_why() -> None:
    state = _state(
        composite=CompositeResult(score=91.2),
        guardrail_events=[_lifecycle(0)],
        status="running",
    )
    update = make_finalize_node()(state)
    assert update["status"] == "needs_review"
    lifecycle, review = update["guardrail_events"]
    assert (lifecycle.seq, lifecycle.rule) == (1, "node_execution")
    assert (review.seq, review.rule, review.action) == (2, "human_review", "human_review")
    assert review.severity == "degrade"
    assert TRIGGER_COMPOSITE in review.detail and "91.20" in review.detail


def test_finalize_keeps_a_failed_run_failed_but_still_records_the_review() -> None:
    state = _state(data=ValidatedData(required_pct=10.0), status="failed", guardrail_events=[])
    update = make_finalize_node()(state)
    assert "status" not in update  # failed is never overridden
    review = [e for e in update["guardrail_events"] if e.rule == "human_review"]
    assert len(review) == 1 and "already failed" in review[0].detail
    assert TRIGGER_COVERAGE in review[0].detail


def test_finalize_preserves_needs_review_from_the_verifier() -> None:
    update = make_finalize_node()(_state(status="needs_review", guardrail_events=[]))
    assert "status" not in update  # unchanged: stays needs_review
    assert [e.rule for e in update["guardrail_events"]] == ["node_execution"]


def test_finalize_events_continue_the_sequence_without_gaps() -> None:
    existing = [_lifecycle(i) for i in range(7)]
    update = make_finalize_node()(
        _state(composite=CompositeResult(score=99.0), guardrail_events=existing, status="running")
    )
    assert [e.seq for e in update["guardrail_events"]] == [7, 8]


# --- the real graph ---------------------------------------------------------------------------


def _dataset() -> CompanyDataset:
    return generate_company(SyntheticCompanyConfig(seed=1001, periods=24))


def _low_coverage_dataset() -> CompanyDataset:
    base = _dataset()
    blanked = {
        k: None
        for k in (
            "revenue",
            "cogs",
            "cash",
            "current_assets",
            "current_liabilities",
            "total_assets",
            "total_liabilities",
            "equity",
        )
    }
    return base.model_copy(update={"periods": [p.model_copy(update=blanked) for p in base.periods]})


def _run(dataset: CompanyDataset, config: RunConfig, model: Any = None) -> Any:
    graph = build_orchestration_graph(
        lambda: dataset, model=model if model is not None else FakeChatModel()
    )
    return run_graph_compact(
        graph, run_id=uuid4(), analysis_id=uuid4(), company_id=uuid4(), config=config
    )


def _reviews(outcome: Any) -> list[GuardrailEvent]:
    return [e for e in outcome.state.guardrail_events if e.rule == "human_review"]


def test_no_scenario_path_with_no_trigger_is_unchanged() -> None:
    outcome = _run(_dataset(), RunConfig(include_ml=False, seed=1001))
    assert outcome.status == "completed"
    assert _reviews(outcome) == []
    events = outcome.state.guardrail_events
    assert [e.seq for e in events] == list(range(len(events)))
    assert events[-1].detail == "node 'finalize' completed"  # finalize is still the last node


def test_no_scenario_path_evaluates_the_triggers_before_finalizing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Force the composite trigger on the no-scenario path by lowering the (tested) threshold: the
    # trigger code path and the status/event handling are the real ones.
    monkeypatch.setattr(human_review, "COMPOSITE_REVIEW_THRESHOLD", 0.0)
    outcome = _run(_dataset(), RunConfig(include_ml=False, seed=1001))
    assert outcome.state.scenario is None
    assert outcome.status == "needs_review"
    (review,) = _reviews(outcome)
    assert TRIGGER_COMPOSITE in review.detail and AGENT_DISAGREEMENT_NOTE in review.detail
    assert outcome.state.composite is not None  # scores untouched by the review


def test_scenario_path_evaluates_triggers_after_the_verifier(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(human_review, "COMPOSITE_REVIEW_THRESHOLD", 0.0)
    config = RunConfig(
        include_ml=False,
        seed=1001,
        scenario_request=ScenarioRequest(
            kind="params", params={"name": "shock", "revenue_change_pct": -10.0}
        ),
    )
    outcome = _run(_dataset(), config)
    assert outcome.status == "needs_review"
    assert outcome.state.scenario is not None
    rules = [e.rule for e in outcome.state.guardrail_events]
    assert rules.index("numeric_verifier") < rules.index("human_review")


def test_a_review_changes_neither_the_composite_nor_the_dimension_scores(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = RunConfig(include_ml=False, seed=1001)
    plain = _run(_dataset(), config)
    monkeypatch.setattr(human_review, "COMPOSITE_REVIEW_THRESHOLD", 0.0)
    flagged = _run(_dataset(), config)
    assert plain.status == "completed" and flagged.status == "needs_review"
    assert plain.state.composite == flagged.state.composite
    assert plain.state.dimension_scores == flagged.state.dimension_scores


def test_low_coverage_run_stays_failed_under_the_coverage_gate() -> None:
    outcome = _run(_low_coverage_dataset(), RunConfig(include_ml=False, seed=1001))
    assert outcome.status == "failed"  # the existing coverage gate decides; unchanged
    assert outcome.state.composite is None
    (review,) = _reviews(outcome)
    assert TRIGGER_COVERAGE in review.detail and "already failed" in review.detail


def test_a_denied_scenario_is_one_cause_not_four_events() -> None:
    config = RunConfig(
        include_ml=False,
        seed=1001,
        scenario_request=ScenarioRequest(
            kind="params", params={"name": "reject", "revenue_change_pct": -500.0}
        ),
    )
    outcome = _run(_dataset(), config)
    state = outcome.state
    assert state.scenario is None
    recorded = [
        e
        for e in state.guardrail_events
        if e.severity in ("degrade", "block") and e.rule != "node_execution"
    ]
    assert len(recorded) >= 3  # validation denied, stress skipped, mitigation skipped, report
    assert len(applicable_events(state.guardrail_events, scenario_committed=False)) == 1
    assert (
        outcome.status == "completed"
    )  # existing behaviour kept: a denied scenario is not a review
    assert _reviews(outcome) == []


def test_downstream_events_are_collapsed_only_while_no_scenario_is_committed() -> None:
    events = [
        _event(0, "scenario_validation", "block", "denied"),
        _event(1, "stress_engine", "block", "denied"),
        _event(2, "mitigation", "degrade", "skipped"),
        _event(3, "report", "degrade", "executed"),
    ]
    assert [e.rule for e in applicable_events(events, scenario_committed=False)] == [
        "scenario_validation"
    ]
    assert len(applicable_events(events, scenario_committed=True)) == 4
    # a committed scenario keeps every event, so four real events do trigger a review
    state = _state(guardrail_events=events, scenario=object())
    assert evaluate_human_review(state).codes == (TRIGGER_EVENTS,)
    assert evaluate_human_review(_state(guardrail_events=events)).codes == ()


def test_independent_events_still_trigger_without_a_scenario() -> None:
    events = [
        _event(0, "scenario_translation", "degrade", "degraded"),
        _event(1, "ml_anomaly", "degrade", "skipped"),
        _event(2, "supervisor_gate", "degrade", "fallback"),
        _event(3, "stress_engine", "block", "denied"),  # a consequence: not counted
    ]
    decision = evaluate_human_review(_state(guardrail_events=events))
    assert decision.applicable_event_count == 3 and decision.codes == (TRIGGER_EVENTS,)
