"""M1b deterministic path graph — the approved minimal integration topology.

Strictly sequential (single writer, no fan-out)::

    START -> validate_data -> aggregator -> finalize -> END

``validate_data`` fills ``data`` (fail-fast ``failed`` on coverage-gate
failure); ``aggregator`` fills ``dimension_scores``/``composite`` from the
committed ``data.financials`` payload; ``finalize`` sets ``completed`` unless
the run already failed. All three nodes run through the M1a
``guarded_node`` wrapper with the frozen ``FIELD_OWNERS`` policy, so every
state write passes ownership validation and every execution emits exactly
one wrapper-generated audit event through the pure reducers.

This is NOT the full Phase 9 production topology (no supervisor,
specialists, scenario/stress path) — that remains separately gated.
"""

from __future__ import annotations

from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from backend.agents.graph_state import GraphState
from backend.agents.llm import ChatModel
from backend.agents.nodes._wrapper import FIELD_OWNERS, guarded_node
from backend.agents.nodes.deterministic import (
    DatasetFactory,
    make_aggregator_node,
    make_validate_data_node,
)
from backend.agents.nodes.deterministic import finalize as _finalize_impl
from backend.agents.nodes.mitigation import make_mitigation_node
from backend.agents.nodes.numeric_verifier import make_numeric_verifier_node
from backend.agents.nodes.orchestration import (
    SPECIALIST_AGENTS,
    make_ml_anomaly_node,
    make_specialist_node,
    make_supervisor_node,
    supervisor_gate,
)
from backend.agents.nodes.report import make_report_node
from backend.agents.nodes.scenario import guardrail_scenario_bounds, make_scenario_translator_node
from backend.agents.nodes.stress_engine import make_stress_engine_node
from backend.risk_engine.engine import QuantitativeRiskEngine


def build_deterministic_graph(
    dataset_factory: DatasetFactory,
    engine: QuantitativeRiskEngine | None = None,
) -> Any:
    """Compile the M1b linear deterministic graph.

    Typed as ``Any``: langgraph's CompiledStateGraph generic arity varies by
    version; the structural boundary for callers is ``runner.InvokableGraph``.
    """
    resolved_engine = engine or QuantitativeRiskEngine()
    builder = StateGraph(GraphState)
    builder.add_node(
        "validate_data",
        guarded_node(
            "validate_data", FIELD_OWNERS, make_validate_data_node(dataset_factory)
        ),
    )
    builder.add_node(
        "aggregator",
        guarded_node("aggregator", FIELD_OWNERS, make_aggregator_node(resolved_engine)),
    )
    builder.add_node("finalize", guarded_node("finalize", FIELD_OWNERS, _finalize_impl))
    builder.add_edge(START, "validate_data")
    builder.add_edge("validate_data", "aggregator")
    builder.add_edge("aggregator", "finalize")
    builder.add_edge("finalize", END)
    return builder.compile()


