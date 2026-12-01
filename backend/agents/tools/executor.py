"""Phase 9 M3 bounded tool executor (Part 2).

Wraps the Part 1 registry with the frozen agents.md §4/§5 execution policy:

- pipeline: closed check -> lookup -> permission -> input validation ->
  deadline check -> capacity reservation -> submit -> 
  ``Future.result(timeout=...)`` -> output validation;
- bounded concurrency: a fixed ``ThreadPoolExecutor(max_workers=2)`` plus a
  lock-guarded reservation counter, so at most two submitted-but-not-
  completed futures exist (including timed-out handlers still running). A
  third submission is rejected with ``RATE_LIMITED`` *before* it reaches the
  pool -- the pool's internal queue is never relied upon;
- reservations release only when the underlying future completes (done
  callback), never merely because the caller timed out. ``future.cancel()``
  is attempted on timeout, but a running thread is never claimed to be
  stopped;
- deadlines: per-agent (120s from that agent's first call) and per-run
  (600s from executor construction), monotonic clock. A call is rejected
  before submission when the registered tool timeout would exceed the
  remaining deadline;
- retries: only timeout failures and explicitly transient errors, only when
  the spec is ``retryable`` **and** ``idempotent``, at most two retries
  after the initial attempt (three attempts total). Validation, permission,
  saturation, output-validation and arbitrary ``AppError`` failures are
  never retried;
- audit: one structured log record per execution attempt (plus one per
  pre-execution rejection) carrying run id, agent, tool, SHA-256 argument
  hash (16 hex chars), duration, outcome and retry count. Raw arguments,
  credentials and exception text are never logged. The executor never
  writes ``guardrail_events`` -- the node wrapper remains their sole
  generator.

Gap note: the codebase has **no** ``RetryableToolError`` (or any transient
exception type) in ``backend/core/errors.py`` or elsewhere. Per the M3
Part 2 brief no exception type is invented here and no existing file is
changed; ``transient_errors`` therefore defaults to ``(TimeoutError,)`` and
callers may inject a future ``RetryableToolError`` without executor changes.

Scope: no database, filesystem, shell or network capabilities; handlers are
read-only callables supplied by registered specs.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections.abc import Callable, Mapping
from concurrent.futures import (
    CancelledError,
    Future,
    ThreadPoolExecutor,
)
from concurrent.futures import (
    TimeoutError as FuturesTimeoutError,
)
from typing import Any

import structlog

from backend.agents.tools.registry import (
    ToolRegistry,
    ToolSpec,
    validate_input,
    validate_output,
)
from backend.core.errors import AppError, ErrorCode

#: Fixed worker count (frozen "two-worker executor" policy). Never raised.
MAX_WORKERS = 2
#: Maximum retries after the initial attempt: three attempts total.
MAX_RETRIES = 2
DEFAULT_RUN_DEADLINE_SECONDS = 600.0
DEFAULT_AGENT_DEADLINE_SECONDS = 120.0

_logger = structlog.get_logger("agents.tools")


def _hash_args(args: Mapping[str, Any]) -> str:
    """Canonical SHA-256 of the args (16 hex chars); never the raw values."""
    try:
        payload = json.dumps(
            dict(args), sort_keys=True, separators=(",", ":"), default=str
        )
    except (TypeError, ValueError):
        # Non-serializable payloads degrade to type names only.
        payload = repr(sorted((key, type(value).__name__) for key, value in args.items()))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _ms(seconds: float) -> float:
    return round(seconds * 1000.0, 3)


class ToolExecutor:
    """Bounded, deadline-aware executor for registered tools.

    One instance per run (run id is fixed at construction). Deterministic,
    event-safe: capacity is a single integer guarded by one lock.
    """

    def __init__(
        self,
        registry: ToolRegistry,
        *,
        run_id: str | None = None,
        clock: Callable[[], float] = time.monotonic,
        run_deadline_seconds: float = DEFAULT_RUN_DEADLINE_SECONDS,
        agent_deadline_seconds: float = DEFAULT_AGENT_DEADLINE_SECONDS,
        audit_sink: Callable[[dict[str, Any]], None] | None = None,
        transient_errors: tuple[type[BaseException], ...] = (TimeoutError,),
    ) -> None:
        self._registry = registry
        self._run_id = run_id
        self._clock = clock
        self._run_deadline_seconds = run_deadline_seconds
        self._agent_deadline_seconds = agent_deadline_seconds
        self._audit_sink = audit_sink
        self._transient_errors = transient_errors
        self._pool = ThreadPoolExecutor(
            max_workers=MAX_WORKERS, thread_name_prefix="m3-tool-exec"
        )
        self._lock = threading.Lock()
        self._in_flight = 0
        self._closed = False
        self._run_started = clock()
        self._agent_started: dict[str, float] = {}

    @property
    def in_flight(self) -> int:
        """Submitted-but-not-completed futures (released only on completion)."""
        with self._lock:
            return self._in_flight

    def execute(
        self,
        *,
        run_id: str | None = None,
        agent: str,
        tool: str,
        args: Mapping[str, Any],
    ) -> Any:
        """Execute one tool call for ``agent`` under the frozen budget policy.

        Returns the validated output model. Raises ``AppError`` on every
        failure path; exactly one audit record is emitted per execution
        attempt (and per pre-execution rejection).
        """
        started = self._clock()
        arg_hash = _hash_args(args)
        effective_run_id = run_id if run_id is not None else self._run_id

        if self._closed:
            self._audit(
                effective_run_id, agent, tool, arg_hash, started,
                outcome="rejected_closed", attempt=0, retries=0,
                error_code=ErrorCode.INTERNAL_ERROR,
            )
            raise AppError(
                ErrorCode.INTERNAL_ERROR,
                "tool executor is closed",
                {"tool": tool, "reason": "closed"},
            )

        # Registry-driven gates: unknown tool and permission violations keep
        # their existing taxonomy (VALIDATION_ERROR / FORBIDDEN) and are
        # never retried.
        try:
            spec = self._registry.get(tool)
            self._registry.check_permission(tool, agent)
            validated = validate_input(spec, args)
        except AppError as exc:
            self._audit(
                effective_run_id, agent, tool, arg_hash, started,
                outcome="rejected_precheck", attempt=0, retries=0,
                error_code=exc.code,
            )
            raise

        attempt = 0
        while True:
            # Deadlines and capacity are re-checked before *every*
            # submission so a retry can never overrun the agent/run windows
            # or the two-worker cap.
            try:
                self._check_deadlines(spec, agent)
                self._reserve(spec)
            except AppError as exc:
                reason = str(exc.details.get("reason", ""))
                if reason == "saturated":
                    outcome = "rejected_saturated"
                elif reason == "closed":
                    outcome = "rejected_closed"
                else:
                    outcome = "rejected_deadline"
                self._audit(
                    effective_run_id, agent, tool, arg_hash, started,
                    outcome=outcome, attempt=attempt + 1, retries=attempt,
                    error_code=exc.code,
                )
                raise
            attempt += 1
            attempt_started = self._clock()
            try:
                output = self._run(spec, validated)
            except AppError as exc:
                self._audit(
                    effective_run_id, agent, tool, arg_hash, attempt_started,
                    outcome="error", attempt=attempt, retries=attempt - 1,
                    error_code=exc.code,
                )
                raise
            except (TimeoutError, FuturesTimeoutError) as exc:
                self._audit(
                    effective_run_id, agent, tool, arg_hash, attempt_started,
                    outcome="timeout", attempt=attempt, retries=attempt - 1,
                    error_code=ErrorCode.GUARDRAIL_BLOCKED,
                )
                if self._may_retry(spec, attempt):
                    continue
                raise self._timeout_failure(spec, attempt) from exc
            except CancelledError as exc:
                self._audit(
                    effective_run_id, agent, tool, arg_hash, attempt_started,
                    outcome="cancelled", attempt=attempt, retries=attempt - 1,
                    error_code=ErrorCode.INTERNAL_ERROR,
                )
                raise AppError(
                    ErrorCode.INTERNAL_ERROR,
                    f"tool {spec.name!r} execution was cancelled",
                    {"tool": spec.name, "reason": "cancelled"},
                ) from exc
            except Exception as exc:
                is_transient = isinstance(exc, self._transient_errors)
                self._audit(
                    effective_run_id, agent, tool, arg_hash, attempt_started,
                    outcome="transient_error" if is_transient else "error",
                    attempt=attempt, retries=attempt - 1,
                    error_code=(
                        ErrorCode.GUARDRAIL_BLOCKED
                        if is_transient
                        else ErrorCode.INTERNAL_ERROR
                    ),
                )
                if is_transient:
                    if self._may_retry(spec, attempt):
                        continue
                    raise self._retries_exhausted_failure(spec, attempt) from exc
                raise AppError(
                    ErrorCode.INTERNAL_ERROR,
                    f"tool {spec.name!r} raised {type(exc).__name__}",
                    {"tool": spec.name, "exception": type(exc).__name__},
                ) from exc

            # Success path: output schema already validated inside _run.
            self._audit(
                effective_run_id, agent, tool, arg_hash, attempt_started,
                outcome="ok", attempt=attempt, retries=attempt - 1,
                error_code=None,
            )
            return output

    # ------------------------------------------------------------------
    # Deadlines, capacity and execution
    # ------------------------------------------------------------------

    def _check_deadlines(self, spec: ToolSpec[Any, Any], agent: str) -> None:
        """Reject before submission when the registered timeout cannot fit.

        Both windows are measured with the injected monotonic clock: the run
        window from executor construction, the agent window from that
        agent's first call. ``RATE_LIMITED`` carries a distinguishing
        ``reason`` detail for the audit trail.
        """
        now = self._clock()
        run_remaining = (self._run_started + self._run_deadline_seconds) - now
        agent_started = self._agent_started.setdefault(agent, now)
        agent_remaining = (agent_started + self._agent_deadline_seconds) - now
        if run_remaining <= 0.0:
            raise AppError(
                ErrorCode.RATE_LIMITED,
                "run deadline exceeded",
                {"tool": spec.name, "agent": agent, "reason": "run_deadline"},
            )
        if agent_remaining <= 0.0:
            raise AppError(
                ErrorCode.RATE_LIMITED,
                "agent deadline exceeded",
                {"tool": spec.name, "agent": agent, "reason": "agent_deadline"},
            )
        effective = min(run_remaining, agent_remaining)
        if spec.timeout_seconds > effective:
            raise AppError(
                ErrorCode.RATE_LIMITED,
                "tool timeout would exceed the remaining deadline",
                {
                    "tool": spec.name,
                    "agent": agent,
                    "reason": "timeout_exceeds_deadline",
                    "timeout_seconds": spec.timeout_seconds,
                    "remaining_seconds": round(effective, 6),
                },
            )

    def _reserve(self, spec: ToolSpec[Any, Any]) -> None:
        """Atomically claim one of the two in-flight slots (no queueing).

        A third concurrent submission is rejected here, before the pool ever
        sees it, with the existing ``RATE_LIMITED`` taxonomy.
        """
        with self._lock:
            if self._closed:
                raise AppError(
                    ErrorCode.INTERNAL_ERROR,
                    "tool executor is closed",
                    {"tool": spec.name, "reason": "closed"},
                )
            if self._in_flight >= MAX_WORKERS:
                raise AppError(
                    ErrorCode.RATE_LIMITED,
                    "tool executor is saturated",
                    {
                        "tool": spec.name,
                        "reason": "saturated",
                        "in_flight": self._in_flight,
                        "max_workers": MAX_WORKERS,
                    },
                )
            self._in_flight += 1

    def _release_slot(self) -> None:
        with self._lock:
            if self._in_flight > 0:
                self._in_flight -= 1

    def _on_done(self, _future: Future[Any]) -> None:
        # The *only* legitimate release point: fires when the future
        # actually completes (or is cancelled before starting), never when
        # the caller merely times out.
        self._release_slot()

    def _run(self, spec: ToolSpec[Any, Any], validated: Any) -> Any:
        """Submit one attempt and wait at most ``spec.timeout_seconds``.

        On timeout ``future.cancel()`` is attempted as best effort; a
        running synchronous handler is never forcibly stopped and keeps its
        slot until the future completes.
        """
        try:
            future = self._pool.submit(spec.handler, validated)
        except RuntimeError as exc:
            # shutdown raced the submission: give the reserved slot back.
            self._release_slot()
            raise AppError(
                ErrorCode.INTERNAL_ERROR,
                "tool executor is closed",
                {"tool": spec.name, "reason": "closed"},
            ) from exc
        future.add_done_callback(self._on_done)
        try:
            raw = future.result(timeout=spec.timeout_seconds)
        except (TimeoutError, FuturesTimeoutError):
            future.cancel()  # best effort; a running thread is NOT stopped
            raise
        return validate_output(spec, raw)

    # ------------------------------------------------------------------
    # Retry policy and failure mapping
    # ------------------------------------------------------------------

    @staticmethod
    def _may_retry(spec: ToolSpec[Any, Any], attempt: int) -> bool:
        """Two retries after the initial attempt; idempotency is mandatory."""
        return spec.retryable and spec.idempotent and attempt <= MAX_RETRIES

    @staticmethod
    def _timeout_failure(spec: ToolSpec[Any, Any], attempt: int) -> AppError:
        return AppError(
            ErrorCode.GUARDRAIL_BLOCKED,
            f"tool {spec.name!r} timed out after {attempt} attempt(s)",
            {"tool": spec.name, "attempts": attempt, "reason": "timeout"},
        )

    @staticmethod
    def _retries_exhausted_failure(
        spec: ToolSpec[Any, Any], attempt: int
    ) -> AppError:
        return AppError(
            ErrorCode.GUARDRAIL_BLOCKED,
            f"tool {spec.name!r} exhausted retries after {attempt} attempt(s)",
            {"tool": spec.name, "attempts": attempt, "reason": "retries_exhausted"},
        )

    # ------------------------------------------------------------------
    # Audit and lifecycle
    # ------------------------------------------------------------------

    def _audit(
        self,
        run_id: str | None,
        agent: str,
        tool: str,
        arg_hash: str,
        reference: float,
        *,
        outcome: str,
        attempt: int,
        retries: int,
        error_code: str | None,
    ) -> None:
        """One structured record per attempt or rejection.

        Carries run id, agent, tool, sanitized argument hash, duration,
        outcome and retry count. Never raw arguments, credentials or
        exception text. The executor does not write ``guardrail_events`` --
        the node wrapper remains their sole generator.
        """
        record: dict[str, Any] = {
            "run_id": run_id,
            "agent": agent,
            "tool": tool,
            "args_hash": arg_hash,
            "duration_ms": _ms(self._clock() - reference),
            "outcome": outcome,
            "attempt": attempt,
            "retries": retries,
            "error_code": error_code,
        }
        if self._audit_sink is not None:
            self._audit_sink(record)
        else:
            _logger.info("tool_execution", **record)

    def close(self) -> None:
        """Stop accepting work without waiting for running handlers."""
        with self._lock:
            self._closed = True
        self._pool.shutdown(wait=False, cancel_futures=True)