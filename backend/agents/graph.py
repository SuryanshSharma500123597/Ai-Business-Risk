"""Graph builders for Phase 9.

- ``build_deterministic_graph`` — the M1b minimal path, strictly sequential::

      START -> validate_data -> aggregator -> finalize -> END

  ``validate_data`` fills ``data`` (fail-fast ``failed`` on coverage-gate
  failure); ``aggregator`` fills ``dimension_scores``/``composite`` from the
  committed ``data.financials`` payload; ``finalize`` sets ``completed`` unless
  the run already ended ``failed``/``needs_review``. All three nodes run through
  the M1a ``guarded_node`` wrapper with the frozen ``FIELD_OWNERS`` policy.
- ``build_orchestration_graph`` — the M2-M5 orchestration topology (supervisor,
  specialists, ML, aggregator, gate, scenario segment and M5 stress/mitigation/
  report/verifier chain); see its docstring.
"""

from __future__ import annotations

from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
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
from backend.agents.nodes.human_review import make_finalize_node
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
from backend.agents.nodes.scenario import (
    guardrail_scenario_bounds,
    make_scenario_translator_node,
    route_after_bounds,
)
from backend.agents.nodes.stress_engine import make_stress_engine_node
from backend.observability.run_trace import RunRecorder, instrument_node
from backend.risk_engine.engine import QuantitativeRiskEngine

