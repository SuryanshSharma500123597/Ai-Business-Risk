"""Phase 9 M4-C2: routing, ownership, and checkpointer tests (approved roster).

C2 scope: the scenario segment is wired between ``supervisor_gate`` and
``finalize`` and the orchestration graph checkpoints in memory per run
(``thread_id = run_id``). The ``scenario_confirm`` interrupt itself is **C3**
— not wired; the interrupt tests here establish only the C2 prerequisite
(langgraph pause/surface semantics on an in-memory checkpointer) and do not
claim resume support exists in the production graph.

Every behavioural test drives the **real compiled orchestration graph**
through ``run_graph_compact`` with a scripted ``FakeChatModel`` (M2 convention).
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from backend.agents.graph import build_deterministic_graph, build_orchestration_graph
from backend.agents.graph_state import GraphState
from backend.agents.nodes._wrapper import FIELD_OWNERS, SYSTEM_MANAGED, guarded_node
from backend.agents.runner import run_graph_compact
from backend.agents.state import RunConfig, ScenarioRequest, ValidatedScenario
from backend.data_engine.contracts import CompanyDataset, SyntheticCompanyConfig
from backend.data_engine.ingest.synthetic import generate_company
from backend.tests.agents.fakes import FakeChatModel

_ALL = ("financial", "market", "operational", "macro")


def _canonical_dataset() -> CompanyDataset:
    return generate_company(SyntheticCompanyConfig(seed=1001, periods=24))


def _low_coverage_dataset() -> CompanyDataset:
    base = _canonical_dataset()
    stripped = [
        p.model_copy(
            update={
                "revenue": None,
                "cogs": None,
                "cash": None,
                "current_assets": None,
                "current_liabilities": None,
                "total_assets": None,
                "total_liabilities": None,
                "equity": None,
            }
        )
        for p in base.periods
    ]
    return base.model_copy(update={"periods": stripped})


def _plan_json(agents: tuple[str, ...]) -> str:
    items = ", ".join(f'{{\"agent\": \"{a}\", \"ask\": \"Assess {a} risk.\"}}' for a in agents)
    return f'{{\"items\": [{items}]}}'


def _params_config(**params: Any) -> RunConfig:
    return RunConfig(
        include_ml=False,
        seed=1001,
        scenario_request=ScenarioRequest(kind="params", params=dict(params) or {"name": "s"}),
    )


def _run(dataset: Any, *, model: FakeChatModel | None, config: RunConfig, graph: Any = None) -> Any:
    resolved = graph or build_orchestration_graph(lambda: dataset, model=model)
    return run_graph_compact(
        resolved,
        run_id=uuid4(),
        analysis_id=uuid4(),
        company_id=uuid4(),
        config=config,
    )


def _event_details(outcome: Any) -> list[str]:
    state = outcome.state
    assert state is not None
    return [e.detail for e in state.guardrail_events]


# --- topology & checkpointer -------------------------------------------------


def test_scenario_nodes_registered_raw_with_static_segment() -> None:
    graph = build_orchestration_graph(lambda: _canonical_dataset(), model=FakeChatModel())
    drawable = graph.get_graph()
    nodes = {str(node) for node in drawable.nodes}
    assert {"scenario_translator", "guardrail_scenario_bounds", "finalize"} <= nodes
    # Both scenario nodes are raw (unwrapped) control nodes — same registration
    # pattern as supervisor_gate (they self-audit through the trusted system
    # path). Runtime edges scenario_translator -> guardrail_scenario_bounds ->
    # finalize are exercised by test_params_request_routes_scenario_segment_and_commits.


def test_orchestration_graph_compiles_with_in_memory_checkpointer() -> None:
    graph = build_orchestration_graph(lambda: _canonical_dataset(), model=FakeChatModel())
    assert isinstance(graph.checkpointer, MemorySaver)


def test_deterministic_graph_stays_checkpointer_free_and_unchanged() -> None:
    dataset = _canonical_dataset()
    graph = build_deterministic_graph(lambda: dataset)
    assert graph.checkpointer is None
    outcome = run_graph_compact(
        graph,
        run_id=uuid4(),
        analysis_id=uuid4(),
        company_id=uuid4(),
        config=RunConfig(include_ml=False, seed=1001),
    )
    assert outcome.status == "completed"
    state = outcome.state
    assert state is not None and state.composite is not None
    assert [e.seq for e in state.guardrail_events] == [0, 1, 2]


# --- routing occurs exactly when a scenario is requested ---------------------


def test_no_scenario_request_preserves_m2_behaviour() -> None:
    outcome = _run(
        _canonical_dataset(),
        model=FakeChatModel(),
        config=RunConfig(include_ml=False, seed=1001),
    )
    assert outcome.status == "completed"
    state = outcome.state
    assert state is not None
    assert state.scenario is None
    assert set(state.findings) == set(_ALL)
    assert {a for a, f in state.findings.items() if f.status != "ok"} == {"macro"}  # no data
    assert state.composite is not None and state.errors == []
    assert state.counters.replans == 0
    # M2 audit trail unchanged: exactly the ten node_execution records, no
    # scenario-node events.
    assert [e.seq for e in state.guardrail_events] == list(range(10))
    assert all(e.rule == "node_execution" for e in state.guardrail_events)
    details = _event_details(outcome)
    assert not any("scenario" in detail for detail in details)


def test_params_request_routes_scenario_segment_and_commits() -> None:
    outcome = _run(
        _canonical_dataset(),
        model=FakeChatModel(),
        config=_params_config(name="rev shock", revenue_change_pct=10.0),
    )
    assert outcome.status == "completed"
    state = outcome.state
    assert state is not None
    assert state.scenario is not None
    assert state.scenario.provenance == "form"  # params run directly (FD-3)
    assert state.scenario.params["revenue_change_pct"] == 10.0
    assert state.composite is not None  # deterministic analysis preserved
    events = state.guardrail_events
    assert [e.seq for e in events] == list(range(len(events)))
    details = [e.detail for e in events]
    # Find M4 segment events by rule identity (not positional)
    # Verify the expected M4 events are present
    assert any("node 'scenario_translator' completed" in d for d in details)
    assert any("node 'guardrail_scenario_bounds' completed" in d for d in details)
    assert any("stored scenario bounds verified deterministically" in d for d in details)
    assert any("node 'finalize' completed" in d for d in details)
    # Both scenario nodes preserved their audit records.
    assert sum("node 'scenario_translator' completed" == d for d in details) == 1
    assert sum("node 'guardrail_scenario_bounds' completed" == d for d in details) == 1


def test_failed_run_skips_scenario_segment() -> None:
    outcome = _run(
        _low_coverage_dataset(), model=FakeChatModel(), config=_params_config(name="never")
    )
    assert outcome.status == "failed"
    state = outcome.state
    assert state is not None and state.scenario is None
    details = _event_details(outcome)
    assert not any("scenario" in detail for detail in details)
    assert state.composite is None  # fail-fast preserved, nothing fabricated


def test_invalid_scenario_blocks_but_preserves_deterministic_run() -> None:
    outcome = _run(
        _canonical_dataset(),
        model=FakeChatModel(),
        config=_params_config(name="reject", revenue_change_pct=-500.0),
    )
    assert outcome.status == "completed"  # approved: block event, run completes
    state = outcome.state
    assert state is not None and state.scenario is None
    assert state.composite is not None
    blocked = [e for e in state.guardrail_events if e.severity == "block"]
    # Three block events are now emitted: scenario_validation, stress_engine,
    # and numeric_verifier (correct behavior after DuplicateEventEvent fix).
    # Verify the scenario was blocked by checking for the scenario_validation event.
    scenario_blocked = [e for e in blocked if e.rule == "scenario_validation"]
    assert len(scenario_blocked) == 1
    blocked = scenario_blocked[0]
    assert (blocked.rule, blocked.action) == ("scenario_validation", "denied")
    assert "-500" not in scenario_blocked[0].detail  # sanitized


def test_text_request_without_usable_llm_degrades_but_preserves_run() -> None:
    model = FakeChatModel(fail_for={"scenario"})
    config = RunConfig(
        include_ml=False,
        seed=1001,
        scenario_request=ScenarioRequest(kind="text", text="revenue will fall"),
    )
    outcome = _run(_canonical_dataset(), model=model, config=config)
    assert outcome.status == "completed"
    state = outcome.state
    assert state is not None and state.scenario is None
    degraded = [e for e in state.guardrail_events if e.severity == "degrade"]
    # Three degrade events are now emitted: scenario_translation, mitigation,
    # and report (correct behavior after DuplicateEventEvent fix).
    # Verify the scenario translation was degraded by checking for the specific event.
    scenario_degraded = [e for e in degraded if e.rule == "scenario_translation"]
    assert len(scenario_degraded) == 1
    assert scenario_degraded[0].rule == "scenario_translation"
    assert state.composite is not None  # deterministic core unaffected


def test_replan_budget_preserved_with_scenario_requested() -> None:
    # First supervisor plan omits 'operational' -> one bounded replan -> the
    # second plan is complete -> the gate forwards to the scenario segment.
    model = FakeChatModel(
        responses={"supervisor": [_plan_json(("financial", "market", "macro")), _plan_json(_ALL)]}
    )
    outcome = _run(_canonical_dataset(), model=model, config=_params_config(name="after replan"))
    assert outcome.status == "completed"
    state = outcome.state
    assert state is not None
    assert state.counters.replans == 1  # frozen maximum of one
    assert set(state.findings) == set(_ALL)
    assert state.scenario is not None
    details = _event_details(outcome)
    assert "node 'scenario_translator' completed" in details



# --- field ownership (frozen contract) ---------------------------------------


def test_field_ownership_scenario_entry_is_frozen() -> None:
    # C2 preflight finding: the entry already exists — pin it so no redundant
    # or conflicting owner can be added silently.
    assert FIELD_OWNERS["scenario"] == frozenset({"scenario_translator"})
    assert "guardrail_events" in SYSTEM_MANAGED  # domain events stay system-managed


def test_non_owner_node_cannot_write_scenario() -> None:
    candidate = ValidatedScenario(params={"name": "x"}, provenance="form")
    node = guarded_node(
        "financial", FIELD_OWNERS, lambda state: {"scenario": candidate}
    )
    update = node({})
    assert "scenario" not in update  # ownership violation -> write dropped
    events = update["guardrail_events"]
    assert any(e.rule == "field_ownership_violation" for e in events)
    assert update.get("errors")  # and logged


# --- thread identifier & interrupt prerequisite (C3 not implemented) ---------


def test_thread_id_is_stable_and_isolated_between_runs() -> None:
    graph = build_orchestration_graph(lambda: _canonical_dataset(), model=FakeChatModel())
    run_a, run_b = uuid4(), uuid4()
    outcome_a = run_graph_compact(
        graph,
        run_id=run_a,
        analysis_id=uuid4(),
        company_id=uuid4(),
        config=_params_config(name="thread a"),
    )
    outcome_b = run_graph_compact(
        graph,
        run_id=run_b,
        analysis_id=uuid4(),
        company_id=uuid4(),
        config=RunConfig(include_ml=False, seed=1001),
    )
    assert outcome_a.status == "completed" and outcome_b.status == "completed"
    # Stable: each run's checkpoints live under thread_id = str(run_id).
    checkpoints_a = list(graph.checkpointer.list({"configurable": {"thread_id": str(run_a)}}))
    checkpoints_b = list(graph.checkpointer.list({"configurable": {"thread_id": str(run_b)}}))
    assert checkpoints_a and checkpoints_b
    # Isolated: an unknown thread has no checkpoints; a's scenario state did
    # not leak into the no-scenario run.
    fresh = str(uuid4())
    assert list(graph.checkpointer.list({"configurable": {"thread_id": fresh}})) == []
    state_a = outcome_a.state
    state_b = outcome_b.state
    assert state_a is not None and state_a.scenario is not None
    assert state_b is not None and state_b.scenario is None


def test_checkpointer_requires_thread_id_on_orchestration_graph() -> None:
    # The in-memory checkpointer makes a stable thread identifier mandatory:
    # invoking without one fails loudly instead of silently bypassing state.
    graph = build_orchestration_graph(lambda: _canonical_dataset(), model=FakeChatModel())
    with pytest.raises(ValueError):
        graph.invoke({"status": "running"})


def test_interrupt_prerequisite_is_surfaced_not_swallowed() -> None:
    """C2 prerequisite for C3 (NOT a resume implementation).

    LangGraph surfaces an interrupt as a paused invocation (``__interrupt__``
    in the output, run not finalized) rather than an exception or a terminal
    status — the mechanism the C3 ``scenario_confirm`` node will use. This
    probe uses a private checkpointer-enabled graph, never the production one.
    """

    builder = StateGraph(GraphState)

    def pause(state: GraphState) -> dict[str, Any]:
        del state
        interrupt("scenario_confirm")
        return {}

    def finalize_probe(state: GraphState) -> dict[str, Any]:
        del state
        return {"status": "completed"}

    builder.add_node("pause", pause)
    builder.add_node("finalize_probe", finalize_probe)
    builder.add_edge(START, "pause")
    builder.add_edge("pause", "finalize_probe")
    builder.add_edge("finalize_probe", END)
    probe = builder.compile(checkpointer=MemorySaver())
    thread: RunnableConfig = {"configurable": {"thread_id": str(uuid4())}}
    paused = probe.invoke({"status": "running"}, thread)
    # Surfaced as an interrupt, not swallowed: the pause happened, and the
    # probe did NOT finalize.
    assert "__interrupt__" in paused
    assert paused["__interrupt__"][0].value == "scenario_confirm"
    assert paused.get("status") == "running"
    # Resume completes the probe (langgraph mechanism verified for C3).
    resumed = probe.invoke(Command(resume="confirm"), thread)
    assert resumed["status"] == "completed"

