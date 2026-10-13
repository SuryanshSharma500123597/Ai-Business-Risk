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

from langgraph.graph import END, START, StateGraph

from backend.agents.graph_state import GraphState
from backend.agents.nodes._wrapper import FIELD_OWNERS, guarded_node
from backend.agents.nodes.deterministic import (
    DatasetFactory,
    make_aggregator_node,
    make_validate_data_node,
)
from backend.agents.nodes.deterministic import finalize as _finalize_impl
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
