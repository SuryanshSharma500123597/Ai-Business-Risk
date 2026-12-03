"""Analysis execution and results (Phase E).

Execution model (approved): in-process background work.

- ``POST /companies/{id}/analyses`` validates the request, stores the
  ``analyses`` row as ``pending`` and schedules ``AnalysisRunner.start`` as a
  FastAPI background task (frozen 202 + polling contract).
- ``start`` marks the analysis ``running``, opens an ``agent_runs`` row and
  invokes the Phase D orchestration graph through ``run_graph_compact``. The
  terminal status (``completed``/``failed``/``needs_review``), the validated
  final ``RiskState`` snapshot (``agent_runs.final_state``) and its guardrail
  events are persisted.
- A ``text`` (AI) scenario pauses at ``scenario_confirm``: the translated
  candidate is stored as an ``awaiting_confirmation`` scenario, the analysis
  stays ``running``, and the compiled graph is kept in this process's
  ``AnalysisRunner`` registry (the checkpointer is in memory). ``/confirm``
  revalidates the stored params and resumes the run with exactly those params;
  ``/cancel`` resumes it without a scenario.
- Instrumentation (M8 P1 step 6): each run gets its own ``RunRecorder``, its own
  instrumented chat model and its own compiled graph. Its agent steps and LLM
  calls are inserted at every save point (pause, end, failure), only the records
  not saved yet, so a resumed run continues the same sequence without loss or
  duplication. On failure the analysis status is committed first and the trace
  second, so a trace write can never leave a run ``running``.
- Single-process only: a restart loses paused runs (frozen: no cross-restart
  resume). ``recover_orphaned_analyses`` marks ``pending``/``running`` rows
  left by a previous process as ``failed`` (``RUN_STATE_INVALID``) at startup.

Each background step opens its own session from the app's session factory;
request handlers use the request session.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.agents.graph import GRAPH_VERSION, build_orchestration_graph
from backend.agents.llm import get_chat_model
from backend.agents.nodes.scenario import translate_text
from backend.agents.runner import RunOutcome, resume_graph_compact, run_graph_compact
from backend.agents.state import RiskState, RunBudgets, RunConfig, ScenarioRequest
from backend.app.services.audit import record_audit
from backend.app.services.explanations import EXPLAINABLE_STATUSES, write_explanations
from backend.app.timestamps import iso_utc_or_none
from backend.core.config import get_settings
from backend.core.errors import AppError, ErrorCode
from backend.data_engine.contracts import CompanyDataset
from backend.data_engine.storage import load_company
from backend.database.models import (
    AgentRun,
    AgentStep,
    AggregationWeights,
    Analysis,
    Company,
    Explanation,
    FinancialPeriod,
    GuardrailEventRow,
    LLMCall,
    RiskAssessment,
    RiskFactor,
    RunEvent,
    Scenario,
    SimulationRun,
    StressComparison,
)
from backend.observability.run_progress import (
    CANCEL_PAUSED,
    CANCEL_PENDING,
    COMPLETE,
    FAIL,
    RECOVER,
    REJECT_AT_START,
    START,
    EventDraft,
    RunProgress,
    TransitionResult,
    apply_transition,
    commit_transition,
    make_draft,
    pause_run,
    recovery_journal,
    resume_run,
)
from backend.observability.run_trace import (
    RULE_RUN_TIMEOUT,
    RULE_TOKEN_BUDGET,
    RunRecorder,
    instrument_model,
)
from backend.risk_engine.contracts import REGISTRY_VERSION, MetricResult, SensitivityResult
from backend.risk_engine.engine import QuantitativeRiskEngine
from backend.simulation.scenarios import (
    ScenarioOrigin,
    get_preset,
    validate_params,
)
from backend.simulation.scenarios import confirm as confirm_scenario

logger = logging.getLogger(__name__)

__all__ = ["AnalysisRunner", "AnalysisService", "record_audit"]

SessionFactory = Callable[[], Session]

#: Recorded in ``analyses.engine_version``.
ENGINE_VERSION = "risk-engine/registry-" + REGISTRY_VERSION


def _now() -> datetime:
    return datetime.now(UTC)


# --- in-process runner ----------------------------------------------------------------------


@dataclass
class _PausedRun:
    graph: Any
    run_id: UUID
    company_id: UUID
    config: RunConfig
    recorder: RunRecorder | None = None
    progress: RunProgress | None = None


class AnalysisRunner:
    """Runs analyses in the background and keeps paused runs resumable."""

    def __init__(self) -> None:
        self._paused: dict[UUID, _PausedRun] = {}
        self._lock = threading.Lock()

    # registry -------------------------------------------------------------------------------

    def has_paused(self, analysis_id: UUID) -> bool:
        with self._lock:
            return analysis_id in self._paused

    def discard(self, analysis_id: UUID) -> None:
        with self._lock:
            self._paused.pop(analysis_id, None)

    def _take(self, analysis_id: UUID) -> _PausedRun | None:
        with self._lock:
            return self._paused.pop(analysis_id, None)

    def _keep(self, analysis_id: UUID, paused: _PausedRun) -> None:
        with self._lock:
            self._paused[analysis_id] = paused

    def claim_paused(self, analysis_id: UUID) -> _PausedRun | None:
        """Atomically take the paused run: exactly one of cancel and resume can get it."""
        return self._take(analysis_id)

    def restore_paused(self, analysis_id: UUID, paused: _PausedRun) -> None:
        """Put a claimed run back (the claimant's transaction failed; nothing was committed)."""
        self._keep(analysis_id, paused)

    # execution --------------------------------------------------------------------------

    def start(self, analysis_id: UUID, session_factory: SessionFactory) -> None:
        """Background task: execute a ``pending`` analysis (no-op otherwise)."""
        with session_factory() as session:
            analysis = session.get(Analysis, analysis_id)
            if analysis is None or analysis.status != "pending":
                return  # cancelled (or already started) before the task ran
            dataset = load_company(session, analysis.company_id)
            snapshot = (
                _run_input_snapshot(analysis.input_snapshot, dataset)
                if dataset is not None
                else None
            )
            custom_weights: Any = None
            weights_version: Any = None
            weights_error: AppError | None = None
            try:
                custom_weights, weights_version = _resolve_weights(session, analysis.weights_id)
            except AppError as exc:
                weights_error = exc
            company_id = analysis.company_id
            config = RunConfig.model_validate(analysis.config["run_config"])
        if weights_error is not None:
            self._reject_at_start(session_factory, analysis_id, weights_error, snapshot)
            return

        run_id = uuid.uuid4()
        started = _now()

        def begin(s: Session, _include: bool) -> TransitionResult:
            # pending -> running is conditional: a cancel that won first makes this a no-op.
            result = apply_transition(s, START, analysis_id, now=started, payload={})
            if result.won:
                row = s.get(Analysis, analysis_id)
                if row is not None and snapshot is not None:
                    row.input_snapshot = snapshot
                s.add(
                    AgentRun(
                        id=run_id,
                        analysis_id=analysis_id,
                        graph_version=GRAPH_VERSION,
                        started_at=started,
                        status="running",
                    )
                )
            return result

        if not commit_transition(session_factory, begin).result.won:
            return  # cancelled (or recovered) before the run could start
        if dataset is None:
            self._fail(
                session_factory, analysis_id, run_id, ErrorCode.NOT_FOUND, "company not found"
            )
            return
        progress = RunProgress(session_factory, analysis_id, run_id)
        recorder = RunRecorder(
            token_budget=config.budgets.tokens,
            timeout_seconds=config.budgets.timeout_seconds,
            progress=progress,
        )
        graph = build_orchestration_graph(
            _dataset_factory(dataset),
            model=instrument_model(get_chat_model(), recorder),
            custom_weights=custom_weights,
            weights_version=weights_version,
            recorder=recorder,
            agent_commentary=get_settings().llm_agent_commentary,
        )
        self._invoke(
            session_factory,
            analysis_id,
            run_id,
            lambda: run_graph_compact(
                graph,
                run_id=run_id,
                analysis_id=analysis_id,
                company_id=company_id,
                config=config,
            ),
            _PausedRun(
                graph=graph,
                run_id=run_id,
                company_id=company_id,
                config=config,
                recorder=recorder,
                progress=progress,
            ),
        )

    def _reject_at_start(
        self,
        session_factory: SessionFactory,
        analysis_id: UUID,
        exc: AppError,
        snapshot: dict[str, Any] | None,
    ) -> None:
        """pending -> failed before any run exists (e.g. the weights could not be resolved)."""
        error = {"code": exc.code, "message": exc.message, "details": {}}

        def build(s: Session, _include: bool) -> TransitionResult:
            result = apply_transition(
                s,
                REJECT_AT_START,
                analysis_id,
                error=error,
                payload={
                    "error": {"code": exc.code, "message": exc.message},
                    "journal": _journal_meta(None, True),
                },
            )
            if result.won and snapshot is not None:
                row = s.get(Analysis, analysis_id)
                if row is not None:
                    row.input_snapshot = snapshot
            return result

        commit_transition(session_factory, build)

    def resume(
        self, analysis_id: UUID, decision: Any, session_factory: SessionFactory
    ) -> None:
        """Background task: resume a paused run with the human's decision."""
        paused = self._take(analysis_id)
        if paused is None:
            return  # cancelled meanwhile; the endpoint already checked availability
        progress = paused.progress
        carried: list[EventDraft] = []

        def resume_tx(s: Session, include: bool) -> TransitionResult:
            carried.clear()
            if include and progress is not None:
                carried.extend(progress.pending_drafts())
            return resume_run(s, analysis_id, paused.run_id, progress=carried)

        try:
            outcome = commit_transition(session_factory, resume_tx)
        except Exception:  # noqa: BLE001 - the scenario is already confirmed: fail the run cleanly
            correlation_id = uuid.uuid4().hex
            logger.exception(
                "analysis %s: resume could not be recorded (correlation_id=%s)",
                analysis_id,
                correlation_id,
            )
            self._fail(
                session_factory,
                analysis_id,
                paused.run_id,
                ErrorCode.INTERNAL_ERROR,
                "the run could not be resumed",
                {"correlation_id": correlation_id},
                recorder=paused.recorder,
                progress=progress,
            )
            return
        if not outcome.result.won:
            # Cancelled or recovered between the claim and the transition: the claim is dropped.
            logger.info(
                "analysis %s: resume lost (analysis is %s)",
                analysis_id,
                outcome.result.current_status,
            )
            if progress is not None:
                progress.close()
            return
        if progress is not None and outcome.progress_included:
            progress.mark_committed(carried)
        self._invoke(
            session_factory,
            analysis_id,
            paused.run_id,
            lambda: resume_graph_compact(
                paused.graph,
                run_id=paused.run_id,
                analysis_id=analysis_id,
                company_id=paused.company_id,
                config=paused.config,
                decision=decision,
            ),
            paused,
        )

    def _invoke(
        self,
        session_factory: SessionFactory,
        analysis_id: UUID,
        run_id: UUID,
        call: Callable[[], RunOutcome],
        paused: _PausedRun,
    ) -> None:
        recorder = paused.recorder

        def timed() -> RunOutcome:
            # Execution time only: waiting for a scenario confirmation uses none of the deadline.
            if recorder is not None:
                recorder.resume_clock()
            try:
                return call()
            finally:
                if recorder is not None:
                    recorder.pause_clock()

        try:
            outcome = timed()
        except AppError as exc:
            self._fail(
                session_factory,
                analysis_id,
                run_id,
                exc.code,
                exc.message,
                exc.details,
                recorder=recorder,
                progress=paused.progress,
            )
            return
        except Exception:  # noqa: BLE001 - any graph crash must end the analysis, not hang it
            correlation_id = uuid.uuid4().hex
            logger.exception("analysis %s crashed (correlation_id=%s)", analysis_id, correlation_id)
            self._fail(
                session_factory,
                analysis_id,
                run_id,
                ErrorCode.INTERNAL_ERROR,
                "analysis run failed unexpectedly",
                {"correlation_id": correlation_id},
                recorder=recorder,
                progress=paused.progress,
            )
            return
        try:
            self._persist(session_factory, analysis_id, run_id, outcome, paused)
        except Exception:  # noqa: BLE001 - a run must never stay 'running' after it ended
            correlation_id = uuid.uuid4().hex
            logger.exception(
                "analysis %s: results could not be saved (correlation_id=%s)",
                analysis_id,
                correlation_id,
            )
            self._fail(
                session_factory,
                analysis_id,
                run_id,
                ErrorCode.INTERNAL_ERROR,
                "the run finished but its results could not be saved",
                {"correlation_id": correlation_id},
                recorder=recorder,
                progress=paused.progress,
            )

    # persistence ------------------------------------------------------------------------

    def _persist(
        self,
        session_factory: SessionFactory,
        analysis_id: UUID,
        run_id: UUID,
        outcome: RunOutcome,
        paused: _PausedRun,
    ) -> None:
        """Save a finished or paused run in ONE transaction with its lifecycle event.

        The conditional transition is the first statement: if another terminal transition already
        won (the analysis was cancelled or recovered), nothing here is written (the results are
        discarded) and the analysis keeps the winner's state.
        """
        state = outcome.state
        recorder = paused.recorder
        progress = paused.progress
        saved: tuple[int, int] = (0, 0)
        carried: list[EventDraft] = []
        final_state = state.model_dump(mode="json") if state is not None else None

        if outcome.status == "awaiting_confirmation":

            def build_pause(s: Session, include: bool) -> TransitionResult:
                nonlocal saved
                carried.clear()
                if include and progress is not None:
                    carried.extend(progress.pending_drafts())
                result = pause_run(s, analysis_id, run_id, progress=carried)
                if not result.won:
                    return result
                run = s.get(AgentRun, run_id)
                if run is not None:
                    run.final_state = final_state
                _replace_events(s, run_id, state)
                saved = save_trace(s, run_id, recorder)
                payload = outcome.pending_confirmation or {}
                s.add(
                    Scenario(
                        analysis_id=analysis_id,
                        name=str(payload.get("params", {}).get("name") or "") or None,
                        type="ai",
                        source_text=paused.config.scenario_request.text,
                        params=dict(payload.get("params") or {}),
                        translation={"mapping_notes": list(payload.get("mapping_notes") or [])},
                        status="awaiting_confirmation",
                        clamped=list(payload.get("clamped") or []),
                        origin="run",
                    )
                )
                return result

            paused_outcome = commit_transition(session_factory, build_pause)
            if not paused_outcome.result.won:
                self._abandon(analysis_id, paused_outcome.result, progress, "pause")
                return
            _mark_saved(recorder, saved)
            if progress is not None and paused_outcome.progress_included:
                progress.mark_committed(carried)
            self._keep(analysis_id, paused)
            return

        spec = COMPLETE if outcome.status in ("completed", "needs_review") else FAIL
        error = _outcome_error(outcome)

        def build_end(s: Session, include: bool) -> TransitionResult:
            nonlocal saved
            carried.clear()
            if include and progress is not None:
                carried.extend(progress.pending_drafts())
            if spec is COMPLETE:
                payload: dict[str, Any] = {
                    "status": outcome.status,
                    "composite_score": (
                        state.composite.score
                        if state is not None and state.composite is not None
                        else None
                    ),
                    "journal": _journal_meta(progress, include),
                }
            else:
                payload = {
                    "error": {
                        "code": (error or {}).get("code", ErrorCode.RUN_STATE_INVALID),
                        "message": (error or {}).get("message", "run failed"),
                    },
                    "journal": _journal_meta(progress, include),
                }
            result = apply_transition(
                s,
                spec,
                analysis_id,
                new_status=outcome.status,
                run_id=run_id,
                error=error,
                payload=payload,
                progress=carried,
            )
            if not result.won:
                return result
            run = s.get(AgentRun, run_id)
            if run is not None:
                run.final_state = final_state
            _replace_events(s, run_id, state)
            saved = save_trace(s, run_id, recorder)
            analysis = s.get(Analysis, analysis_id)
            if analysis is not None:
                if state is not None and state.composite is not None:
                    write_risk_results(s, analysis, state)
                if state is not None and outcome.status in EXPLAINABLE_STATUSES:
                    write_explanations(s, analysis, state)
            return result

        ended = commit_transition(session_factory, build_end)
        if not ended.result.won:
            self._abandon(analysis_id, ended.result, progress, "completion")
            return
        _mark_saved(recorder, saved)
        if progress is not None:
            if ended.progress_included:
                progress.mark_committed(carried)
            progress.close()

    def _abandon(
        self,
        analysis_id: UUID,
        result: TransitionResult,
        progress: RunProgress | None,
        what: str,
    ) -> None:
        """A transition lost: the analysis is already terminal, so this run's work is dropped."""
        logger.info(
            "analysis %s: %s discarded, the analysis is already %s",
            analysis_id,
            what,
            result.current_status,
        )
        self.discard(analysis_id)
        if progress is not None:
            progress.close()

    def _fail(
        self,
        session_factory: SessionFactory,
        analysis_id: UUID,
        run_id: UUID,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
        *,
        recorder: RunRecorder | None = None,
        progress: RunProgress | None = None,
    ) -> None:
        """running -> failed with its ``failed`` event in one transaction (first terminal wins).

        The failure is committed first; saving the partial trace is a best-effort second step, so
        a trace write can never leave a run ``running``.
        """
        self.discard(analysis_id)
        error = {"code": code, "message": message, "details": details or {}}
        limit_rule = _limit_rule(code, details)
        carried: list[EventDraft] = []

        def build(s: Session, include: bool) -> TransitionResult:
            carried.clear()
            if include and progress is not None:
                carried.extend(progress.pending_drafts())
            if include and limit_rule is not None:
                # a guardrail-13 stop ends the run by exception: journal it ahead of ``failed``
                carried.append(
                    make_draft(
                        "guardrail_event",
                        {
                            "rule": limit_rule,
                            "severity": "block",
                            "action": "fail_run",
                            "detail": message,
                        },
                        f"{run_id}:limit_stop",
                    )
                )
            return apply_transition(
                s,
                FAIL,
                analysis_id,
                run_id=run_id,
                error=error,
                payload={
                    "error": {"code": code, "message": message},
                    "journal": _journal_meta(progress, include),
                },
                progress=carried,
            )

        try:
            outcome = commit_transition(session_factory, build)
        except Exception:  # noqa: BLE001 - nothing was committed: the analysis stays 'running'
            logger.critical(
                "analysis %s: the failure could not be recorded; it stays 'running' until the "
                "next startup recovery",
                analysis_id,
                exc_info=True,
            )
            return
        if not outcome.result.won:
            self._abandon(analysis_id, outcome.result, progress, "failure")
            return
        if progress is not None:
            if outcome.progress_included:
                progress.mark_committed(carried)
            progress.close()
        if recorder is None:
            return
        with session_factory() as session:
            try:
                saved = save_trace(session, run_id, recorder)
                _record_limit_stop(session, run_id, code, message, details)
                session.commit()
                _mark_saved(recorder, saved)
            except Exception:  # noqa: BLE001 - the run is already marked failed
                session.rollback()
                logger.exception("analysis %s: partial trace could not be saved", analysis_id)


def _limit_rule(code: str, details: dict[str, Any] | None) -> str | None:
    """The guardrail-13 rule of a limit stop (``token_budget``/``run_timeout``), else ``None``."""
    rule = (details or {}).get("rule")
    if code == ErrorCode.GUARDRAIL_BLOCKED and rule in (RULE_TOKEN_BUDGET, RULE_RUN_TIMEOUT):
        return str(rule)
    return None


def _journal_meta(progress: RunProgress | None, included: bool) -> dict[str, Any]:
    """The terminal event's ``journal`` metadata (a run without a sink lost nothing)."""
    if progress is not None:
        return progress.journal(included=included)
    return {
        "recovered": False,
        "complete": True,
        "dropped": 0,
        "unflushed": 0,
        "flush_failures": 0,
        "degraded": False,
        "last_persisted_seq": None,
    }


class _Borrowed:
    """Lends an existing session to ``commit_transition`` (it is not closed on exit)."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def __enter__(self) -> Session:
        return self._session

    def __exit__(self, *exc: object) -> None:
        return None


def _record_limit_stop(
    session: Session, run_id: UUID, code: str, message: str, details: dict[str, Any] | None
) -> None:
    """Add the guardrail event of a guardrail-13 stop (token budget / run time) to the run's trace.

    The stop ends the run by exception, so the graph never records it itself. The event takes the
    next free ``seq`` (a paused run already stored earlier events). No-op for every other failure.
    """
    rule = (details or {}).get("rule")
    if code != ErrorCode.GUARDRAIL_BLOCKED or rule not in (RULE_TOKEN_BUDGET, RULE_RUN_TIMEOUT):
        return
    last = session.scalar(
        select(func.max(GuardrailEventRow.seq)).where(GuardrailEventRow.agent_run_id == run_id)
    )
    session.add(
        GuardrailEventRow(
            agent_run_id=run_id,
            seq=0 if last is None else int(last) + 1,
            rule=str(rule),
            severity="block",
            action="fail_run",
            detail=message,
        )
    )


def save_trace(
    session: Session, run_id: UUID, recorder: RunRecorder | None
) -> tuple[int, int]:
    """Add the recorder's unsaved steps and LLM calls (no commit); return their counts."""
    if recorder is None:
        return 0, 0
    steps, calls = recorder.pending()
    for step in steps:
        session.add(
            AgentStep(
                agent_run_id=run_id,
                seq=step.seq,
                node=step.node,
                agent=step.agent,
                status=step.status,
                input_summary=step.input_summary,
                output_summary=step.output_summary,
                tool_calls=list(step.tool_calls),
                latency_ms=step.latency_ms,
                error=step.error,
            )
        )
    for call in calls:
        session.add(
            LLMCall(
                agent_run_id=run_id,
                seq=call.seq,
                provider=call.provider,
                model=call.model,
                purpose=call.purpose,
                prompt_sha=call.prompt_sha,
                response_sha=call.response_sha,
                tokens_in=call.tokens_in,
                tokens_out=call.tokens_out,
                latency_ms=call.latency_ms,
                cost_estimate=None,  # no pricing source: never estimated
                status=call.status,
                error_type=call.error_type,
            )
        )
    return len(steps), len(calls)


def _mark_saved(recorder: RunRecorder | None, saved: tuple[int, int]) -> None:
    if recorder is not None:
        recorder.mark_saved(*saved)


def _legacy_steps(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Steps of a run stored before migration 0005, derived from its lifecycle events."""
    prefix = "node '"
    return [
        {
            "seq": e["seq"],
            "node": str(e["detail"])[len(prefix) :].split("'", 1)[0],
            "agent": None,
            "status": "ok",
            "input_summary": None,
            "output_summary": None,
            "tool_calls": [],
            "latency_ms": None,
            "error": None,
        }
        for e in events
        if e["rule"] == "node_execution" and str(e["detail"]).startswith(prefix)
    ]


def build_trace(session: Session, run: AgentRun) -> dict[str, Any]:
    """The ``/trace`` payload of ``run`` (the caller has checked ownership)."""
    events = [
        {"seq": e.seq, "rule": e.rule, "severity": e.severity, "action": e.action,
         "detail": e.detail}
        for e in session.scalars(
            select(GuardrailEventRow)
            .where(GuardrailEventRow.agent_run_id == run.id)
            .order_by(GuardrailEventRow.seq)
        )
    ]
    step_rows = session.scalars(
        select(AgentStep).where(AgentStep.agent_run_id == run.id).order_by(AgentStep.seq)
    ).all()
    call_rows = session.scalars(
        select(LLMCall).where(LLMCall.agent_run_id == run.id).order_by(LLMCall.seq)
    ).all()
    steps = [
        {
            "seq": s.seq,
            "node": s.node,
            "agent": s.agent,
            "status": s.status,
            "input_summary": s.input_summary,
            "output_summary": s.output_summary,
            "tool_calls": list(s.tool_calls or []),
            "latency_ms": s.latency_ms,
            "error": s.error,
        }
        for s in step_rows
    ]
    calls = [
        {
            "seq": c.seq,
            "provider": c.provider,
            "model": c.model,
            "purpose": c.purpose,
            "status": c.status,
            "tokens_in": c.tokens_in,
            "tokens_out": c.tokens_out,
            "latency_ms": c.latency_ms,
        }
        for c in call_rows
    ]
    reported = [c for c in call_rows if c.tokens_in is not None or c.tokens_out is not None]
    usage = {
        "instrumented": bool(step_rows),
        "steps": len(step_rows),
        "steps_failed": sum(1 for s in step_rows if s.status == "error"),
        "llm_calls": len(call_rows),
        "llm_calls_failed": sum(1 for c in call_rows if c.status == "error"),
        "calls_without_usage": len(call_rows) - len(reported),
        "tokens_in": sum(c.tokens_in or 0 for c in reported),
        "tokens_out": sum(c.tokens_out or 0 for c in reported),
        "llm_latency_ms": sum(c.latency_ms or 0 for c in call_rows),
    }
    return {
        "run": {
            "id": str(run.id),
            "graph_version": run.graph_version,
            "status": run.status,
            "started_at": iso_utc_or_none(run.started_at),
            "ended_at": iso_utc_or_none(run.ended_at),
        },
        # Runs stored before migration 0005 have no agent_steps rows.
        "steps": steps if step_rows else _legacy_steps(events),
        "llm_calls": calls,
        "guardrail_events": events,
        "usage": usage,
    }


def dataset_sha256(dataset: CompanyDataset) -> str:
    """Content hash of a dataset (stored in ``analyses.input_snapshot``)."""
    return hashlib.sha256(
        json.dumps(dataset.model_dump(mode="json"), sort_keys=True).encode()
    ).hexdigest()


def _run_input_snapshot(
    requested: dict[str, Any] | None, dataset: CompanyDataset
) -> dict[str, Any]:
    """The input snapshot of the dataset handed to the graph at run start.

    ``create`` records the dataset hash when the request arrives; data can be
    appended before the background run loads it. The snapshot must describe what
    was analysed, so it is replaced here; a different request-time hash is kept
    as ``requested_dataset_sha256`` for traceability.
    """
    snapshot = dict(requested or {})
    actual = dataset_sha256(dataset)
    before = snapshot.get("dataset_sha256")
    snapshot["dataset_sha256"] = actual
    snapshot["period_count"] = len(dataset.periods)
    if before is not None and before != actual:
        snapshot["requested_dataset_sha256"] = before
    return snapshot


def _dataset_factory(dataset: CompanyDataset) -> Callable[[], CompanyDataset]:
    return lambda: dataset


def _resolve_weights(
    session: Session, weights_id: UUID | None
) -> tuple[dict[str, float] | None, str | None]:
    if weights_id is None:
        return None, None
    row = session.get(AggregationWeights, weights_id)
    if row is None:  # deleted after the request was accepted
        raise AppError(ErrorCode.NOT_FOUND, "weights not found")
    return {k: float(v) for k, v in row.weights.items()}, f"weights:{row.id}"


def _replace_events(session: Session, run_id: UUID, state: RiskState | None) -> None:
    session.execute(delete(GuardrailEventRow).where(GuardrailEventRow.agent_run_id == run_id))
    if state is None:
        return
    for event in state.guardrail_events:
        session.add(
            GuardrailEventRow(
                agent_run_id=run_id,
                seq=event.seq,
                rule=event.rule,
                severity=event.severity,
                action=event.action,
                detail=event.detail,
            )
        )


BAND_SOURCE_ANCHORS = "anchors"
BAND_SOURCE_EDGE_CASE = "edge_case"


def _band_source(metric: MetricResult) -> str | None:
    """How a metric's score was obtained (api.md ``band_source``).

    ``edge_case``: the frozen edge-case score was applied verbatim
    (risk-engine.md "Edge cases" column); ``anchors``: interpolated on the frozen
    band anchors; ``None``: not scored (missing/invalid input).
    """
    if metric.score is None:
        return None
    return BAND_SOURCE_EDGE_CASE if metric.forced_score is not None else BAND_SOURCE_ANCHORS


def _per_weight(sensitivity: SensitivityResult) -> dict[str, dict[str, float]]:
    """Composite score with each dimension's weight at -20% / +20%."""
    out: dict[str, dict[str, float]] = {}
    for scenario in sensitivity.scenarios:
        key = "plus20" if scenario.direction > 0 else "minus20"
        out.setdefault(scenario.perturbed_dimension, {})[key] = scenario.composite_score
    return out


#: Exact-equality tolerance between the run and the engine re-evaluation.
CONSISTENCY_TOLERANCE = 1e-9


def write_risk_results(session: Session, analysis: Analysis, state: RiskState) -> bool:
    """Persist ``risk_assessments`` and ``risk_factors`` for a finished run.

    The frozen run state keeps only metric scores, so the per-metric values,
    statuses and band sources come from re-evaluating the deterministic engine.
    Rows are written only when the result provably describes this run:

    - the stored dataset still hashes to ``input_snapshot.dataset_sha256``
      (the dataset the graph used; see ``_run_input_snapshot``);
    - the analysis's weights still resolve;
    - the re-evaluation reproduces the run exactly: the composite, the set of
      scored dimensions with every dimension score, and in each dimension the
      set of scored metrics with every metric score (``_first_mismatch``).

    All rows are built before anything is written, so a failure (any exception
    while loading, re-evaluating or building) writes nothing: it is logged and
    the method returns ``False``. ``/risks`` then reports ``detail_available:
    false``. The analysis status is never affected by this step.
    """
    try:
        rows = _build_risk_rows(session, analysis, state)
    except Exception:  # noqa: BLE001 - detail is optional; the run's result stands
        logger.exception("analysis %s: building risk detail failed; not persisted", analysis.id)
        return False
    if rows is None:
        return False
    session.execute(delete(RiskFactor).where(RiskFactor.analysis_id == analysis.id))
    session.execute(delete(RiskAssessment).where(RiskAssessment.analysis_id == analysis.id))
    session.add_all(rows)
    return True


def _first_mismatch(report: Any, state: RiskState) -> str | None:
    """The first difference between an engine re-evaluation and the run, or ``None``."""
    composite = state.composite
    score = report.composite.score
    if composite is None or score is None or abs(score - composite.score) > CONSISTENCY_TOLERANCE:
        return "composite score"
    engine_dimensions = {
        key: dim for key, dim in report.composite.dimensions.items() if dim.score is not None
    }
    if set(engine_dimensions) != set(state.dimension_scores):
        return "set of scored dimensions"
    for key, dim in sorted(engine_dimensions.items()):
        stored = state.dimension_scores[key]
        if abs(dim.score - stored.score) > CONSISTENCY_TOLERANCE:
            return f"dimension score '{key}'"
        engine_metrics = {m.metric_id: m.score for m in dim.metrics if m.score is not None}
        if set(engine_metrics) != set(stored.metric_scores):
            return f"set of scored metrics in '{key}'"
        for metric_id, metric_score in sorted(engine_metrics.items()):
            if abs(metric_score - stored.metric_scores[metric_id]) > CONSISTENCY_TOLERANCE:
                return f"metric score '{metric_id}'"
    return None


def _build_risk_rows(
    session: Session, analysis: Analysis, state: RiskState
) -> list[RiskAssessment | RiskFactor] | None:
    """Rows describing this run, or ``None`` when they cannot be shown to match it."""
    if state.composite is None:
        return None
    dataset = load_company(session, analysis.company_id)
    expected = (analysis.input_snapshot or {}).get("dataset_sha256")
    if dataset is None or dataset_sha256(dataset) != expected:
        logger.warning("analysis %s: input changed; risk detail not persisted", analysis.id)
        return None
    try:
        weights, _ = _resolve_weights(session, analysis.weights_id)
    except AppError:
        logger.warning("analysis %s: weights gone; risk detail not persisted", analysis.id)
        return None
    report = QuantitativeRiskEngine().evaluate_company(dataset, custom_weights=weights)
    mismatch = _first_mismatch(report, state)
    if mismatch is not None:
        logger.warning(
            "analysis %s: engine re-evaluation differs from the run (%s); not persisted",
            analysis.id,
            mismatch,
        )
        return None
    per_weight = _per_weight(report.sensitivity)
    rows: list[RiskAssessment | RiskFactor] = []
    for dimension_id, dimension in sorted(report.composite.dimensions.items()):
        if dimension.score is None:
            continue
        metrics = [
            {
                "formula_id": m.metric_id,
                "name": m.name,
                "value": m.value,
                "unit": m.unit,
                "score": m.score,
                "severity": str(m.severity) if m.severity is not None else None,
                "status": str(m.status),
                "band_source": _band_source(m),
                "contribution": m.contribution_to_dimension if m.score is not None else None,
            }
            for m in dimension.metrics
        ]
        rows.append(
            RiskAssessment(
                analysis_id=analysis.id,
                dimension=dimension_id,
                score=dimension.score,
                metric_scores={
                    "metrics": metrics,
                    "weight_sensitivity": per_weight.get(dimension_id),
                },
                method_version=report.registry_version,
            )
        )
        rows.extend(
            RiskFactor(
                analysis_id=analysis.id,
                dimension=dimension_id,
                factor=m.name,
                value=m.value,
                score=m.score,
                severity=str(m.severity) if m.severity is not None else None,
                explanation=m.message or f"{m.name} scored {m.score:.1f}/100 ({_band_source(m)})",
                formula_id=m.metric_id,
            )
            for m in dimension.metrics
            if m.score is not None
        )
    return rows


def _outcome_error(outcome: RunOutcome) -> dict[str, Any] | None:
    if outcome.status != "failed":
        return None
    if outcome.error is not None:
        return {
            "code": outcome.error,
            "message": outcome.error_detail or "run failed",
            "details": {},
        }
    state = outcome.state
    data = state.data if state is not None else None
    if data is not None and (data.blocked or data.required_pct < 70.0):
        return {
            "code": ErrorCode.DATA_COVERAGE_LOW,
            "message": "the company's data failed the coverage/validation gate",
            "details": {"required_pct": data.required_pct, "blocked": data.blocked},
        }
    return {"code": ErrorCode.RUN_STATE_INVALID, "message": "run failed", "details": {}}


def recover_orphaned_analyses(session_factory: SessionFactory) -> int:
    """Startup: fail analyses a previous process left ``pending``/``running``.

    Each analysis is recovered in ONE transaction: its status change, its ``failed`` event and
    the cancellation of its own run-origin ``awaiting_confirmation`` scenarios commit together
    or not at all (the conditional ``recover`` transition: one that already finished is left
    alone, and then nothing of it is touched). Everything that was only in memory is gone, so
    the event's ``journal`` says ``recovered`` and omits completeness. Standalone scenarios are
    never touched, and no confirmation audit entry is written.
    """
    try:
        with session_factory() as session:
            orphan_ids = list(
                session.scalars(
                    select(Analysis.id).where(Analysis.status.in_(("pending", "running")))
                )
            )
        error = {
            "code": ErrorCode.RUN_STATE_INVALID,
            "message": "the server restarted while this analysis was in progress",
            "details": {},
        }
        recovered = 0
        for analysis_id in orphan_ids:

            def build(
                s: Session, _include: bool, analysis_id: UUID = analysis_id
            ) -> TransitionResult:
                result = apply_transition(
                    s,
                    RECOVER,
                    analysis_id,
                    error=error,
                    payload={
                        "error": {"code": error["code"], "message": error["message"]},
                        "journal": recovery_journal(s, analysis_id),
                    },
                )
                if result.won:
                    # same transaction: no window where the analysis is failed but its run
                    # scenario still awaits a confirmation nothing could ever give
                    s.execute(
                        update(Scenario)
                        .where(
                            Scenario.analysis_id == analysis_id,
                            Scenario.origin == "run",
                            Scenario.status == "awaiting_confirmation",
                        )
                        .values(status="cancelled", updated_at=_now())
                    )
                return result

            try:
                if commit_transition(session_factory, build).result.won:
                    recovered += 1
            except SQLAlchemyError:
                logger.exception("could not recover analysis %s", analysis_id)
        try:
            with session_factory() as session:
                # Safety net, not the primary path: a run-origin scenario can only be confirmed
                # while its run is paused in memory, and no graph is paused in a freshly started
                # process, so any run-origin scenario still ``awaiting_confirmation`` at startup is
                # dead. This repairs rows an earlier version left behind for analyses it had
                # already failed. Standalone scenarios do not depend on a paused run and are
                # untouched. Its failure never changes the count of analyses recovered above.
                session.execute(
                    update(Scenario)
                    .where(Scenario.origin == "run", Scenario.status == "awaiting_confirmation")
                    .values(status="cancelled", updated_at=_now())
                )
                session.commit()
        except SQLAlchemyError:
            logger.exception("could not sweep stale run scenarios at startup")
        return recovered
    except SQLAlchemyError:
        logger.warning("could not check for orphaned analyses (schema not migrated?)")
        return 0


# --- request-side service ---------------------------------------------------------------------


class AnalysisService:
    """Ownership-checked analysis and scenario operations for one request session."""

    def __init__(self, session: Session) -> None:
        self.session = session

    # lookup ---------------------------------------------------------------------------------

    def owned_analysis(self, analysis_id: str, user_id: UUID) -> Analysis:
        analysis = self._get(Analysis, analysis_id)
        if analysis is None or not self._owns_company(analysis.company_id, user_id):
            raise AppError(ErrorCode.NOT_FOUND, "analysis not found")
        return analysis

    def owned_scenario(self, scenario_id: str, user_id: UUID) -> tuple[Scenario, Analysis]:
        scenario = self._get(Scenario, scenario_id)
        if scenario is None:
            raise AppError(ErrorCode.NOT_FOUND, "scenario not found")
        analysis = self.session.get(Analysis, scenario.analysis_id)
        if analysis is None or not self._owns_company(analysis.company_id, user_id):
            raise AppError(ErrorCode.NOT_FOUND, "scenario not found")
        return scenario, analysis

    def _get(self, model: Any, raw_id: str) -> Any:
        try:
            return self.session.get(model, UUID(raw_id))
        except (ValueError, AttributeError):
            return None

    def _owns_company(self, company_id: UUID, user_id: UUID) -> bool:
        company = self.session.get(Company, company_id)
        return company is not None and company.user_id == user_id

    def latest_run(self, analysis: Analysis) -> AgentRun | None:
        return self.session.scalars(
            select(AgentRun)
            .where(AgentRun.analysis_id == analysis.id)
            .order_by(AgentRun.started_at.desc())
            .limit(1)
        ).first()

    def final_state(self, analysis: Analysis) -> RiskState | None:
        run = self.latest_run(analysis)
        if run is None or run.final_state is None:
            return None
        return RiskState.model_validate(run.final_state)

    def risk_assessments(self, analysis: Analysis) -> list[RiskAssessment]:
        return list(
            self.session.scalars(
                select(RiskAssessment)
                .where(RiskAssessment.analysis_id == analysis.id)
                .order_by(RiskAssessment.dimension)
            )
        )

    def risk_factors(self, analysis: Analysis) -> list[RiskFactor]:
        return list(
            self.session.scalars(
                select(RiskFactor)
                .where(RiskFactor.analysis_id == analysis.id)
                .order_by(RiskFactor.score.desc(), RiskFactor.id)
            )
        )

    def pending_scenario(self, analysis: Analysis) -> Scenario | None:
        return self.session.scalars(
            select(Scenario).where(
                Scenario.analysis_id == analysis.id,
                Scenario.status == "awaiting_confirmation",
            )
        ).first()

    def list_scenarios(
        self, analysis: Analysis, *, limit: int, offset: int
    ) -> tuple[int, list[Scenario]]:
        """The analysis's stored scenarios, newest first (both origins, every status).

        Read-only. The caller has already checked ownership of ``analysis``; scenarios of
        other analyses are never selected.
        """
        total = self.session.scalar(
            select(func.count()).select_from(Scenario).where(Scenario.analysis_id == analysis.id)
        )
        rows = self.session.scalars(
            select(Scenario)
            .where(Scenario.analysis_id == analysis.id)
            .order_by(Scenario.created_at.desc(), Scenario.id)
            .limit(limit)
            .offset(offset)
        ).all()
        return int(total or 0), list(rows)

    def list_for_company(
        self, company: Company, *, limit: int, offset: int
    ) -> tuple[int, list[Analysis]]:
        total = self.session.scalar(
            select(func.count()).select_from(Analysis).where(Analysis.company_id == company.id)
        )
        rows = self.session.scalars(
            select(Analysis)
            .where(Analysis.company_id == company.id)
            .order_by(Analysis.created_at.desc(), Analysis.id)
            .limit(limit)
            .offset(offset)
        ).all()
        return int(total or 0), list(rows)

    # create ---------------------------------------------------------------------------------

    def create(self, company: Company, request: Any, actor: UUID) -> Analysis:
        """Validate and store a ``pending`` analysis (the caller schedules the run)."""
        periods = self.session.scalar(
            select(func.count())
            .select_from(FinancialPeriod)
            .where(FinancialPeriod.company_id == company.id)
        )
        if not periods:
            raise AppError(
                ErrorCode.DATA_COVERAGE_LOW,
                "the company has no financial periods to analyse",
                {"missing": ["all periods"]},
            )
        weights_id = self._weights_id(request.weights_id, actor)
        scenario_request, scenario_row = self._scenario(request.scenario)
        settings = get_settings()
        run_config = RunConfig(
            include_ml=request.include_ml,
            weights_id=str(weights_id) if weights_id else None,
            seed=request.seed,
            scenario_request=scenario_request,
            # Guardrail 13: RUN_BUDGET_TOKENS / RUN_TIMEOUT_SECONDS as configured when the analysis
            # is created; stored with it, so the run keeps the limits it was started under.
            budgets=RunBudgets(
                tokens=settings.run_budget_tokens, timeout_seconds=settings.run_timeout_seconds
            ),
            versions={"graph": GRAPH_VERSION, "registry": REGISTRY_VERSION},
        )
        dataset = load_company(self.session, company.id)
        snapshot = dataset_sha256(dataset) if dataset is not None else None
        analysis = Analysis(
            company_id=company.id,
            status="pending",
            config={
                "request": request.model_dump(mode="json"),
                "run_config": run_config.model_dump(mode="json"),
            },
            weights_id=weights_id,
            seed=request.seed,
            engine_version=ENGINE_VERSION,
            registry_version=REGISTRY_VERSION,
            graph_version=GRAPH_VERSION,
            input_snapshot={"dataset_sha256": snapshot, "period_count": int(periods)},
        )
        self.session.add(analysis)
        self.session.flush()
        if scenario_row is not None:
            scenario_row.analysis_id = analysis.id
            self.session.add(scenario_row)
        record_audit(
            self.session,
            actor=str(actor),
            action="analysis.create",
            object_type="analysis",
            object_id=str(analysis.id),
            payload={"company_id": str(company.id), "scenario_mode": request.scenario.mode},
        )
        self.session.commit()
        return analysis

    def _weights_id(self, raw: str | None, user_id: UUID) -> UUID | None:
        """Resolve ``weights_id``: only the user's own sets or shared defaults."""
        if raw is None:
            return None
        row = self._get(AggregationWeights, raw)
        usable = row is not None and (
            row.created_by in (None, user_id) or bool(row.is_default)
        )
        if not usable:
            raise AppError(ErrorCode.NOT_FOUND, "weights not found", {"weights_id": raw})
        return row.id

    def _scenario(self, spec: Any) -> tuple[ScenarioRequest, Scenario | None]:
        """Map the API scenario onto the graph's request; params/preset are validated now."""
        if spec.mode == "none":
            return ScenarioRequest(kind="none"), None
        if spec.mode == "text":
            return ScenarioRequest(kind="text", text=spec.text), None
        if spec.mode == "preset":
            validated = get_preset(spec.preset_id)  # unknown id -> AppError NOT_FOUND
            scenario_type = "preset"
        else:
            validated = validate_params(spec.params, origin=ScenarioOrigin.FORM)
            scenario_type = "form"
        params = validated.params.model_dump(mode="json")
        row = Scenario(
            name=str(params.get("name") or "") or None,
            type=scenario_type,
            params=params,
            translation=None,
            status="validated",
            clamped=list(validated.clamped),
        )
        return ScenarioRequest(kind="params", params=params), row

    # cancel / confirm -------------------------------------------------------------------------

    def cancel(self, analysis: Analysis, runner: AnalysisRunner, actor: UUID) -> Analysis:
        """Cancel a pending analysis or one paused for scenario confirmation (never a running one).

        The paused run is claimed first (the same pop resume uses), so exactly one of cancel and
        resume wins in this process; the conditional transitions decide again in the database.
        The status change and the ``cancelled`` event commit together.
        """
        invalid = AppError(
            ErrorCode.RUN_STATE_INVALID,
            "only a pending analysis, or one awaiting scenario confirmation, can be cancelled",
            {"status": analysis.status},
        )
        claimed: _PausedRun | None = None
        run_id: UUID | None = None
        if analysis.status == "pending":
            spec = CANCEL_PENDING
        elif analysis.status == "running" and runner.has_paused(analysis.id):
            claimed = runner.claim_paused(analysis.id)
            if claimed is None:
                raise invalid  # resume claimed the paused run first
            spec = CANCEL_PAUSED
            run_id = claimed.run_id
        else:
            raise invalid
        progress = claimed.progress if claimed is not None else None
        carried: list[EventDraft] = []

        def build(s: Session, include: bool) -> TransitionResult:
            carried.clear()
            if include and progress is not None:
                carried.extend(progress.pending_drafts())
            result = apply_transition(
                s,
                spec,
                analysis.id,
                run_id=run_id,
                payload={"journal": _journal_meta(progress, include)},
                progress=carried,
            )
            if not result.won:
                return result
            # Only the run's own pending scenario; standalone ones are independent.
            s.execute(
                update(Scenario)
                .where(
                    Scenario.analysis_id == analysis.id,
                    Scenario.origin == "run",
                    Scenario.status == "awaiting_confirmation",
                )
                .values(status="cancelled", updated_at=_now())
            )
            record_audit(
                s,
                actor=str(actor),
                action="analysis.cancel",
                object_type="analysis",
                object_id=str(analysis.id),
            )
            return result

        try:
            outcome = commit_transition(
                cast("SessionFactory", lambda: _Borrowed(self.session)), build
            )
        except Exception:
            if claimed is not None:  # nothing was committed: the run stays resumable
                runner.restore_paused(analysis.id, claimed)
            raise
        if progress is not None:
            progress.close()
        if not outcome.result.won:
            # Another terminal transition won (e.g. recovery); a lost claim is not restored.
            self.session.refresh(analysis)
            raise AppError(
                ErrorCode.RUN_STATE_INVALID,
                invalid.message,
                {"status": outcome.result.current_status},
            )
        self.session.refresh(analysis)
        return analysis

    # scenarios added to an existing analysis (M8 P1) -------------------------------------------

    def create_standalone_scenario(
        self, analysis: Analysis, payload: Any, actor: UUID
    ) -> Scenario:
        """Add a scenario to a finished analysis without touching its run or results.

        ``params``: validated now (``validated``). ``text``: translated with the same
        bounded retries as the graph, stored ``awaiting_confirmation`` (FD-3); it must
        be confirmed before a stress test can use it. Nothing is re-run.
        """
        if analysis.status not in ("completed", "needs_review"):
            raise AppError(
                ErrorCode.RUN_STATE_INVALID,
                "scenarios can be added only to a completed or needs_review analysis",
                {"status": analysis.status},
            )
        if payload.mode == "params":
            validated = validate_params(payload.params, origin=ScenarioOrigin.FORM)
            params = validated.params.model_dump(mode="json")
            row = Scenario(
                analysis_id=analysis.id,
                name=str(params.get("name") or "") or None,
                type="form",
                params=params,
                translation=None,
                status="validated",
                clamped=list(validated.clamped),
                origin="standalone",
            )
        else:
            model = get_chat_model()
            if model is None:
                raise AppError(
                    ErrorCode.RUN_STATE_INVALID,
                    "AI scenario translation is unavailable: no LLM is configured; "
                    "use mode 'params' instead",
                )
            outcome = translate_text(payload.text, model)
            if outcome.validated is None:
                if outcome.failure == "rejected":
                    raise AppError(
                        outcome.code or ErrorCode.SCENARIO_OUT_OF_BOUNDS,
                        "the translated scenario failed validation",
                        {"detail": outcome.detail},
                    )
                raise AppError(
                    ErrorCode.RUN_STATE_INVALID,
                    "AI scenario translation is unavailable right now; try again or use "
                    "mode 'params'",
                    {"detail": outcome.detail},
                )
            translated = outcome.validated
            params = translated.params.model_dump(mode="json")
            row = Scenario(
                analysis_id=analysis.id,
                name=str(params.get("name") or "") or None,
                type="ai",
                source_text=payload.text,
                params=params,
                translation={"mapping_notes": list(translated.mapping_notes)},
                status="awaiting_confirmation",
                clamped=list(translated.clamped),
                origin="standalone",
            )
        self.session.add(row)
        self.session.flush()
        record_audit(
            self.session,
            actor=str(actor),
            action="scenario.create",
            object_type="scenario",
            object_id=str(row.id),
            payload={"analysis_id": str(analysis.id), "mode": payload.mode},
        )
        self.session.commit()
        return row

    # confirm / cancel (both origins) -----------------------------------------------------------

    def _require_paused_run(self, scenario: Scenario, analysis: Analysis, runner: Any) -> None:
        if scenario.origin == "run" and (
            analysis.status != "running" or not runner.has_paused(analysis.id)
        ):
            raise AppError(
                ErrorCode.RUN_STATE_INVALID,
                "the paused run for this scenario is no longer available",
                {"analysis_status": analysis.status},
            )

    def _transition(self, scenario: Scenario, **values: Any) -> None:
        """Move an awaiting scenario to a final state in ONE conditional UPDATE.

        Only one of several concurrent or repeated requests can match
        ``status = 'awaiting_confirmation'``; every other one gets 409.
        """
        result = self.session.execute(
            update(Scenario)
            .where(Scenario.id == scenario.id, Scenario.status == "awaiting_confirmation")
            .values(updated_at=_now(), **values)
        )
        if result.rowcount != 1:  # type: ignore[attr-defined]
            self.session.rollback()
            raise AppError(
                ErrorCode.RUN_STATE_INVALID,
                "scenario is not awaiting confirmation (already confirmed or cancelled)",
            )

    def confirm(
        self, scenario: Scenario, analysis: Analysis, runner: AnalysisRunner, actor: UUID
    ) -> dict[str, Any] | None:
        """Revalidate the stored (shown) params and validate the scenario.

        Returns the resume decision for a run-origin scenario (the caller schedules
        the resume), or ``None`` for a standalone scenario (nothing is resumed).
        """
        if scenario.status != "awaiting_confirmation":
            raise AppError(
                ErrorCode.RUN_STATE_INVALID,
                "scenario is not awaiting confirmation (already confirmed or cancelled)",
                {"status": scenario.status},
            )
        self._require_paused_run(scenario, analysis, runner)
        notes = list((scenario.translation or {}).get("mapping_notes") or [])
        pending = validate_params(
            scenario.params,
            origin=ScenarioOrigin.AI,
            mapping_notes=notes,
            source_text=scenario.source_text or "",
        )
        confirmed = confirm_scenario(pending)
        params = confirmed.params.model_dump(mode="json")
        clamped = list(confirmed.clamped)
        self._transition(scenario, status="validated", params=params, clamped=clamped)
        record_audit(
            self.session,
            actor=str(actor),
            action="scenario.confirm",
            object_type="scenario",
            object_id=str(scenario.id),
            payload={"analysis_id": str(analysis.id), "origin": scenario.origin},
        )
        self.session.commit()
        self.session.refresh(scenario)
        if scenario.origin == "standalone":
            return None
        return {"decision": "confirm", "params": params, "mapping_notes": notes}

    def cancel_scenario(
        self, scenario: Scenario, analysis: Analysis, runner: AnalysisRunner, actor: UUID
    ) -> str | None:
        """Cancel an awaiting scenario; returns the resume decision for a run-origin one."""
        if scenario.status != "awaiting_confirmation":
            raise AppError(
                ErrorCode.RUN_STATE_INVALID,
                "scenario is not awaiting confirmation (already confirmed or cancelled)",
                {"status": scenario.status},
            )
        self._require_paused_run(scenario, analysis, runner)
        self._transition(scenario, status="cancelled")
        record_audit(
            self.session,
            actor=str(actor),
            action="scenario.cancel",
            object_type="scenario",
            object_id=str(scenario.id),
            payload={"analysis_id": str(analysis.id), "origin": scenario.origin},
        )
        self.session.commit()
        self.session.refresh(scenario)
        return None if scenario.origin == "standalone" else "cancel"


def delete_company_analyses(session: Session, company_id: UUID) -> None:
    """Delete a company's analyses and everything hanging off them (no commit).

    Explicit child deletes keep this correct on SQLite, where foreign-key
    cascades are not enforced by default.
    """
    analysis_ids = select(Analysis.id).where(Analysis.company_id == company_id)
    run_ids = select(AgentRun.id).where(AgentRun.analysis_id.in_(analysis_ids))
    session.execute(delete(GuardrailEventRow).where(GuardrailEventRow.agent_run_id.in_(run_ids)))
    session.execute(delete(AgentStep).where(AgentStep.agent_run_id.in_(run_ids)))
    session.execute(delete(LLMCall).where(LLMCall.agent_run_id.in_(run_ids)))
    session.execute(delete(AgentRun).where(AgentRun.analysis_id.in_(analysis_ids)))
    session.execute(delete(Explanation).where(Explanation.analysis_id.in_(analysis_ids)))
    # The progress journal (Stage 4C): explicit, because SQLite does not enforce the cascade.
    session.execute(delete(RunEvent).where(RunEvent.analysis_id.in_(analysis_ids)))
    session.execute(
        delete(StressComparison).where(StressComparison.analysis_id.in_(analysis_ids))
    )
    session.execute(delete(SimulationRun).where(SimulationRun.analysis_id.in_(analysis_ids)))
    session.execute(delete(Scenario).where(Scenario.analysis_id.in_(analysis_ids)))
    session.execute(delete(RiskFactor).where(RiskFactor.analysis_id.in_(analysis_ids)))
    session.execute(delete(RiskAssessment).where(RiskAssessment.analysis_id.in_(analysis_ids)))
    session.execute(delete(Analysis).where(Analysis.company_id == company_id))
