"""Node wrapper: node-aware ownership validation + system audit generation.

Contract (approved Revision 7 plan):

- ``FIELD_OWNERS`` maps every one of the 24 frozen fields to the node names
  allowed to write it (from agents.md section 1, "Filled by"): an empty
  ``frozenset()`` means no node may write (immutable graph-entry identifiers
  and the system-managed audit lists); ``None`` means every node may write
  (``counters``).
- Nodes return plain update dicts; the wrapper sanitizes them:

  * system-managed ``guardrail_events``/``errors`` supplied by a node are
    stripped -- never accepted as trusted audit records,
  * any rewrite of ``run_id``/``analysis_id``/``company_id``/``config`` is
    rejected,
  * cross-owner and unknown-field writes are rejected,

  and every rejection is logged through the wrapper's own system path as one
  ``GuardrailEvent`` (severity="block", action="denied") plus one ``RunError``
  (``ErrorCode.RUN_STATE_INVALID``). The wrapper can neither be blocked by,
  nor bypass, this path; nodes never mutate shared state.
- The wrapper is the sole generator of audit records: exactly one
  ``node_execution`` lifecycle event per execution, followed by one event per
  violation, allocated contiguously as ``seq = len(stored) + offset`` against
  the state it was invoked with (single-writer sequential precondition; the
  reducer re-validates the base at merge time).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, Protocol

from backend.agents.graph_state import GraphState
from backend.agents.state import GuardrailEvent, RunError
from backend.core.errors import ErrorCode

NodeFn = Callable[[GraphState], Mapping[str, Any] | None]


class WrappedNode(Protocol):
    """A wrapped node: always returns a concrete dict update (never None).

    A Protocol with an explicit ``state`` keyword parameter — langgraph's
    ``_Node`` protocol declares ``__call__(self, state: ...)``, so only a
    callable whose first parameter is named ``state`` binds under mypy
    (verified empirically against langgraph 1.2.15 + mypy 2.3.1).
    """

    def __call__(self, state: GraphState) -> dict[str, Any]: ...

# Owners per agents.md section 1 "Filled by". frozenset() = no node may write;
# None = every node may write. "status" lists the frozen terminal writers
# (validate_data fail-fast, numeric_verifier, finalize) plus the M1a proof
# graph's terminal node.
FIELD_OWNERS: dict[str, frozenset[str] | None] = {
    "run_id": frozenset(),
    "analysis_id": frozenset(),
    "company_id": frozenset(),
    "config": frozenset(),
    "data": frozenset({"validate_data"}),
    "ratios": frozenset({"ml_anomaly"}),
    "dimension_scores": frozenset({"aggregator"}),
    "composite": frozenset({"aggregator"}),
    "ml": frozenset({"ml_anomaly"}),
    "findings": frozenset({"financial", "market", "operational", "macro"}),
    "macro": frozenset({"macro"}),
    "scenario": frozenset({"scenario_translator"}),
    "sim_baseline": frozenset({"stress_engine"}),
    "sim_stressed": frozenset({"stress_engine"}),
    "stress_comparison": frozenset({"stress_engine"}),
    "mitigations": frozenset({"mitigation"}),
    "report": frozenset({"report"}),
    "verification": frozenset({"numeric_verifier"}),
    "plan": frozenset({"supervisor"}),
    "next_agent": frozenset({"supervisor"}),
    "guardrail_events": frozenset(),
    "errors": frozenset(),
    "counters": None,
    "status": frozenset({"validate_data", "numeric_verifier", "finalize", "echo_bravo"}),
}

SYSTEM_MANAGED = frozenset({"guardrail_events", "errors"})
IMMUTABLE_FIELDS = frozenset({"run_id", "analysis_id", "company_id", "config"})


def guarded_node(
    node_name: str, field_owners: dict[str, frozenset[str] | None], fn: NodeFn
) -> WrappedNode:
    """Wrap ``fn`` with ownership validation and controlled audit generation.

    Returns a node function with the same signature that (1) drops and logs
    unauthorized writes and (2) appends wrapper-generated audit records to the
    returned update. The input state dict is never mutated. A ``findings``
    write is additionally checked so a specialist can only write its own key.
    """

    def wrapped(state: GraphState) -> dict[str, Any]:
        raw = fn(state)
        update: dict[str, Any] = {}
        violations: list[tuple[str, str]] = []
        for key, value in (raw or {}).items():
            if key in SYSTEM_MANAGED:
                detail = f"node '{node_name}' supplied system-managed field '{key}'; stripped"
                violations.append(("system_field_write", detail))
            elif key in IMMUTABLE_FIELDS:
                detail = (
                    f"node '{node_name}' attempted to rewrite immutable field '{key}'; rejected"
                )
                violations.append(("immutable_field_write", detail))
            elif key not in field_owners:
                detail = f"node '{node_name}' supplied unknown state field '{key}'; rejected"
                violations.append(("unknown_state_field", detail))
            else:
                owners = field_owners[key]
                if owners is None or node_name in owners:
                    if key == "findings" and isinstance(value, dict):
                        foreign = sorted(set(value) - {node_name})
                        if foreign:
                            detail = (
                                f"node '{node_name}' may only write its own finding key; "
                                f"rejected foreign keys {foreign}"
                            )
                            violations.append(("finding_ownership_violation", detail))
                        else:
                            update[key] = value
                    else:
                        update[key] = value
                else:
                    allowed = sorted(owners)
                    detail = (
                        f"node '{node_name}' may not write '{key}' "
                        f"(owners: {allowed}); rejected"
                    )
                    violations.append(("field_ownership_violation", detail))

        stored = state.get("guardrail_events") or []
        base = len(stored)
        events = [
            GuardrailEvent(
                seq=base,
                rule="node_execution",
                severity="info",
                action="executed",
                detail=f"node '{node_name}' completed",
            )
        ]
        for offset, (rule, detail) in enumerate(violations, start=1):
            events.append(
                GuardrailEvent(
                    seq=base + offset,
                    rule=rule,
                    severity="block",
                    action="denied",
                    detail=detail,
                )
            )
        update["guardrail_events"] = events
        if violations:
            update["errors"] = [
                RunError(
                    code=ErrorCode.RUN_STATE_INVALID,
                    message=f"state write rejected in node '{node_name}'",
                    detail=detail,
                )
                for _, detail in violations
            ]
        return update

    return wrapped
