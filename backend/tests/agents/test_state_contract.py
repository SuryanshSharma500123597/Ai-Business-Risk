"""M1a state/ownership/reducer contract tests — the approved 9-test roster.

Wrapper-level and reducer-level proofs only; graph/invocation-level behavior
lives separately in ``test_m1a_proof_graph.py``.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from backend.agents.graph_state import GraphState, append_errors, append_guardrail_events
from backend.agents.nodes._wrapper import FIELD_OWNERS, guarded_node
from backend.agents.runner import DuplicateEventError, StaleSnapshotError
from backend.agents.state import (
    CompositeResult,
    DimensionScore,
    GuardrailEvent,
    RiskState,
    RunConfig,
    RunCounters,
    RunError,
    ValidatedData,
)
from backend.core.errors import ErrorCode

# Literal transcription of docs/01_architecture/agents.md §1 table order —
# deliberately independent from state.py so the test pins the contract itself.
FROZEN_FIELDS = (
    "run_id",
    "analysis_id",
    "company_id",
    "config",
    "data",
    "ratios",
    "dimension_scores",
    "composite",
    "ml",
    "findings",
    "macro",
    "scenario",
    "sim_baseline",
    "sim_stressed",
    "stress_comparison",
    "mitigations",
    "report",
    "verification",
    "plan",
    "next_agent",
    "guardrail_events",
    "counters",
    "errors",
    "status",
)


def _graph_state() -> GraphState:
    return {
        "run_id": uuid4(),
        "analysis_id": uuid4(),
        "company_id": uuid4(),
        "config": RunConfig(),
        "counters": RunCounters(),
        "guardrail_events": [],
        "errors": [],
        "status": "running",
    }


def _event(seq: int) -> GuardrailEvent:
    return GuardrailEvent(
        seq=seq, rule="node_execution", severity="info", action="executed", detail=f"e{seq}"
    )


def test_field_inventory_matches_frozen_24() -> None:
    assert len(FROZEN_FIELDS) == 24
    assert tuple(RiskState.model_fields) == FROZEN_FIELDS


def test_json_round_trip() -> None:
    state = RiskState(
        run_id=uuid4(),
        analysis_id=uuid4(),
        company_id=uuid4(),
        config=RunConfig(include_ml=True, seed=7),
        dimension_scores={"fin": DimensionScore(score=55.5, metric_scores={"m": 1.0})},
        counters=RunCounters(llm_calls=1, tool_calls=2),
        guardrail_events=[_event(0)],
        errors=[RunError(code=ErrorCode.RUN_STATE_INVALID, message="sample")],
        next_agent="financial",
        status="completed",
    )
    restored = RiskState.model_validate_json(state.model_dump_json())
    assert restored == state
    assert restored.model_dump() == state.model_dump()
    assert restored.status == "completed"
    assert restored.run_id == state.run_id


def test_partial_update_does_not_clobber() -> None:
    state = _graph_state()
    before = dict(state)
    dimension_scores = {"fin": DimensionScore(score=2.0)}
    wrapped = guarded_node(
        "aggregator", FIELD_OWNERS, lambda _s: {"dimension_scores": dimension_scores}
    )
    update = wrapped(state)
    # Only the written field plus wrapper system records appear; everything
    # else stays untouched (absent keys leave other channels alone).
    assert update["dimension_scores"] == dimension_scores
    for untouched in ("composite", "run_id", "analysis_id", "config", "status", "counters", "data"):
        assert untouched not in update
    assert "errors" not in update  # no violations occurred
    # the wrapper never mutates the state dict it received:
    assert state == before


def test_owner_write_accepted() -> None:
    composite = CompositeResult(score=42.0, weights_version="w1")
    wrapped = guarded_node("aggregator", FIELD_OWNERS, lambda _s: {"composite": composite})
    update = wrapped(_graph_state())
    assert update["composite"] == composite
    assert "errors" not in update
    events = update["guardrail_events"]
    assert len(events) == 1
    assert (events[0].seq, events[0].rule) == (0, "node_execution")
    assert events[0].severity == "info"


def test_cross_owner_write_dropped_and_logged() -> None:
    data = ValidatedData(required_pct=91.0, optional_pct=88.0, currency="INR")
    composite = CompositeResult(score=7.0)
    wrapped = guarded_node(
        "validate_data",
        FIELD_OWNERS,
        lambda _s: {"composite": composite, "data": data},
    )
    update = wrapped(_graph_state())
    # authorized field passes; cross-owner field is dropped and logged:
    assert update["data"] == data
    assert "composite" not in update
    events = update["guardrail_events"]
    assert [e.rule for e in events] == ["node_execution", "field_ownership_violation"]
    violation = events[1]
    assert violation.severity == "block"
    assert violation.action == "denied"
    assert "composite" in violation.detail
    errors = update["errors"]
    assert len(errors) == 1
    assert errors[0].code == ErrorCode.RUN_STATE_INVALID
    assert errors[0].detail is not None
    assert "composite" in errors[0].detail


def test_run_identifiers_immutable() -> None:
    new_run_id = uuid4()
    config = RunConfig(include_ml=True)
    wrapped = guarded_node(
        "aggregator",
        FIELD_OWNERS,
        lambda _s: {"run_id": new_run_id, "config": config},
    )
    update = wrapped(_graph_state())
    assert "run_id" not in update
    assert "config" not in update
    rules = [e.rule for e in update["guardrail_events"]]
    assert rules == ["node_execution", "immutable_field_write", "immutable_field_write"]
    assert len(update["errors"]) == 2


def test_forged_guardrail_events_update_rejected() -> None:
    forged = [
        GuardrailEvent(
            seq=999, rule="forged_rule", severity="info", action="forged", detail="forged payload"
        )
    ]
    wrapped = guarded_node("financial", FIELD_OWNERS, lambda _s: {"guardrail_events": forged})
    update = wrapped(_graph_state())
    events = update["guardrail_events"]
    # wrapper-generated records only: lifecycle + system_field_write violation
    assert [e.rule for e in events] == ["node_execution", "system_field_write"]
    assert [e.seq for e in events] == [0, 1]
    details = " | ".join(e.detail for e in events)
    assert "forged payload" not in details
    errors = update["errors"]
    assert len(errors) == 1
    assert errors[0].code == ErrorCode.RUN_STATE_INVALID
    assert errors[0].detail is not None
    assert "guardrail_events" in errors[0].detail


def test_forged_errors_update_rejected() -> None:
    forged = [RunError(code="FORGED_CODE", message="forged message")]
    wrapped = guarded_node("financial", FIELD_OWNERS, lambda _s: {"errors": forged})
    update = wrapped(_graph_state())
    errors = update["errors"]
    # wrapper-generated system errors only — the forged payload never lands:
    assert len(errors) >= 1
    assert all(e.code == ErrorCode.RUN_STATE_INVALID for e in errors)
    assert all(e.code != "FORGED_CODE" for e in errors)
    assert all(e.message != "forged message" for e in errors)
    rules = [e.rule for e in update["guardrail_events"]]
    assert rules == ["node_execution", "system_field_write"]


def test_reducer_rejects_stale_snapshot_and_duplicate_ids() -> None:
    stored = [_event(0)]
    # stale snapshot: batch allocated against a different base (view ahead)
    with pytest.raises(StaleSnapshotError):
        append_guardrail_events(stored, [_event(99)])
    # duplicate against the stored range: seq 0 collides with a stored record
    with pytest.raises(DuplicateEventError):
        append_guardrail_events(stored, [_event(0)])
    # duplicate within the batch:
    with pytest.raises(DuplicateEventError):
        append_guardrail_events(stored, [_event(1), _event(1)])
    # every rejection left the stored list untouched (no partial append):
    assert [e.seq for e in stored] == [0]
    # success returns a NEW list; neither input mutates:
    merged = append_guardrail_events(stored, [_event(1)])
    assert [e.seq for e in merged] == [0, 1]
    assert [e.seq for e in stored] == [0]
    assert merged is not stored
    # errors reducer purity (plain append; RunError carries no seq/ID):
    errors_in = [RunError(code="A", message="first")]
    merged_errors = append_errors(errors_in, [RunError(code="B", message="second")])
    assert [e.code for e in merged_errors] == ["A", "B"]
    assert [e.code for e in errors_in] == ["A"]
    assert merged_errors is not errors_in
