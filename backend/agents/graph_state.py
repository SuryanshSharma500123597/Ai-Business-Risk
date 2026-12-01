"""LangGraph state channels and pure audit reducers (Phase 9 M1a).

``GraphState`` mirrors the frozen 24-field ``state.RiskState`` as a TypedDict
for LangGraph channel wiring (the validated ``RiskState`` remains the public
contract — ``run_graph_compact`` validates the terminal channel values).

Reducer semantics (approved Revision 7 design):

- ``guardrail_events`` is append-only and system-managed: the node wrapper is
  the **sole** generator of records and allocates ``seq = len(stored) + i`` at
  node exit (event identity = ``(run_id, seq)``; seq is unique per run under
  the sequential model). The reducer validates **before** building the merged
  list: a first ``seq`` colliding with the stored range or duplicated inside
  the batch raises ``DuplicateEventError``; any other base mismatch raises
  ``StaleSnapshotError``. On rejection the stored and incoming lists are left
  untouched — no partial merge, and the failing reducer never records its own
  failure (``run_graph_compact`` builds the failure outcome outside the graph).
- ``errors`` is a plain pure append: ``RunError`` carries no seq/ID in the
  frozen shape, and the wrapper is likewise its only generator.
- Neither reducer mutates its inputs; both return new lists.
- **Execution precondition:** M1a/M1b graphs are strictly sequential
  (single writer, linear topology — asserted by the proof-graph topology
  test). The stale check is defense-in-depth: under that precondition it
  fires only via fault injection or a violated precondition, and it is *not*
  a concurrency guarantee. Any future parallel fan-out requires a separately
  reviewed event-ID allocation and merge-ordering design first.
- **No internal metadata keys exist** (no ``_audit_base``): staleness derives
  from the incoming ``seq`` itself, so nothing private can leak into, or needs
  stripping from, public ``RiskState``.
"""

from __future__ import annotations

from typing import Annotated, TypedDict
from uuid import UUID

from backend.agents.runner import DuplicateEventError, StaleSnapshotError
from backend.agents.state import (
    AgentFinding,
    CompositeResult,
    DimensionScore,
    GuardrailEvent,
    MacroSnapshot,
    Mitigation,
    MLFindings,
    RatioResults,
    ReportPack,
    RunConfig,
    RunCounters,
    RunError,
    RunStatus,
    StressComparison,
    SupervisorPlan,
    TwinResult,
    ValidatedData,
    ValidatedScenario,
    VerificationResult,
)


def append_guardrail_events(
    current: list[GuardrailEvent], incoming: list[GuardrailEvent]
) -> list[GuardrailEvent]:
    """Append one wrapper-generated audit batch; reject stale/duplicate seqs.

    Pure: validation happens before any new list is built, and neither
    ``current`` nor ``incoming`` is ever mutated.
    """
    if not incoming:
        return current
    base = len(current)
    seqs = [event.seq for event in incoming]
    if len(set(seqs)) != len(seqs):
        raise DuplicateEventError(f"duplicate audit seq within incoming batch: {seqs}")
    if any(seq < base for seq in seqs):
        raise DuplicateEventError(
            f"incoming audit seq {seqs} overlaps stored range [0, {base})"
        )
    expected = list(range(base, base + len(incoming)))
    if seqs != expected:
        raise StaleSnapshotError(
            f"incoming audit seq {seqs} does not start at stored length {base}"
        )
    merged = list(current)
    merged.extend(incoming)
    return merged


def append_errors(current: list[RunError], incoming: list[RunError]) -> list[RunError]:
    """Pure append for the system-managed ``errors`` list (no seq/ID in shape)."""
    if not incoming:
        return current
    merged = list(current)
    merged.extend(incoming)
    return merged


def merge_findings(
    current: dict[str, AgentFinding], incoming: dict[str, AgentFinding]
) -> dict[str, AgentFinding]:
    """Key-merge specialist findings, replacing only the same specialist's key.

    Frozen topology fills ``findings`` keyed by specialist identity
    (``agents.md`` §1 "Filled by": financial/market/operational/macro). Each
    specialist writes only its own key (enforced by the ownership wrapper), so
    a re-run (replan) replaces that specialist's finding while every other
    specialist's finding is preserved. Pure: returns a new dict, mutates
    neither input.
    """
    merged = dict(current)
    merged.update(incoming)
    return merged


class GraphState(TypedDict, total=False):
    """LangGraph channel mirror of ``state.RiskState`` (same 24 fields, same order).

    All non-audit channels are last-value: a node update replaces only the
    keys it returns, so partial updates never clobber unrelated fields.
    """

    run_id: UUID
    analysis_id: UUID
    company_id: UUID
    config: RunConfig
    data: ValidatedData | None
    ratios: RatioResults | None
    dimension_scores: dict[str, DimensionScore]
    composite: CompositeResult | None
    ml: MLFindings | None
    findings: Annotated[dict[str, AgentFinding], merge_findings]
    macro: MacroSnapshot | None
    scenario: ValidatedScenario | None
    sim_baseline: TwinResult | None
    sim_stressed: TwinResult | None
    stress_comparison: StressComparison | None
    mitigations: list[Mitigation]
    report: ReportPack | None
    verification: VerificationResult | None
    plan: SupervisorPlan | None
    next_agent: str | None
    guardrail_events: Annotated[list[GuardrailEvent], append_guardrail_events]
    counters: RunCounters
    errors: Annotated[list[RunError], append_errors]
    status: RunStatus
