"""M1a LangGraph proof-graph invocation tests — the approved 4-test roster.

All four exercise the real compiled graph through ``run_graph_compact``.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from langgraph.graph import END, START, StateGraph

from backend.agents.graph_state import GraphState
from backend.agents.proof_graph import build_proof_graph
from backend.agents.runner import RunOutcome, run_graph_compact
from backend.agents.state import GuardrailEvent, RiskState, RunConfig, RunCounters
from backend.core.errors import ErrorCode

RUN_ID = uuid4()
ANALYSIS_ID = uuid4()
COMPANY_ID = uuid4()
CONFIG = RunConfig(include_ml=False, seed=1001)


def _stale_node(state: GraphState) -> dict[str, Any]:
    """Deterministic test seam: an unwrapped raw node (module-level, with a
    ``state``-named parameter, so its typed signature satisfies LangGraph's
    add_node protocol under mypy).

    It emits an audit batch computed against the wrong base, so the REAL
    reducer raises during REAL graph execution.
    """
    return {
        "guardrail_events": [
            GuardrailEvent(
                seq=99,
                rule="test_seam",
                severity="info",
                action="noop",
                detail="forced stale snapshot seam",
            )
        ]
    }


def _run(graph: Any) -> RunOutcome:
    return run_graph_compact(
        graph,
        run_id=RUN_ID,
        analysis_id=ANALYSIS_ID,
        company_id=COMPANY_ID,
        config=CONFIG,
    )


def test_proof_graph_compiles_and_invokes() -> None:
    graph = build_proof_graph()
    drawable = graph.get_graph()
    edges = {(edge.source, edge.target) for edge in drawable.edges}
    # strictly sequential: exactly START -> alpha -> bravo -> END (no fan-out)
    assert edges == {
        (START, "echo_alpha"),
        ("echo_alpha", "echo_bravo"),
        ("echo_bravo", END),
    }
    out_degree: dict[str, int] = {}
    for source, _target in edges:
        out_degree[source] = out_degree.get(source, 0) + 1
    assert max(out_degree.values()) <= 1
    outcome = _run(graph)
    assert outcome.status == "completed"
    assert outcome.error is None
    assert isinstance(outcome.state, RiskState)


def test_proof_graph_state_round_trips_through_runtime() -> None:
    outcome = _run(build_proof_graph())
    state = outcome.state
    assert state is not None
    # serialization round trip of the runtime-validated state — this is NOT
    # a checkpoint-resume test (durable resume remains deferred):
    restored = RiskState.model_validate_json(state.model_dump_json())
    assert restored == state
    # identifiers and config preserved through invocation:
    assert state.run_id == RUN_ID
    assert state.analysis_id == ANALYSIS_ID
    assert state.company_id == COMPANY_ID
    assert state.config == CONFIG
    # partial updates did not clobber unrelated fields:
    assert state.counters.tool_calls == 2
    assert state.status == "completed"
    assert state.data is None
    assert state.composite is None
    assert state.errors == []


def test_event_seq_ordered_and_ids_unique_in_sequential_run() -> None:
    outcome = _run(build_proof_graph())
    state = outcome.state
    assert state is not None
    events = state.guardrail_events
    # exactly one wrapper-generated event per node, in execution order:
    assert [e.seq for e in events] == [0, 1]
    assert [e.rule for e in events] == ["node_execution", "node_execution"]
    assert [e.detail for e in events] == [
        "node 'echo_alpha' completed",
        "node 'echo_bravo' completed",
    ]
    # derived event identities (run_id, seq) unique under sequential execution:
    event_ids = [f"{state.run_id}:{e.seq}" for e in events]
    assert len(set(event_ids)) == len(event_ids)
    # bravo's wrapper observed alpha's committed write (seq base 1 -> 2 events):
    assert state.counters.tool_calls == 2
    assert state.errors == []


def test_audit_integrity_failure_reaches_failed_status() -> None:
    # Deterministic seam (module-level ``_stale_node``): an unwrapped node
    # emits an audit batch computed against the wrong base. The REAL reducer
    # raises inside REAL graph execution and run_graph_compact's designated
    # catch path builds the outcome — no RunOutcome is constructed here, and
    # no reducer is tested in isolation. (Under the enforced sequential model
    # this is the only deterministic way to reach the path; it proves the
    # capture behavior, not concurrency safety.)
    builder = StateGraph(GraphState)
    builder.add_node("stale_writer", _stale_node)
    builder.add_edge(START, "stale_writer")
    builder.add_edge("stale_writer", END)
    outcome = _run(builder.compile())

    assert outcome.status == "failed"
    assert outcome.error == ErrorCode.GUARDRAIL_BLOCKED
    assert outcome.error_detail is not None
    assert "StaleSnapshotError" in outcome.error_detail
    # original identifiers preserved:
    assert outcome.run_id == RUN_ID
    assert outcome.analysis_id == ANALYSIS_ID
    assert outcome.company_id == COMPANY_ID
    # failure state is fresh and built OUTSIDE the graph (seq 0, single
    # element — nothing was merged into, or persisted by, the failed graph):
    failure = outcome.state
    assert failure is not None
    assert failure.status == "failed"
    assert [e.seq for e in failure.guardrail_events] == [0]
    record = failure.guardrail_events[0]
    assert (record.rule, record.severity, record.action) == (
        "audit_integrity",
        "block",
        "fail_run",
    )
    assert len(failure.errors) == 1
    assert failure.errors[0].code == ErrorCode.GUARDRAIL_BLOCKED
    # untrusted node payloads absent from the outcome:
    dump = failure.model_dump_json()
    assert "forced stale snapshot seam" not in dump
    assert "test_seam" not in dump
    assert failure.counters == RunCounters()