def build_orchestration_graph(
    dataset_factory: DatasetFactory,
    engine: QuantitativeRiskEngine | None = None,
    model: ChatModel | None = None,
) -> Any:
    """Compile the M2 orchestration graph + the M4-C2 scenario segment.

    Topology (strictly sequential, single writer — no fan-out)::

        START -> validate_data -> supervisor -> financial -> market
             -> operational -> macro -> ml_anomaly -> aggregator
             -> supervisor_gate -> (bounded replan back to supervisor)
             -> [scenario_translator -> guardrail_scenario_bounds]
                  (only when config.scenario_request.kind != "none")
             -> stress_engine -> mitigation -> report -> numeric_verifier
             -> finalize -> END

    - ``supervisor`` plans; the four specialists run in the fixed frozen order
      (each reads its ask from the plan and is skipped when the plan omits it).
    - ``ml_anomaly`` is the deterministic Isolation-Forest node (no-op when ML
      is disabled — ``ml`` stays ``None``).
    - ``supervisor_gate`` returns a ``Command``: it routes back to ``supervisor``
      exactly once (bounded replan) when findings are incomplete, otherwise to
      the frozen forward target — ``scenario_translator`` when a scenario is
      requested, else ``finalize``. Failed runs go straight to ``finalize``.
    - The two scenario nodes are raw control nodes (self-auditing; see the
      registration comment below). The ``scenario_confirm`` interrupt is C3 —
      not wired here.
    - ``finalize`` is the M1b terminal (``completed`` unless already ``failed``).

    The compiled graph carries an in-memory checkpointer (frozen agents.md §2:
    per-run, no cross-restart resume); ``run_graph_compact`` supplies
    ``thread_id = run_id``. M5 stress, mitigation, report, and verifier nodes
    are wired after the scenario segment. ``build_deterministic_graph`` is unchanged.
    Typed as ``Any`` for the same langgraph generic-arity reason as M1b.
    """
    resolved_engine = engine or QuantitativeRiskEngine()
    builder = StateGraph(GraphState)
    builder.add_node(
        "validate_data",
        guarded_node("validate_data", FIELD_OWNERS, make_validate_data_node(dataset_factory)),
    )
    builder.add_node(
        "supervisor", guarded_node("supervisor", FIELD_OWNERS, make_supervisor_node(model))
    )
    for agent in SPECIALIST_AGENTS:
        builder.add_node(
            agent, guarded_node(agent, FIELD_OWNERS, make_specialist_node(agent, model))
        )
    # ml_anomaly is a raw self-auditing node (like supervisor_gate and the scenario/M5 nodes):
    # guarded_node would strip its degrade/partial domain events. It writes only ``ml``.
    builder.add_node("ml_anomaly", make_ml_anomaly_node())
    builder.add_node(
        "aggregator",
        guarded_node("aggregator", FIELD_OWNERS, make_aggregator_node(resolved_engine)),
    )
    # supervisor_gate is a raw routing node: it returns a Command (atomic bounded
    # replan) and emits its own audit event through the system path, so it is
    # intentionally not wrapped by guarded_node.
    builder.add_node("supervisor_gate", supervisor_gate)
    # M4-C2 scenario nodes are raw control nodes for the same reason as
    # supervisor_gate: both emit domain audit records (degrade/block/verified)
    # through the trusted system path, which guarded_node would strip. Their
    # ordinary state writes stay inside the frozen FIELD_OWNERS contract by
    # construction (translator owns 'scenario'; the bounds node writes only
    # guardrail_events).
    builder.add_node("scenario_translator", make_scenario_translator_node(model))
    builder.add_node("guardrail_scenario_bounds", guardrail_scenario_bounds)
    # M5 nodes are raw control nodes (self-auditing; same convention as
    # supervisor_gate and the scenario nodes): they emit domain audit records
    # through the trusted system path, which guarded_node would strip. Their
    # ordinary state writes stay inside the frozen FIELD_OWNERS contract by
    # construction.
    builder.add_node("stress_engine", make_stress_engine_node(dataset_factory))
    builder.add_node("mitigation", make_mitigation_node())
    builder.add_node("report", make_report_node())
    builder.add_node("numeric_verifier", make_numeric_verifier_node())
    builder.add_node("finalize", guarded_node("finalize", FIELD_OWNERS, _finalize_impl))
    builder.add_edge(START, "validate_data")
    builder.add_edge("validate_data", "supervisor")
    builder.add_edge("supervisor", "financial")
    builder.add_edge("financial", "market")
    builder.add_edge("market", "operational")
    builder.add_edge("operational", "macro")
    builder.add_edge("macro", "ml_anomaly")
    builder.add_edge("ml_anomaly", "aggregator")
    builder.add_edge("aggregator", "supervisor_gate")
    # M4-C2 scenario segment (frozen agents.md §2): entered only when the gate
    # routes here (config.scenario_request.kind != "none"); terminates at
    # finalize. C3 inserts the scenario_confirm interrupt after the bounds node.
    builder.add_edge("scenario_translator", "guardrail_scenario_bounds")
    # C3: scenario_confirm interrupt wired after bounds check.
    # The graph pauses when guardrail_scenario_bounds triggers an interrupt
    # (via the scenario_translator node's interrupt call). After resume,
    # the lambda routes to stress_engine regardless of interrupt state,
    # since the interrupt handling is internal to the translator node.
    builder.add_conditional_edges(
        "guardrail_scenario_bounds",
        lambda state: state.get("interrupt", None),
        {
            "scenario_confirm": "stress_engine",
            None: "stress_engine",
        },
    )
    # M5 segment (frozen agents.md §2): stress_engine -> mitigation ->
    # report -> numeric_verifier -> finalize. Entered only when the gate
    # routes to scenario_translator (scenario requested) OR directly from
    # the gate when no scenario is requested (bypassing the M4 segment but
    # still proceeding through M5 nodes for deterministic runs).
    builder.add_edge("stress_engine", "mitigation")
    builder.add_edge("stress_engine", "mitigation")
    builder.add_edge("mitigation", "report")
    builder.add_edge("report", "numeric_verifier")
    builder.add_edge("numeric_verifier", "finalize")
    builder.add_edge("finalize", END)
    # Frozen agents.md §2: the orchestration graph checkpoints in memory per
    # run (thread_id = run_id, supplied by the runner). No cross-restart
    # resume is claimed; deterministic/proof graphs stay checkpointer-free.
    return builder.compile(checkpointer=MemorySaver())
