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
- Paused for confirmation (Phase D): when the graph stops at the
  ``scenario_confirm`` interrupt, ``status="awaiting_confirmation"``,
  ``pending_confirmation`` holds the interrupt payload (the candidate the human
  must confirm: params, provenance, mapping notes, clamps) and ``state`` is the
  validated in-flight ``RiskState`` (its own status is still ``running``).
  ``awaiting_confirmation`` is a runner outcome only; ``RiskState`` statuses are
  unchanged. Continue the same run with ``resume_graph_compact``.
"""

from __future__ import annotations

from typing import Any, Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from backend.agents.state import GuardrailEvent, RiskState, RunConfig, RunError
from backend.core.errors import AppError, ErrorCode

RunOutcomeStatus = Literal["completed", "failed", "needs_review", "awaiting_confirmation"]

#: The only interrupt the frozen topology defines (agents.md §2).
_CONFIRM_INTERRUPT = "scenario_confirm"


class StaleSnapshotError(RuntimeError):
    """Audit batch was computed against a stale view of the stored list."""


class DuplicateEventError(RuntimeError):
    """Audit batch contains a seq that duplicates stored or in-batch records."""


class InvokableGraph(Protocol):
    """Structural type for a compiled graph — only ``invoke`` is required."""

    def invoke(self, input: Any, config: Any = None) -> Any: ...


class ResumableGraph(InvokableGraph, Protocol):
    """A compiled graph with a checkpointer (needed to resume an interrupted run)."""

    def get_state(self, config: Any) -> Any: ...


class RunOutcome(BaseModel):
    """Result envelope for ``run_graph_compact`` / ``resume_graph_compact``."""

    model_config = ConfigDict(extra="forbid")

    run_id: UUID
    analysis_id: UUID
    company_id: UUID
    status: RunOutcomeStatus
    state: RiskState | None = None
    error: str | None = None
    error_detail: str | None = None
    pending_confirmation: dict[str, Any] | None = None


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
    # M4-C2: the orchestration graph is compiled with an in-memory
    # checkpointer (frozen agents.md §2 — per-run, in-memory only), which
    # requires a stable thread identifier; ``run_id`` is the per-run key.
    # Graphs without a checkpointer ignore the supplied config (verified
    # against langgraph 1.2.15), so M1b/M1a callers are unaffected.
    return _invoke_and_wrap(
        graph,
        initial_state,
        run_id=run_id,
        analysis_id=analysis_id,
        company_id=company_id,
        config=config,
    )


def resume_graph_compact(
    graph: ResumableGraph,
    *,
    run_id: UUID,
    analysis_id: UUID,
    company_id: UUID,
    config: RunConfig,
    decision: Any,
) -> RunOutcome:
    """Resume a run paused at ``scenario_confirm`` with the human's decision.

    ``decision`` is passed through as ``Command(resume=decision)``; the
    translator validates it (``"cancel"``, or
    ``{"decision": "confirm", "params": {...}}`` echoing the confirmed params).
    Same thread (``run_id``) and the same compiled graph instance are required:
    the checkpointer is in memory. Raises ``AppError(RUN_STATE_INVALID)`` when
    the run has no pending confirmation (resuming would otherwise start a new,
    empty run on that thread).
    """
    from langgraph.types import Command

    thread = {"configurable": {"thread_id": str(run_id)}}
    snapshot = graph.get_state(thread)
    pending = [
        intr.value
        for task in (getattr(snapshot, "tasks", None) or ())
        for intr in (getattr(task, "interrupts", None) or ())
    ]
    if not any(_is_confirm_payload(value) for value in pending):
        raise AppError(
            ErrorCode.RUN_STATE_INVALID,
            f"no scenario confirmation is pending for run {run_id}",
        )
    return _invoke_and_wrap(
        graph,
        Command(resume=decision),
        run_id=run_id,
        analysis_id=analysis_id,
        company_id=company_id,
        config=config,
    )


def _is_confirm_payload(value: Any) -> bool:
    return isinstance(value, dict) and value.get("type") == _CONFIRM_INTERRUPT


def _invoke_and_wrap(
    graph: InvokableGraph,
    graph_input: Any,
    *,
    run_id: UUID,
    analysis_id: UUID,
    company_id: UUID,
    config: RunConfig,
) -> RunOutcome:
    """Invoke once and wrap the result (shared by start and resume)."""
    try:
        final_state = dict(
            graph.invoke(graph_input, {"configurable": {"thread_id": str(run_id)}})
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
    interrupts = final_state.pop("__interrupt__", None)
    if interrupts:
        payloads = [getattr(item, "value", None) for item in interrupts]
        payload = payloads[0] if len(payloads) == 1 else None
        if not isinstance(payload, dict) or not _is_confirm_payload(payload):
            raise AppError(
                ErrorCode.RUN_STATE_INVALID,
                f"run {run_id} paused at an unexpected interrupt: {payloads!r}",
            )
        return RunOutcome(
            run_id=run_id,
            analysis_id=analysis_id,
            company_id=company_id,
            status="awaiting_confirmation",
            state=RiskState.model_validate(final_state),
            pending_confirmation=dict(payload),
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