#: Identifies the orchestration topology recorded with each persisted run
#: (``analyses.graph_version`` / ``agent_runs.graph_version``).
GRAPH_VERSION = "phase9-m5+phaseD"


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
    *,
    custom_weights: dict[str, float] | None = None,
    weights_version: str | None = None,
    recorder: RunRecorder | None = None,
    agent_commentary: bool = True,
) -> Any:
    """Compile the M2 orchestration graph + the M4-C2 scenario segment.

    Topology (strictly sequential, single writer — no fan-out)::

        START -> validate_data -> supervisor -> financial -> market
             -> operational -> macro -> ml_anomaly -> aggregator
             -> supervisor_gate -+-> supervisor            (bounded replan, once)
                                 +-> finalize              (no scenario, or failed)
                                 +-> scenario_translator   (scenario requested)
                                       -> guardrail_scenario_bounds
                                       -+-> stress_engine -> mitigation -> report
                                        +-> report         (bounds ``block``)
                                       report -> numeric_verifier -> finalize -> END

    - ``supervisor`` plans; the four specialists run in the fixed frozen order
      (each reads its ask from the plan and is skipped when the plan omits it).
    - ``ml_anomaly`` is the deterministic Isolation-Forest node (no-op when ML
      is disabled — ``ml`` stays ``None``).
    - ``supervisor_gate`` returns a ``Command``: it routes back to ``supervisor``
      exactly once (bounded replan) when findings are incomplete, otherwise to
      the frozen forward target — ``scenario_translator`` when a scenario is
      requested, else ``finalize``. Failed runs go straight to ``finalize``, so
      a run without a scenario never executes the scenario or M5 nodes.
    - ``scenario_translator`` raises the ``scenario_confirm`` interrupt for an
      AI-origin (``text``) scenario before committing it; ``params`` scenarios
      never interrupt.
    - ``route_after_bounds`` enforces the bounds node's verdict: a ``block``
      skips ``stress_engine`` and ``mitigation``.
    - ``numeric_verifier`` sets ``needs_review`` when verification fails.
    - ``finalize`` is the M1b terminal (``completed`` unless the run already
      ended ``failed`` or ``needs_review``).

    The compiled graph carries an in-memory checkpointer (frozen agents.md §2:
    per-run, no cross-restart resume); ``run_graph_compact`` supplies
    ``thread_id = run_id``. ``custom_weights``/``weights_version`` select the
    composite weights (default: registry defaults). Typed as ``Any`` for the
    same langgraph generic-arity reason as M1b.

    ``recorder`` (M8 P1 step 6): when given, every node is wrapped by
    ``instrument_node`` so each execution is recorded as one step of that run
    (the run's chat model must be instrumented with the same recorder). Without
    it the graph is exactly as before.

    ``agent_commentary`` (default ``True``, the previous behaviour): when ``False`` the supervisor
    uses its deterministic default plan and the specialists record their engine evidence as a
    ``degraded`` finding without any LLM call. Only the scenario translator uses ``model`` then.
    The application turns it off unless ``LLM_AGENT_COMMENTARY`` is set (extra LLM calls).
    """
    resolved_engine = engine or QuantitativeRiskEngine()
    builder = StateGraph(GraphState)

    def traced(name: str, fn: Any) -> Any:
        return fn if recorder is None else instrument_node(name, fn, recorder)

    builder.add_node(
        "validate_data",
        traced(
            "validate_data",
            guarded_node(
                "validate_data", FIELD_OWNERS, make_validate_data_node(dataset_factory)
            ),
        ),
    )
    supervisor_node = make_supervisor_node(model if agent_commentary else None)
    builder.add_node(
        "supervisor",
        traced("supervisor", guarded_node("supervisor", FIELD_OWNERS, supervisor_node)),
    )
    for agent in SPECIALIST_AGENTS:
        specialist_node = make_specialist_node(
            agent, model, commentary=agent_commentary, engine=resolved_engine
        )
        builder.add_node(
            agent, traced(agent, guarded_node(agent, FIELD_OWNERS, specialist_node))
        )
    # ml_anomaly is a raw self-auditing node (like supervisor_gate and the scenario/M5 nodes):
    # guarded_node would strip its degrade/partial domain events. It writes only ``ml``.
    builder.add_node("ml_anomaly", traced("ml_anomaly", make_ml_anomaly_node()))
    builder.add_node(
        "aggregator",
        traced(
            "aggregator",
            guarded_node(
                "aggregator",
                FIELD_OWNERS,
                make_aggregator_node(resolved_engine, custom_weights, weights_version),
            ),
        ),
    )
    # supervisor_gate is a raw routing node: it returns a Command (atomic bounded
    # replan) and emits its own audit event through the system path, so it is
    # intentionally not wrapped by guarded_node.
    # ``destinations`` declares the Command targets for graph introspection
    # (``get_graph()``) only; routing itself is decided by the returned Command.
    builder.add_node(
        "supervisor_gate",
        traced("supervisor_gate", supervisor_gate),
        destinations=("supervisor", "scenario_translator", "finalize"),
    )
    # M4-C2 scenario nodes are raw control nodes for the same reason as
    # supervisor_gate: both emit domain audit records (degrade/block/verified)
    # through the trusted system path, which guarded_node would strip. Their
    # ordinary state writes stay inside the frozen FIELD_OWNERS contract by
    # construction (translator owns 'scenario'; the bounds node writes only
    # guardrail_events).
    builder.add_node(
        "scenario_translator",
        traced("scenario_translator", make_scenario_translator_node(model)),
    )
    builder.add_node(
        "guardrail_scenario_bounds",
        traced("guardrail_scenario_bounds", guardrail_scenario_bounds),
    )
    # M5 nodes are raw control nodes (self-auditing; same convention as
    # supervisor_gate and the scenario nodes): they emit domain audit records
    # through the trusted system path, which guarded_node would strip. Their
    # ordinary state writes stay inside the frozen FIELD_OWNERS contract by
    # construction.
    builder.add_node(
        "stress_engine", traced("stress_engine", make_stress_engine_node(dataset_factory))
    )
    builder.add_node("mitigation", traced("mitigation", make_mitigation_node()))
    builder.add_node("report", traced("report", make_report_node()))
    builder.add_node(
        "numeric_verifier", traced("numeric_verifier", make_numeric_verifier_node())
    )
    # finalize is a raw self-auditing node here: it applies guardrail 11 (human-review triggers) on
    # every terminal path before setting the final status (``nodes/human_review.py``).
    builder.add_node("finalize", traced("finalize", make_finalize_node()))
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
    # routes here (config.scenario_request.kind != "none").
    builder.add_edge("scenario_translator", "guardrail_scenario_bounds")
    # The scenario_confirm interrupt currently lives INSIDE scenario_translator
    # (it pauses the translator before it commits an AI-origin scenario), not
    # after the bounds node as the frozen topology draws it. The bounds node's
    # verdict is enforced here: a ``block`` skips stress/mitigation.
    builder.add_conditional_edges(
        "guardrail_scenario_bounds",
        route_after_bounds,
        {"stress_engine": "stress_engine", "report": "report"},
    )
    # M5 segment (frozen agents.md §2): stress_engine -> mitigation -> report
    # -> numeric_verifier -> finalize. Reached only through the scenario
    # segment: a run without a scenario goes from supervisor_gate straight to
    # finalize and never executes any M5 node.
    builder.add_edge("stress_engine", "mitigation")
    builder.add_edge("mitigation", "report")
    builder.add_edge("report", "numeric_verifier")
    builder.add_edge("numeric_verifier", "finalize")
    builder.add_edge("finalize", END)
    # Frozen agents.md §2: the orchestration graph checkpoints in memory per
    # run (thread_id = run_id, supplied by the runner). No cross-restart
    # resume is claimed; deterministic/proof graphs stay checkpointer-free.
    return builder.compile(checkpointer=_checkpointer())


def _state_model_allowlist() -> list[tuple[str, str]]:
    """Every Pydantic model defined in ``backend.agents.state``, as (module, name)."""
    from pydantic import BaseModel

    from backend.agents import state as state_module

    return sorted(
        (obj.__module__, obj.__name__)
        for obj in vars(state_module).values()
        if isinstance(obj, type)
        and issubclass(obj, BaseModel)
        and obj.__module__ == state_module.__name__
    )


def _checkpointer() -> MemorySaver:
    """In-memory checkpointer whose deserializer accepts only the run-state models.

    Without an explicit allowlist, langgraph 1.2 deserializes any importable type
    from a checkpoint and warns that this "will be blocked in a future version";
    once blocked, resuming an interrupted run would fail. The allowlist keeps
    resume working and restricts it to the project's own state models.
    """
    serde = JsonPlusSerializer(allowed_msgpack_modules=_state_model_allowlist())
    return MemorySaver(serde=serde)
