"""Graph invocation with audit-integrity failure capture (Phase 9 M1a).

``RunOutcome`` is the single result envelope of ``run_graph_compact``:

- Success: ``status`` carries the graph's terminal status (frozen values only;
  ``running`` is impossible because a completed invocation that never finalized
  raises ``AppError(RUN_STATE_INVALID)`` instead), ``state`` holds the
  validated terminal ``RiskState``, ``error``/``error_detail`` are ``None``.
- Audit-integrity failure (only ``StaleSnapshotError``/``DuplicateEventError``):
  ``status="failed"``, ``error=ErrorCode.GUARDRAIL_BLOCKED`` (an existing
  stable code — no new status or code is introduced), ``error_detail`` names
  the exception, and ``state`` is a **fresh** ``RiskState`` built entirely
  outside the graph (original identifiers preserved, single-element
  ``guardrail_events``/``errors`` records at ``seq=0``). The failed graph's
  partial state is never returned and never mutated; nothing claims durable
  audit persistence or checkpoint recovery — those remain deferred.
- Every other exception propagates unchanged (unexpected failures are never
  mislabeled as audit-integrity failures).
"""

from __future__ import annotations

from typing import Any, Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from backend.agents.state import GuardrailEvent, RiskState, RunConfig, RunError
from backend.core.errors import AppError, ErrorCode

RunOutcomeStatus = Literal["completed", "failed", "needs_review"]


class StaleSnapshotError(RuntimeError):
    """Audit batch was computed against a stale view of the stored list."""


class DuplicateEventError(RuntimeError):
    """Audit batch contains a seq that duplicates stored or in-batch records."""


class InvokableGraph(Protocol):
    """Structural type for a compiled graph — only ``invoke`` is required."""

    def invoke(self, input: Any, config: Any = None) -> Any: ...


class RunOutcome(BaseModel):
    """Result envelope for ``run_graph_compact`` — frozen status values only."""

    model_config = ConfigDict(extra="forbid")

    run_id: UUID
    analysis_id: UUID
    company_id: UUID
    status: RunOutcomeStatus
    state: RiskState | None = None
    error: str | None = None
    error_detail: str | None = None


def run_graph_compact(
    graph: InvokableGraph,
    *,
    run_id: UUID,
    analysis_id: UUID,
    company_id: UUID,
    config: RunConfig,
) -> RunOutcome:
    """Invoke ``graph`` synchronously and capture audit-integrity failures.

    Catches **only** ``StaleSnapshotError`` and ``DuplicateEventError``.
    Callers distinguish failure from success by ``outcome.status`` (and by
    ``outcome.error``); unexpected exceptions propagate as-is.
    """
    seed = RiskState(
        run_id=run_id, analysis_id=analysis_id, company_id=company_id, config=config
    )
    initial_state: dict[str, Any] = {name: getattr(seed, name) for name in RiskState.model_fields}
    try:
        # M4-C2: the orchestration graph is compiled with an in-memory
        # checkpointer (frozen agents.md §2 — per-run, in-memory only), which
        # requires a stable thread identifier; ``run_id`` is the per-run key.
        # Graphs without a checkpointer ignore the supplied config (verified
        # against langgraph 1.2.15), so M1b/M1a callers are unaffected.
        final_state = dict(
            graph.invoke(initial_state, {"configurable": {"thread_id": str(run_id)}})
        )
    except (StaleSnapshotError, DuplicateEventError) as exc:
        detail = f"{type(exc).__name__}: {exc}"
        failure_state = RiskState(
            run_id=run_id,
            analysis_id=analysis_id,
            company_id=company_id,
            config=config,
            status="failed",
            guardrail_events=[
                GuardrailEvent(
                    seq=0,
                    rule="audit_integrity",
                    severity="block",
                    action="fail_run",
                    detail=detail,
                )
            ],
            errors=[
                RunError(
                    code=ErrorCode.GUARDRAIL_BLOCKED,
                    message="audit-integrity check failed; run halted before state merge",
                    detail=detail,
                )
            ],
        )
        return RunOutcome(
            run_id=run_id,
            analysis_id=analysis_id,
            company_id=company_id,
            status="failed",
            state=failure_state,
            error=ErrorCode.GUARDRAIL_BLOCKED,
            error_detail=detail,
        )
    validated = RiskState.model_validate(final_state)
    if validated.status == "running":
        raise AppError(
            ErrorCode.RUN_STATE_INVALID,
            f"graph invocation completed but status is still 'running' for run {run_id}",
        )
    return RunOutcome(
        run_id=run_id,
        analysis_id=analysis_id,
        company_id=company_id,
        status=validated.status,
        state=validated,
        error=None,
        error_detail=None,
    )
