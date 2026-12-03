"""The run progress journal (Stage 4C-1): persistent, ordered, idempotent progress events.

``run_events`` is a *derived, live view* of an analysis. The canonical record of a run stays
``agent_steps``, ``llm_calls`` and ``guardrail_events``; nothing here changes how or when those
are saved. This module is the foundation only: it is not connected to the service, the API or the
graph yet (the recorder hooks are inert without a sink).

Design (approved plan, Stage 4C):

- **Per-analysis sequence.** ``seq`` starts at 0 and is allocated as ``MAX(seq)+1`` *inside the
  analysis row's lock*, so two writers can never allocate the same number and events commit in
  ``seq`` order:

  * PostgreSQL: ``SELECT ... FOR UPDATE`` on the analysis row. A concurrent writer blocks until the
    first commits; its later ``MAX`` statement then sees the committed rows (READ COMMITTED).
  * SQLite: a no-op ``UPDATE`` of the analysis row opens the transaction and takes the database
    write lock *before* ``MAX`` runs. (With the ``sqlite3`` driver a plain ``SELECT`` does not
    open a transaction, so a bare ``MAX`` followed by an ``INSERT`` would race.)

  The unique indexes on ``(analysis_id, seq)`` and ``(analysis_id, source_key)`` are only the
  backstop. A violation or a lock error rolls the *whole* transaction back and the unit of work is
  retried from the start (no savepoints), so a rolled-back attempt consumes no ``seq``.
- **Idempotency.** Every progress event carries a ``source_key`` (``<run_id>:<n>``). Before an
  insert the keys already committed are looked up and skipped, so retrying after an ambiguous
  commit (committed, but the acknowledgement was lost) cannot duplicate an event.
- **Terminal transitions: the first one wins.** ``apply_transition`` runs one *conditional* UPDATE
  of the analysis row as the first statement of its transaction (``WHERE status IN (<sources>)``),
  with per-transition source guards. ``rowcount == 1``: the transaction continues (run row,
  buffered events, the single terminal event with ``source_key = 'terminal'``) and the caller
  commits. ``rowcount == 0``: another transition already won; the transaction is rolled back,
  nothing is written, and the result says which status is current. A terminal status therefore
  can never be overwritten, and the terminal event exists if and only if its transition won.
- **The sink never raises into the graph.** ``RunProgress.emit``/``flush`` swallow and count every
  failure. Events are buffered in memory (cap 2,000) and flushed in batches; nothing is discarded
  silently: discards are counted and reported as a ``progress_gap`` marker and in the terminal
  event's ``journal`` metadata. A ``progress_gap`` is an ordinary buffered event: it is *not*
  guaranteed to be persisted if the process crashes before the next successful flush.

What survives a crash: only committed rows. Buffered events, the in-memory counters and a not yet
flushed gap marker are lost, and cannot be reconstructed.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, cast

from sqlalchemy import exists, func, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.exc import DBAPIError, IntegrityError, InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from sqlalchemy.orm import Session

from backend.database.models import AgentRun, Analysis, RunEvent

logger = logging.getLogger(__name__)

SessionFactory = Callable[[], Session]

# --- vocabulary ------------------------------------------------------------------------------

#: Best-effort events: buffered, flushed in batches, never fail a run.
PROGRESS_TYPES = frozenset(
    {
        "node_started",
        "node_completed",
        "node_interrupted",
        "guardrail_event",
        "llm_call",
        "paused",
        "resumed",
        "progress_gap",
    }
)
#: Lifecycle event that is not terminal (written in the status transaction).
LIFECYCLE_TYPES = frozenset({"run_started"})
#: Terminal events: exactly one per analysis, written with the status change.
TERMINAL_TYPES = frozenset({"completed", "failed", "cancelled"})
EVENT_TYPES = PROGRESS_TYPES | LIFECYCLE_TYPES | TERMINAL_TYPES

#: Terminal analysis statuses (immutable once committed).
TERMINAL_STATUSES = frozenset({"completed", "needs_review", "failed", "cancelled"})
TERMINAL_SOURCE_KEY = "terminal"
START_SOURCE_KEY = "run_started"

MAX_PAYLOAD_BYTES = 32_768
BUFFER_CAP = 2_000
#: Progress flush: attempts per batch and the sleeps between them.
FLUSH_ATTEMPTS = 3
FLUSH_BACKOFF = (0.05, 0.2)
#: Consecutive failed flush calls (each already made FLUSH_ATTEMPTS attempts) that degrade the sink.
DEGRADE_AFTER = 5
PROBE_INTERVAL_SECONDS = 10.0
#: Terminal transaction: attempts per transaction and the sleeps between them.
TERMINAL_ATTEMPTS = 5
TERMINAL_BACKOFF = (0.2, 0.5, 1.0, 3.0)

_NODE_STATUSES = frozenset({"ok", "error"})
_COMPLETED_STATUSES = frozenset({"completed", "needs_review"})
#: Keys each type must carry (a light check of the api.md contract fields).
_REQUIRED_KEYS: dict[str, tuple[str, ...]] = {
    "node_started": ("node",),
    "node_completed": ("node", "status"),
    "node_interrupted": ("node",),
    "guardrail_event": ("rule", "severity", "action", "detail"),
    "llm_call": ("purpose", "status"),
    "progress_gap": ("dropped",),
    "completed": ("status",),
    "failed": ("error",),
}


class InvalidEvent(ValueError):
    """An event that cannot be stored (unknown type, bad payload); never retried."""


class ProgressInsertError(Exception):
    """A non-retryable failure while inserting *buffered progress* inside a terminal transaction.

    The terminal transaction is then rerun once without the buffered events (they are reported as
    unflushed), so a bad progress event can never prevent a terminal status.
    """


class JournalInconsistency(RuntimeError):
    """A terminal event exists although its transition just won (should be impossible)."""


@dataclass(frozen=True)
class EventDraft:
    type: str
    payload: dict[str, Any]
    source_key: str | None = None


def make_draft(
    event_type: str, payload: Mapping[str, Any] | None = None, source_key: str | None = None
) -> EventDraft:
    """Validate an event and return its draft (a deep, JSON-normalised copy of ``payload``)."""
    if event_type not in EVENT_TYPES:
        raise InvalidEvent(f"unknown event type {event_type!r}")
    if payload is None:
        payload = {}
    if not isinstance(payload, Mapping):
        raise InvalidEvent("payload must be a mapping")
    try:
        encoded = json.dumps(payload, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise InvalidEvent(f"payload is not JSON-serialisable: {type(exc).__name__}") from None
    if len(encoded.encode("utf-8")) > MAX_PAYLOAD_BYTES:
        raise InvalidEvent(f"payload exceeds {MAX_PAYLOAD_BYTES} bytes")
    data: dict[str, Any] = json.loads(encoded)
    missing = [key for key in _REQUIRED_KEYS.get(event_type, ()) if key not in data]
    if missing:
        raise InvalidEvent(f"{event_type} payload lacks {missing}")
    if event_type == "node_completed" and data["status"] not in _NODE_STATUSES:
        raise InvalidEvent("node_completed status must be 'ok' or 'error'")
    if event_type == "completed" and data["status"] not in _COMPLETED_STATUSES:
        raise InvalidEvent("completed status must be 'completed' or 'needs_review'")
    if event_type == "failed" and not (
        isinstance(data["error"], dict) and {"code", "message"} <= set(data["error"])
    ):
        raise InvalidEvent("failed error must carry code and message")
    if event_type in TERMINAL_TYPES:
        if source_key not in (None, TERMINAL_SOURCE_KEY):
            raise InvalidEvent("a terminal event always uses the key 'terminal'")
        source_key = TERMINAL_SOURCE_KEY
    elif source_key in (TERMINAL_SOURCE_KEY,):
        raise InvalidEvent("the key 'terminal' is reserved for terminal events")
    return EventDraft(event_type, data, source_key)


def is_retryable(exc: BaseException) -> bool:
    """Whether re-running the whole unit of work in a fresh transaction can succeed.

    Lock timeouts, lost connections, serialization failures, deadlocks and a pool timeout are
    transient. An ``IntegrityError`` on ``(analysis_id, seq)``/``source_key`` is resolved by
    allocating again. Anything else (a data error, a programming error) is not.
    """
    return isinstance(exc, OperationalError | InterfaceError | PoolTimeoutError | IntegrityError)


# --- sequence allocation and the analysis lock --------------------------------------------------


def lock_analysis(session: Session, analysis_id: Any) -> str | None:
    """Take the per-analysis mutex and return the analysis' status (``None``: no such analysis).

    PostgreSQL: row lock. SQLite: the no-op UPDATE opens the transaction and takes the database
    write lock before any later statement of the unit of work reads the maximum ``seq``.
    ``updated_at`` is assigned to itself so the model's ``onupdate`` does not fire.
    """
    if session.get_bind().dialect.name == "postgresql":
        return session.execute(
            select(Analysis.status).where(Analysis.id == analysis_id).with_for_update()
        ).scalar_one_or_none()
    session.execute(
        update(Analysis)
        .where(Analysis.id == analysis_id)
        .values(status=Analysis.status, updated_at=Analysis.updated_at)
        .execution_options(synchronize_session=False)
    )
    return session.execute(
        select(Analysis.status).where(Analysis.id == analysis_id)
    ).scalar_one_or_none()


@dataclass(frozen=True)
class AppendResult:
    written: tuple[int, ...]  # seqs of the rows inserted by this call
    duplicates: int  # drafts skipped because their source_key was already committed
    closed: bool  # the analysis is terminal (or missing): nothing was written


def _chunks(items: Sequence[str], size: int = 400) -> Iterable[Sequence[str]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


def _insert_events(
    session: Session, analysis_id: Any, drafts: Sequence[EventDraft]
) -> tuple[list[int], int]:
    """Allocate ``seq`` and insert ``drafts`` in order. The caller holds the analysis lock.

    Returns the allocated seqs and the number of drafts skipped as already committed or repeated
    inside the batch.
    """
    if not drafts:
        return [], 0
    keys = [d.source_key for d in drafts if d.source_key is not None]
    committed: set[str] = set()
    for chunk in _chunks(keys):
        committed.update(
            session.scalars(
                select(RunEvent.source_key).where(
                    RunEvent.analysis_id == analysis_id, RunEvent.source_key.in_(chunk)
                )
            )
        )
    fresh: list[EventDraft] = []
    seen: set[str] = set()
    for draft in drafts:
        if draft.source_key is not None:
            if draft.source_key in committed or draft.source_key in seen:
                continue
            seen.add(draft.source_key)
        fresh.append(draft)
    skipped = len(drafts) - len(fresh)
    if not fresh:
        return [], skipped
    last = session.scalar(select(func.max(RunEvent.seq)).where(RunEvent.analysis_id == analysis_id))
    next_seq = 0 if last is None else int(last) + 1
    seqs: list[int] = []
    for offset, draft in enumerate(fresh):
        session.add(
            RunEvent(
                analysis_id=analysis_id,
                seq=next_seq + offset,
                type=draft.type,
                payload=draft.payload,
                source_key=draft.source_key,
            )
        )
        seqs.append(next_seq + offset)
    session.flush()  # surface a unique violation here, inside the caller's unit of work
    return seqs, skipped


def append_events(session: Session, analysis_id: Any, drafts: Sequence[EventDraft]) -> AppendResult:
    """Append progress/lifecycle events to an *open* analysis in the caller's transaction.

    Takes the per-analysis lock, refuses (``closed=True``, nothing written) once the analysis is
    terminal so the terminal event stays the last event, then allocates ``seq`` and inserts
    idempotently. Does not commit. Terminal events are written only by ``apply_transition``.
    """
    for draft in drafts:
        if draft.type in TERMINAL_TYPES:
            raise ValueError("terminal events are written only by apply_transition")
    status = lock_analysis(session, analysis_id)
    if status is None or status in TERMINAL_STATUSES:
        return AppendResult((), 0, closed=True)
    seqs, skipped = _insert_events(session, analysis_id, drafts)
    return AppendResult(tuple(seqs), skipped, closed=False)


# --- transitions ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class TransitionSpec:
    """One named transition with its own source guards (analysis, and optionally run)."""

    name: str
    sources: tuple[str, ...]  # analysis statuses the transition may start from
    targets: tuple[str, ...]  # analysis statuses it may produce
    event_type: str
    #: Required run status (the run id is then mandatory). ``None``: no run guard.
    run_sources: tuple[str, ...] | None = None
    #: New run status (``"="``: the analysis' new status). ``None``: the run row is not touched.
    run_to: str | None = None


#: pending -> running. The caller creates the run row in the same transaction.
START = TransitionSpec("start", ("pending",), ("running",), "run_started")
#: pending -> failed before any run exists (e.g. the weights could not be resolved).
REJECT_AT_START = TransitionSpec("reject_at_start", ("pending",), ("failed",), "failed")
COMPLETE = TransitionSpec(
    "complete",
    ("running",),
    ("completed", "needs_review"),
    "completed",
    run_sources=("running",),
    run_to="=",
)
FAIL = TransitionSpec("fail", ("running",), ("failed",), "failed", run_to="failed")
CANCEL_PENDING = TransitionSpec("cancel_pending", ("pending",), ("cancelled",), "cancelled")
#: A run paused for scenario confirmation is an analysis that is ``running`` whose run row is
#: ``awaiting_confirmation``. ``awaiting_confirmation`` is not an analysis status.
CANCEL_PAUSED = TransitionSpec(
    "cancel_paused",
    ("running",),
    ("cancelled",),
    "cancelled",
    run_sources=("awaiting_confirmation",),
    run_to="cancelled",
)
RECOVER = TransitionSpec("recover", ("pending", "running"), ("failed",), "failed")

_RUN_TERMINAL = frozenset({"completed", "needs_review", "failed", "cancelled"})


@dataclass(frozen=True)
class TransitionResult:
    won: bool
    #: The analysis status after the transition (won) or the status that beat it (lost).
    current_status: str | None
    event_seq: int | None = None  # seq of the transition's own event
    progress_seqs: tuple[int, ...] = field(default_factory=tuple)


def _rowcount(result: Any) -> int:
    return int(cast("CursorResult[Any]", result).rowcount)


def _current_status(session: Session, analysis_id: Any) -> str | None:
    return session.execute(
        select(Analysis.status).where(Analysis.id == analysis_id)
    ).scalar_one_or_none()


def apply_transition(
    session: Session,
    spec: TransitionSpec,
    analysis_id: Any,
    *,
    new_status: str | None = None,
    run_id: Any = None,
    error: dict[str, Any] | None = None,
    payload: Mapping[str, Any] | None = None,
    progress: Sequence[EventDraft] = (),
    now: datetime | None = None,
) -> TransitionResult:
    """Apply ``spec`` in the caller's transaction (no commit); the first transition wins.

    It must be the **first write** of the caller's transaction: on a lost transition the whole
    session transaction is rolled back (as ``AnalysisService._transition`` does for scenarios).
    On a win the analysis row (and the run row, when the spec names one) are updated and the
    buffered ``progress`` events plus the transition's event are inserted; the caller commits.

    Raises ``ProgressInsertError`` for a non-retryable failure inserting ``progress`` (rerun
    without them), ``JournalInconsistency`` if the terminal event already exists, and lets other
    database errors propagate for the retry wrapper to classify.
    """
    status = new_status if new_status is not None else spec.targets[0]
    if status not in spec.targets:
        raise ValueError(f"{spec.name}: status {status!r} not in {spec.targets}")
    if spec.run_sources is not None and run_id is None:
        raise ValueError(f"{spec.name}: a run id is required")
    terminal = spec.event_type in TERMINAL_TYPES
    stamp = now or datetime.now(UTC)

    values: dict[str, Any] = {"status": status, "updated_at": stamp}
    if status in TERMINAL_STATUSES:
        values["finished_at"] = stamp
        values["error"] = error
    if spec is START:
        values["started_at"] = stamp
    condition = [Analysis.id == analysis_id, Analysis.status.in_(spec.sources)]
    if spec.run_sources is not None:
        # A guard that reads the run row needs the analysis lock *before* the UPDATE runs. Under
        # READ COMMITTED the EXISTS subquery of a single UPDATE uses the snapshot taken when that
        # statement started, so it would not see a run-status change (e.g. a resume) committed by
        # the transaction the UPDATE then waits for. A separate lock statement makes the UPDATE's
        # snapshot fresh. (Found by the PostgreSQL race tests; SQLite is serialised anyway.)
        lock_analysis(session, analysis_id)
        condition.append(
            exists().where(AgentRun.id == run_id, AgentRun.status.in_(spec.run_sources))
        )
    result = session.execute(
        update(Analysis)
        .where(*condition)
        .values(**values)
        .execution_options(synchronize_session=False)
    )
    if _rowcount(result) != 1:
        session.rollback()  # lost: another transition already won; write nothing
        return TransitionResult(False, _current_status(session, analysis_id))

    if run_id is not None and spec.run_to is not None:
        run_status = status if spec.run_to == "=" else spec.run_to
        run_values: dict[str, Any] = {"status": run_status}
        if run_status in _RUN_TERMINAL:
            run_values["ended_at"] = stamp
        run_where = [AgentRun.id == run_id]
        if spec.run_sources is not None:
            run_where.append(AgentRun.status.in_(spec.run_sources))
        run_result = session.execute(
            update(AgentRun)
            .where(*run_where)
            .values(**run_values)
            .execution_options(synchronize_session=False)
        )
        if spec.run_sources is not None and _rowcount(run_result) != 1:
            session.rollback()  # impossible under the analysis lock; never half-apply
            raise JournalInconsistency(f"{spec.name}: run {run_id} left its expected status")

    progress_seqs: list[int] = []
    if progress:
        try:
            progress_seqs, _ = _insert_events(session, analysis_id, progress)
        except Exception as exc:
            if is_retryable(exc):
                raise
            raise ProgressInsertError(type(exc).__name__) from exc

    body = dict(payload or {})
    if spec.event_type == "completed":
        body.setdefault("status", status)
    key = TERMINAL_SOURCE_KEY if terminal else START_SOURCE_KEY
    draft = make_draft(spec.event_type, body, key)
    if terminal and session.scalar(
        select(RunEvent.id).where(
            RunEvent.analysis_id == analysis_id, RunEvent.source_key == TERMINAL_SOURCE_KEY
        )
    ):
        session.rollback()
        logger.critical(
            "analysis %s already has a terminal event but %s won", analysis_id, spec.name
        )
        raise JournalInconsistency(f"{spec.name}: a terminal event already exists")
    try:
        seqs, _ = _insert_events(session, analysis_id, [draft])
    except IntegrityError as exc:
        session.rollback()
        if terminal:
            logger.critical("terminal event collision for analysis %s", analysis_id)
            raise JournalInconsistency(f"{spec.name}: terminal event collision") from exc
        raise
    return TransitionResult(True, status, seqs[0] if seqs else None, tuple(progress_seqs))


def _run_status_transition(
    session: Session,
    analysis_id: Any,
    run_id: Any,
    *,
    run_from: str,
    run_to: str,
    event_type: str,
    payload: Mapping[str, Any] | None,
    progress: Sequence[EventDraft] = (),
) -> TransitionResult:
    """Pause/resume: the analysis stays ``running``; only the run row changes status."""
    status = lock_analysis(session, analysis_id)
    if status != "running":
        session.rollback()
        return TransitionResult(False, _current_status(session, analysis_id))
    moved = session.execute(
        update(AgentRun)
        .where(AgentRun.id == run_id, AgentRun.status == run_from)
        .values(status=run_to)
        .execution_options(synchronize_session=False)
    )
    if _rowcount(moved) != 1:
        session.rollback()  # the run is not in the expected state: cancelled, recovered, repeated
        return TransitionResult(False, _current_status(session, analysis_id))
    progress_seqs: list[int] = []
    if progress:
        try:
            progress_seqs, _ = _insert_events(session, analysis_id, progress)
        except Exception as exc:
            if is_retryable(exc):
                raise
            raise ProgressInsertError(type(exc).__name__) from exc
    seqs, _ = _insert_events(session, analysis_id, [make_draft(event_type, payload)])
    return TransitionResult(True, "running", seqs[0] if seqs else None, tuple(progress_seqs))


def pause_run(
    session: Session,
    analysis_id: Any,
    run_id: Any,
    *,
    payload: Mapping[str, Any] | None = None,
    progress: Sequence[EventDraft] = (),
) -> TransitionResult:
    """running -> awaiting_confirmation (run row); the analysis stays ``running``."""
    return _run_status_transition(
        session,
        analysis_id,
        run_id,
        run_from="running",
        run_to="awaiting_confirmation",
        event_type="paused",
        payload=payload,
        progress=progress,
    )


def resume_run(
    session: Session,
    analysis_id: Any,
    run_id: Any,
    *,
    payload: Mapping[str, Any] | None = None,
    progress: Sequence[EventDraft] = (),
) -> TransitionResult:
    """awaiting_confirmation -> running (run row): the explicit resume transition.

    After it, the database no longer shows an executing run as ``awaiting_confirmation``, so a
    cancel of a *paused* run cannot match it (``CANCEL_PAUSED`` requires that run status).
    """
    return _run_status_transition(
        session,
        analysis_id,
        run_id,
        run_from="awaiting_confirmation",
        run_to="running",
        event_type="resumed",
        payload=payload,
        progress=progress,
    )


@dataclass(frozen=True)
class CommitOutcome:
    result: TransitionResult
    attempts: int
    progress_included: bool


def commit_transition(
    session_factory: SessionFactory,
    build: Callable[[Session, bool], TransitionResult],
    *,
    attempts: int = TERMINAL_ATTEMPTS,
    backoff: Sequence[float] = TERMINAL_BACKOFF,
    sleep: Callable[[float], None] = time.sleep,
) -> CommitOutcome:
    """Run a transition's unit of work in a fresh session per attempt and commit a win.

    ``build(session, include_progress)`` must call ``apply_transition`` first. Retries are per
    *transaction*: up to ``attempts`` attempts, only for retryable errors, sleeping
    ``backoff[i]`` between them. A lost transition is final (not an error, not retried). A
    ``ProgressInsertError`` reruns the transaction once without the buffered progress events,
    outside the attempt budget. Any other error propagates.
    """
    include_progress = True
    reran_without_progress = False
    attempt = 0
    while True:
        attempt += 1
        with session_factory() as session:
            try:
                result = build(session, include_progress)
                if result.won:
                    session.commit()
                return CommitOutcome(result, attempt, include_progress)
            except ProgressInsertError:
                session.rollback()
                if include_progress and not reran_without_progress:
                    include_progress = False
                    reran_without_progress = True
                    attempt -= 1  # outside the budget
                    continue
                raise
            except Exception as exc:
                session.rollback()
                if not is_retryable(exc) or attempt >= attempts:
                    raise
                sleep(backoff[min(attempt - 1, len(backoff) - 1)] if backoff else 0.0)


# --- the buffering sink ------------------------------------------------------------


@dataclass
class _Buffered:
    emit_no: int
    draft: EventDraft


class RunProgress:
    """Buffers one run's progress events and flushes them in batches; never raises.

    ``emit`` and ``flush`` are safe to call from the graph thread: every failure is caught, counted
    and logged (never with payload content). See the module docstring for what is and is not
    guaranteed after a failure or a crash.
    """

    def __init__(
        self,
        session_factory: SessionFactory,
        analysis_id: Any,
        run_id: Any,
        *,
        buffer_cap: int = BUFFER_CAP,
        flush_attempts: int = FLUSH_ATTEMPTS,
        backoff: Sequence[float] = FLUSH_BACKOFF,
        degrade_after: int = DEGRADE_AFTER,
        probe_interval: float = PROBE_INTERVAL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._session_factory = session_factory
        self.analysis_id = analysis_id
        self.run_id = run_id
        self._cap = buffer_cap
        self._attempts = flush_attempts
        self._backoff = tuple(backoff)
        self._degrade_after = degrade_after
        self._probe_interval = probe_interval
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        self._flush_lock = threading.Lock()
        self._buffer: list[_Buffered] = []
        self._emit_no = 0
        self._closed = False
        # accounting (all in memory: lost with the process)
        self._dropped: dict[str, int] = {}
        self._unreported: dict[str, int] = {}
        self._gap_first: int | None = None
        self._gap_last: int | None = None
        self._gap_no = 0
        self._consecutive_failures = 0
        self._total_failures = 0
        self._degraded = False
        self._ever_degraded = False
        self._last_attempt = float("-inf")
        self._max_seq: int | None = None

    # accounting -----------------------------------------------------------------------------

    def _count_drop(self, reason: str, emit_no: int | None = None) -> None:
        """Record a discarded event (caller holds ``_lock``)."""
        self._dropped[reason] = self._dropped.get(reason, 0) + 1
        self._unreported[reason] = self._unreported.get(reason, 0) + 1
        if emit_no is not None:
            if self._gap_first is None or emit_no < self._gap_first:
                self._gap_first = emit_no
            if self._gap_last is None or emit_no > self._gap_last:
                self._gap_last = emit_no

    @property
    def degraded(self) -> bool:
        return self._degraded

    @property
    def closed(self) -> bool:
        return self._closed

    def stats(self) -> dict[str, Any]:
        with self._lock:
            return {
                "buffered": len(self._buffer),
                "dropped": dict(self._dropped),
                "flush_failures": self._total_failures,
                "consecutive_failures": self._consecutive_failures,
                "degraded": self._degraded,
                "ever_degraded": self._ever_degraded,
                "closed": self._closed,
                "max_seq": self._max_seq,
            }

    # emit ---------------------------------------------------------------------------------------

    def emit(self, event_type: str, payload: Mapping[str, Any] | None = None) -> None:
        """Buffer one progress event. Never raises."""
        try:
            with self._lock:
                self._emit_no += 1
                number = self._emit_no
                closed = self._closed
                if closed:
                    self._count_drop("closed", number)
            if closed:
                return
            try:
                if event_type not in PROGRESS_TYPES or event_type == "progress_gap":
                    raise InvalidEvent(f"{event_type!r} is not an emittable progress type")
                draft = make_draft(event_type, payload, f"{self.run_id}:{number}")
            except InvalidEvent as exc:
                logger.warning("analysis %s: progress event rejected (%s)", self.analysis_id, exc)
                with self._lock:
                    self._count_drop("invalid", number)
                return
            with self._lock:
                self._buffer.append(_Buffered(number, draft))
                while len(self._buffer) > self._cap:
                    oldest = self._buffer.pop(0)
                    self._count_drop("cap", oldest.emit_no)
        except Exception:  # noqa: BLE001 - the sink must never raise into graph execution
            logger.exception("analysis %s: progress emit failed", self.analysis_id)

    # flush ----------------------------------------------------------------------------------------

    def _gap_draft(self) -> tuple[EventDraft | None, dict[str, int], int | None, int | None]:
        with self._lock:
            total = sum(self._unreported.values())
            if total == 0:
                return None, {}, None, None
            reasons = dict(self._unreported)
            first, last = self._gap_first, self._gap_last
            number = self._gap_no + 1
        payload: dict[str, Any] = {
            "dropped": total,
            "reasons": reasons,
            "first_emit_no": first,
            "last_emit_no": last,
        }
        return (
            make_draft("progress_gap", payload, f"{self.run_id}:gap:{number}"),
            reasons,
            first,
            last,
        )

    def _record_attempt_failure(self) -> None:
        with self._lock:
            self._consecutive_failures += 1
            self._total_failures += 1
            if self._consecutive_failures >= self._degrade_after and not self._degraded:
                self._degraded = True
                self._ever_degraded = True
                logger.warning(
                    "analysis %s: progress journal degraded after %d failed flushes",
                    self.analysis_id,
                    self._consecutive_failures,
                )

    def _record_flush_success(
        self, upto: int, reported: dict[str, int], seqs: Iterable[int], gap_sent: bool
    ) -> None:
        with self._lock:
            self._buffer = [b for b in self._buffer if b.emit_no > upto]
            self._consecutive_failures = 0
            self._degraded = False
            for seq in seqs:
                if self._max_seq is None or seq > self._max_seq:
                    self._max_seq = seq
            if gap_sent:
                for reason, count in reported.items():
                    left = self._unreported.get(reason, 0) - count
                    if left > 0:
                        self._unreported[reason] = left
                    else:
                        self._unreported.pop(reason, None)
                self._gap_no += 1
                if not self._unreported:
                    self._gap_first = self._gap_last = None

    def flush(self, *, force: bool = False) -> bool:
        """Commit the buffer as one batch (3 attempts). ``True``: nothing is left behind.

        Never raises. While degraded, only a probe every ``probe_interval`` seconds (or a forced
        flush) actually attempts the database.
        """
        try:
            with self._flush_lock:
                return self._flush(force)
        except Exception:  # noqa: BLE001
            logger.exception("analysis %s: progress flush failed unexpectedly", self.analysis_id)
            return False

    def _flush(self, force: bool) -> bool:
        with self._lock:
            if self._closed:
                return True
            snapshot = list(self._buffer)
            degraded = self._degraded
        gap, reasons, _first, _last = self._gap_draft()
        if not snapshot and gap is None:
            return True
        if degraded and not force and self._clock() - self._last_attempt < self._probe_interval:
            return False
        self._last_attempt = self._clock()
        upto = snapshot[-1].emit_no if snapshot else 0
        drafts = ([gap] if gap is not None else []) + [b.draft for b in snapshot]

        for attempt in range(1, self._attempts + 1):
            try:
                with self._session_factory() as session:
                    result = append_events(session, self.analysis_id, drafts)
                    if result.closed:
                        session.rollback()
                        self._close_discarding(snapshot)
                        return True
                    session.commit()
                self._record_flush_success(upto, reasons, result.written, gap is not None)
                return True
            except Exception as exc:  # noqa: BLE001 - classified below
                if not is_retryable(exc):
                    logger.warning(
                        "analysis %s: progress batch rejected (%s); writing events one by one",
                        self.analysis_id,
                        type(exc).__name__,
                    )
                    return self._flush_each(snapshot, gap, reasons)
                logger.warning(
                    "analysis %s: progress flush attempt %d/%d failed (%s)",
                    self.analysis_id,
                    attempt,
                    self._attempts,
                    type(exc).__name__,
                )
                if attempt < self._attempts and self._backoff:
                    self._sleep(self._backoff[min(attempt - 1, len(self._backoff) - 1)])
        self._record_attempt_failure()
        return False

    def _close_discarding(self, snapshot: list[_Buffered]) -> None:
        """The analysis is terminal/missing: the journal is closed, buffered events are counted."""
        with self._lock:
            self._closed = True
            for item in snapshot:
                self._count_drop("closed", item.emit_no)
            self._buffer = (
                [b for b in self._buffer if b.emit_no > snapshot[-1].emit_no]
                if snapshot
                else self._buffer
            )

    def _flush_each(
        self, snapshot: list[_Buffered], gap: EventDraft | None, reasons: dict[str, int]
    ) -> bool:
        """Non-retryable batch failure: one transaction per event, one attempt each.

        A rejected event is discarded (counted as ``rejected``) so it cannot block the others; a
        retryable failure stops the pass and leaves the rest buffered (a failed flush).
        """
        items: list[tuple[int | None, EventDraft]] = []
        if gap is not None:
            items.append((None, gap))
        items.extend((b.emit_no, b.draft) for b in snapshot)
        all_ok = True
        for emit_no, draft in items:
            try:
                with self._session_factory() as session:
                    result = append_events(session, self.analysis_id, [draft])
                    if result.closed:
                        session.rollback()
                        with self._lock:
                            self._closed = True
                        return True
                    session.commit()
                seqs = result.written
            except Exception as exc:  # noqa: BLE001
                if is_retryable(exc):
                    all_ok = False
                    break
                with self._lock:
                    self._count_drop("rejected", emit_no)
                    if emit_no is not None:
                        self._buffer = [b for b in self._buffer if b.emit_no != emit_no]
                logger.warning(
                    "analysis %s: progress event rejected by the database (%s)",
                    self.analysis_id,
                    type(exc).__name__,
                )
                continue
            if emit_no is None:
                self._record_flush_success(0, reasons, seqs, True)
            else:
                self._record_flush_success(emit_no, {}, seqs, False)
        if not all_ok:
            self._record_attempt_failure()
        return all_ok

    # terminal hand-over -------------------------------------------------------------------------

    def pending_drafts(self) -> list[EventDraft]:
        """The gap marker (if any) and the buffered events, to ride in the terminal transaction."""
        gap, _reasons, _first, _last = self._gap_draft()
        with self._lock:
            buffered = [b.draft for b in self._buffer]
        return ([gap] if gap is not None else []) + buffered

    def mark_committed(self, drafts: Sequence[EventDraft]) -> None:
        """Forget buffered events that were committed inside a lifecycle transaction.

        A pause/resume/terminal transaction carries the buffer (``pending_drafts``) so the journal
        stays in order; once it commits, those events (and the gap marker, if any) are durable and
        must not be flushed again.
        """
        keys = {d.source_key for d in drafts if d.source_key is not None}
        gap = next((d for d in drafts if d.type == "progress_gap"), None)
        with self._lock:
            self._buffer = [b for b in self._buffer if b.draft.source_key not in keys]
            if gap is not None:
                for reason, count in dict(gap.payload.get("reasons") or {}).items():
                    left = self._unreported.get(reason, 0) - int(count)
                    if left > 0:
                        self._unreported[reason] = left
                    else:
                        self._unreported.pop(reason, None)
                self._gap_no += 1
                if not self._unreported:
                    self._gap_first = self._gap_last = None
            self._consecutive_failures = 0

    def journal(self, *, included: bool, recovered: bool = False) -> dict[str, Any]:
        """The terminal event's ``journal`` metadata: what this process knows it lost.

        ``included``: the buffered events rode in the terminal transaction (so none is unflushed).
        It reports only losses this live process counted; after a crash nothing can be known
        (``recovery_journal`` is used instead).
        """
        with self._lock:
            dropped = sum(self._dropped.values())
            unflushed = 0 if included else len(self._buffer)
            return {
                "recovered": recovered,
                "complete": dropped == 0 and unflushed == 0,
                "dropped": dropped,
                "unflushed": unflushed,
                "flush_failures": self._total_failures,
                "degraded": self._ever_degraded,
                "last_persisted_seq": self._max_seq,
            }

    def close(self) -> None:
        """Stop accepting events (after the terminal commit); later emits are counted."""
        with self._lock:
            self._closed = True


def recovery_journal(session: Session, analysis_id: Any) -> dict[str, Any]:
    """``journal`` metadata of a terminal event written by crash recovery.

    Everything that was only in memory is gone, so completeness cannot be determined: it says
    ``recovered`` and the last committed ``seq``, and deliberately omits ``complete``.
    """
    return {"recovered": True, "last_persisted_seq": last_seq(session, analysis_id)}


# --- reading -----------------------------------------------------------------------


def last_seq(session: Session, analysis_id: Any) -> int | None:
    value = session.scalar(
        select(func.max(RunEvent.seq)).where(RunEvent.analysis_id == analysis_id)
    )
    return None if value is None else int(value)


def events_after(
    session: Session, analysis_id: Any, after_seq: int = -1, limit: int = 200
) -> list[RunEvent]:
    """Events with ``seq > after_seq`` in ``seq`` order (``-1``: from the start)."""
    return list(
        session.scalars(
            select(RunEvent)
            .where(RunEvent.analysis_id == analysis_id, RunEvent.seq > after_seq)
            .order_by(RunEvent.seq)
            .limit(limit)
        )
    )


def terminal_event(session: Session, analysis_id: Any) -> RunEvent | None:
    return session.scalars(
        select(RunEvent).where(
            RunEvent.analysis_id == analysis_id, RunEvent.source_key == TERMINAL_SOURCE_KEY
        )
    ).first()


def is_terminal(session: Session, analysis_id: Any) -> bool:
    """Whether the journal holds the analysis' terminal event."""
    return terminal_event(session, analysis_id) is not None


