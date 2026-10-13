"""M1a sequential echo proof graph -- runtime and contract proof ONLY.

Two wrapped nodes, one linear path, no fan-out:

    START -> echo_alpha -> echo_bravo -> END

``echo_alpha`` increments ``counters.tool_calls``; ``echo_bravo`` increments it
again and (as the terminal node of this proof graph) sets ``status`` to
``"completed"``. The exact edge set is asserted by
``test_proof_graph_compiles_and_invokes``. This graph is superseded by the
production topology in the later, separately gated milestones -- it does not
implement, and must not be mistaken for, the frozen agents.md section 2
topology.
"""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph

from backend.agents.graph_state import GraphState
from backend.agents.nodes._wrapper import FIELD_OWNERS, guarded_node
from backend.agents.state import RunCounters


def _echo_alpha(state: GraphState) -> dict[str, Any]:
    counters = state.get("counters") or RunCounters()
    return {"counters": counters.model_copy(update={"tool_calls": counters.tool_calls + 1})}


def _echo_bravo(state: GraphState) -> dict[str, Any]:
    counters = state.get("counters") or RunCounters()
    return {
        "counters": counters.model_copy(update={"tool_calls": counters.tool_calls + 1}),
        "status": "completed",
    }


def build_proof_graph() -> Any:
    """Compile the 2-node sequential proof graph.

    Typed as ``Any``: langgraph's CompiledStateGraph generic arity varies by
    version; the structural boundary for callers is ``runner.InvokableGraph``.
    """
    builder = StateGraph(GraphState)
    builder.add_node("echo_alpha", guarded_node("echo_alpha", FIELD_OWNERS, _echo_alpha))
    builder.add_node("echo_bravo", guarded_node("echo_bravo", FIELD_OWNERS, _echo_bravo))
    builder.add_edge(START, "echo_alpha")
    builder.add_edge("echo_alpha", "echo_bravo")
    builder.add_edge("echo_bravo", END)
    return builder.compile()