@dataclass(frozen=True)
class ProgressPage:
    status: str | None
    events: list[RunEvent]
    last_seq: int  # the cursor to pass next (``after_seq`` itself when nothing new)
    #: The page reaches the end of a terminal analysis: nothing will ever follow.
    terminal: bool
    #: A terminal status with no terminal event (an analysis finished before the journal existed).
    legacy_terminal: bool


def read_progress(
    session: Session, analysis_id: Any, after_seq: int = -1, limit: int = 200
) -> ProgressPage:
    """Status first, events second.

    The terminal event commits together with the terminal status, so a reader that sees a
    terminal status is guaranteed to see the terminal event in the second query.
    """
    status = _current_status(session, analysis_id)
    events = events_after(session, analysis_id, after_seq, limit)
    cursor = events[-1].seq if events else after_seq
    newest = last_seq(session, analysis_id)
    has_more = newest is not None and newest > cursor
    done = status in TERMINAL_STATUSES and not has_more
    return ProgressPage(
        status=status,
        events=events,
        last_seq=cursor,
        terminal=done,
        legacy_terminal=done and not is_terminal(session, analysis_id),
    )


def event_as_dict(row: RunEvent) -> dict[str, Any]:
    """The stored event as the stream/polling envelope fields (``seq``, ``type``, ``ts``, data)."""
    stamp = row.ts if row.ts.tzinfo is not None else row.ts.replace(tzinfo=UTC)
    return {
        "seq": row.seq,
        "type": row.type,
        "ts": stamp.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        "payload": dict(row.payload),
    }


__all__ = [
    "BUFFER_CAP",
    "CANCEL_PAUSED",
    "CANCEL_PENDING",
    "COMPLETE",
    "EVENT_TYPES",
    "FAIL",
    "PROGRESS_TYPES",
    "RECOVER",
    "REJECT_AT_START",
    "START",
    "TERMINAL_STATUSES",
    "TERMINAL_TYPES",
    "AppendResult",
    "CommitOutcome",
    "DBAPIError",
    "EventDraft",
    "InvalidEvent",
    "JournalInconsistency",
    "ProgressInsertError",
    "ProgressPage",
    "RunProgress",
    "TransitionResult",
    "TransitionSpec",
    "append_events",
    "apply_transition",
    "commit_transition",
    "event_as_dict",
    "events_after",
    "is_retryable",
    "is_terminal",
    "last_seq",
    "lock_analysis",
    "make_draft",
    "pause_run",
    "read_progress",
    "recovery_journal",
    "resume_run",
    "terminal_event",
]
