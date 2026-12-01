"""Phase 9 M3 bounded tool executor tests.

Drives the real :class:`ToolExecutor` over a real (locally built)
:class:`ToolRegistry` with deterministic, event-controlled fake handlers --
no long sleeps that can hang, no network, no database, no filesystem. Every
blocking handler is released in a ``finally`` block so a failing assertion
can never leave a worker thread parked forever.

The registry is injected per test, so these tests register their own fake
tools rather than the frozen M3 matrix; that keeps executor behaviour
hermetic and independent of the Part 3 adapter tools.
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections.abc import Callable
from typing import Any

import pytest
from pydantic import BaseModel, ConfigDict

from backend.agents.tools.executor import ToolExecutor
from backend.agents.tools.registry import ToolRegistry, ToolSpec
from backend.core.errors import AppError, ErrorCode

#: Backstop so a mis-released gate can never hang a test indefinitely.
_SAFE_WAIT = 10.0
#: Deterministic agent for fake specs (not tied to the frozen matrix).
_DEFAULT_AGENTS: frozenset[str] = frozenset({"financial"})


class _EchoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: int = 0
    token: str = ""


class _EchoOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: int


class _Transient(Exception):
    """Stand-in for a future ``RetryableToolError`` (injected per executor)."""



class _Gate:
    """Two-event gate: ``entered`` (handler started) / ``release`` (may finish)."""

    def __init__(self) -> None:
        self.entered = threading.Event()
        self.release = threading.Event()

    def open(self) -> None:
        self.release.set()

    def block(self) -> None:
        self.entered.set()
        self.release.wait(timeout=_SAFE_WAIT)


class _Echo:
    """Immediate success handler; counts calls."""

    def __init__(self) -> None:
        self.calls = 0
        self._lock = threading.Lock()

    def handler(self, inp: _EchoIn) -> _EchoOut:
        with self._lock:
            self.calls += 1
        return _EchoOut(value=inp.value)


class _Blocker:
    """Blocks on its gate until released, then succeeds; counts calls."""

    def __init__(self) -> None:
        self.gate = _Gate()
        self.calls = 0
        self._lock = threading.Lock()

    def handler(self, inp: _EchoIn) -> _EchoOut:
        with self._lock:
            self.calls += 1
        self.gate.block()
        return _EchoOut(value=inp.value)


class _BlockThenOk:
    """Blocks on the first call only; succeeds immediately afterwards."""

    def __init__(self) -> None:
        self.gate = _Gate()
        self.calls = 0
        self._lock = threading.Lock()

    def handler(self, inp: _EchoIn) -> _EchoOut:
        with self._lock:
            self.calls += 1
            n = self.calls
        if n == 1:
            self.gate.block()
        return _EchoOut(value=inp.value)


class _FailThenOk:
    """Raises ``exc`` for the first ``fail_times`` calls, then succeeds."""

    def __init__(self, exc: type[Exception], fail_times: int) -> None:
        self._exc = exc
        self._fail_times = fail_times
        self.calls = 0
        self._lock = threading.Lock()

    def handler(self, inp: _EchoIn) -> _EchoOut:
        with self._lock:
            self.calls += 1
            n = self.calls
        if n <= self._fail_times:
            raise self._exc("transient")
        return _EchoOut(value=inp.value)


class _Raiser:
    """Always raises the exception produced by ``factory``; counts calls."""

    def __init__(self, factory: Callable[[], BaseException]) -> None:
        self._factory = factory
        self.calls = 0
        self._lock = threading.Lock()

    def handler(self, inp: _EchoIn) -> _EchoOut:
        with self._lock:
            self.calls += 1
        raise self._factory()


def _bad_output(inp: _EchoIn) -> Any:
    """Returns a value that violates the output schema (a tool defect)."""
    return {"unexpected": 1}


class _Clock:
    """Injectable monotonic clock for deadline tests."""

    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class _Collector:
    """Thread-safe audit sink capturing every emitted record."""

    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []
        self._lock = threading.Lock()

    def __call__(self, record: dict[str, Any]) -> None:
        with self._lock:
            self.records.append(record)

    def with_outcome(self, outcome: str) -> list[dict[str, Any]]:
        with self._lock:
            return [r for r in self.records if r.get("outcome") == outcome]


def _register(
    registry: ToolRegistry,
    *,
    name: str,
    handler: Callable[[_EchoIn], Any],
    agents: frozenset[str] = _DEFAULT_AGENTS,
    timeout: float = 30.0,
    retryable: bool = False,
    idempotent: bool = True,
    output_model: type[BaseModel] = _EchoOut,
) -> None:
    registry.register(
        ToolSpec(
            name=name,
            allowed_agents=agents,
            input_model=_EchoIn,
            output_model=output_model,
            handler=handler,
            timeout_seconds=timeout,
            retryable=retryable,
            idempotent=idempotent,
        )
    )


def _wait_until(predicate: Callable[[], bool], timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return predicate()


class _Call:
    """Captures the outcome of an ``execute`` call made on a worker thread."""

    def __init__(self) -> None:
        self.result: Any = None
        self.error: AppError | None = None


def _run_in_thread(ex: ToolExecutor, call: _Call, **kwargs: Any) -> threading.Thread:
    def target() -> None:
        try:
            call.result = ex.execute(**kwargs)
        except AppError as exc:
            call.error = exc

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    return thread



# --------------------------------------------------------------------------
# Success, validation and registry-driven rejections
# --------------------------------------------------------------------------


def test_success_validates_input_and_output() -> None:
    registry = ToolRegistry()
    echo = _Echo()
    _register(registry, name="ok", handler=echo.handler)
    audit = _Collector()
    ex = ToolExecutor(registry, run_id="run-1", audit_sink=audit)
    try:
        result = ex.execute(run_id="run-1", agent="financial", tool="ok", args={"value": 7})
    finally:
        ex.close()
    assert isinstance(result, _EchoOut)
    assert result.value == 7
    assert echo.calls == 1
    ok_records = audit.with_outcome("ok")
    assert len(ok_records) == 1
    rec = ok_records[0]
    assert rec["tool"] == "ok"
    assert rec["agent"] == "financial"
    assert rec["attempt"] == 1
    assert rec["retries"] == 0
    assert rec["error_code"] is None
    assert isinstance(rec["duration_ms"], float)
    assert re.fullmatch(r"[0-9a-f]{16}", rec["args_hash"])


def test_input_validation_failure_is_not_retried() -> None:
    registry = ToolRegistry()
    echo = _Echo()
    _register(registry, name="ok", handler=echo.handler, retryable=True, idempotent=True)
    audit = _Collector()
    ex = ToolExecutor(registry, audit_sink=audit)
    try:
        with pytest.raises(AppError) as excinfo:
            # extra="forbid" -> unknown key is a caller error, never retried.
            ex.execute(agent="financial", tool="ok", args={"nope": 1})
    finally:
        ex.close()
    assert excinfo.value.code == ErrorCode.VALIDATION_ERROR
    assert echo.calls == 0
    assert len(audit.with_outcome("rejected_precheck")) == 1


def test_output_schema_violation_is_internal_error() -> None:
    registry = ToolRegistry()
    _register(registry, name="bad", handler=_bad_output, retryable=True, idempotent=True)
    audit = _Collector()
    ex = ToolExecutor(registry, audit_sink=audit)
    try:
        with pytest.raises(AppError) as excinfo:
            ex.execute(agent="financial", tool="bad", args={"value": 1})
    finally:
        ex.close()
    # A tool producing schema-violating output is a defect, not a retry.
    assert excinfo.value.code == ErrorCode.INTERNAL_ERROR
    assert len(audit.with_outcome("error")) == 1


def test_unknown_tool_rejected_with_validation_error() -> None:
    registry = ToolRegistry()
    audit = _Collector()
    ex = ToolExecutor(registry, audit_sink=audit)
    try:
        with pytest.raises(AppError) as excinfo:
            ex.execute(agent="financial", tool="missing", args={})
    finally:
        ex.close()
    assert excinfo.value.code == ErrorCode.VALIDATION_ERROR
    assert len(audit.with_outcome("rejected_precheck")) == 1


def test_permission_denial_rejected_with_forbidden() -> None:
    registry = ToolRegistry()
    echo = _Echo()
    _register(registry, name="ok", handler=echo.handler, agents=frozenset({"financial"}))
    audit = _Collector()
    ex = ToolExecutor(registry, audit_sink=audit)
    try:
        with pytest.raises(AppError) as excinfo:
            ex.execute(agent="market", tool="ok", args={"value": 1})
    finally:
        ex.close()
    assert excinfo.value.code == ErrorCode.FORBIDDEN
    assert echo.calls == 0
    assert len(audit.with_outcome("rejected_precheck")) == 1



# --------------------------------------------------------------------------
# Bounded concurrency, saturation and capacity lifetime
# --------------------------------------------------------------------------


def test_third_concurrent_call_rejected_before_submission() -> None:
    registry = ToolRegistry()
    blocker = _Blocker()
    _register(registry, name="slow", handler=blocker.handler, timeout=30.0)
    audit = _Collector()
    ex = ToolExecutor(registry, audit_sink=audit)
    calls = [_Call(), _Call(), _Call()]
    threads: list[threading.Thread] = []
    try:
        for idx in range(2):
            threads.append(
                _run_in_thread(
                    ex,
                    calls[idx],
                    agent="financial",
                    tool="slow",
                    args={"value": idx},
                )
            )
        # Both workers are actually running their handler: two calls in, and
        # the reservation counter sits at its cap.
        assert _wait_until(lambda: blocker.calls == 2)
        assert _wait_until(lambda: ex.in_flight == 2)
        # Third call is rejected synchronously, before reaching the pool.
        third = calls[2]
        with pytest.raises(AppError) as excinfo:
            ex.execute(agent="financial", tool="slow", args={"value": 99})
        assert excinfo.value.code == ErrorCode.RATE_LIMITED
        assert excinfo.value.details.get("reason") == "saturated"
        assert third.error is None
        assert ex.in_flight == 2
        # Handler never ran a third time; rejection is audited.
        assert blocker.calls == 2
        saturated = audit.with_outcome("rejected_saturated")
        assert len(saturated) == 1
        assert saturated[0]["tool"] == "slow"
    finally:
        blocker.gate.open()
        for thread in threads:
            thread.join(timeout=_SAFE_WAIT)
        ex.close()
    assert _wait_until(lambda: ex.in_flight == 0)


def test_capacity_stays_occupied_after_caller_timeout() -> None:
    registry = ToolRegistry()
    blocker = _Blocker()
    _register(registry, name="slow", handler=blocker.handler, timeout=0.05)
    audit = _Collector()
    ex = ToolExecutor(registry, audit_sink=audit)
    try:
        with pytest.raises(AppError) as excinfo:
            ex.execute(agent="financial", tool="slow", args={"value": 1})
        # Timeout is reported as GUARDRAIL_BLOCKED, never a silent success.
        assert excinfo.value.code == ErrorCode.GUARDRAIL_BLOCKED
        # The handler is still running: its slot is NOT released by the
        # caller timing out -- only the future's completion releases it.
        assert blocker.calls == 1
        assert _wait_until(lambda: blocker.gate.entered.is_set())
        assert ex.in_flight == 1
        assert len(audit.with_outcome("timeout")) == 1
    finally:
        blocker.gate.open()
        ex.close()
    # After the running handler finishes, the reservation is released.
    assert _wait_until(lambda: ex.in_flight == 0)


def test_capacity_released_after_future_completes() -> None:
    registry = ToolRegistry()
    blocker = _Blocker()
    _register(registry, name="slow", handler=blocker.handler, timeout=30.0)
    ex = ToolExecutor(registry)
    call = _Call()
    thread = _run_in_thread(ex, call, agent="financial", tool="slow", args={"value": 3})
    try:
        assert _wait_until(lambda: blocker.gate.entered.is_set())
        assert ex.in_flight == 1
    finally:
        blocker.gate.open()
        thread.join(timeout=_SAFE_WAIT)
        ex.close()
    assert call.error is None
    assert call.result.value == 3
    assert _wait_until(lambda: ex.in_flight == 0)



# --------------------------------------------------------------------------
# Retry classification and attempt counts
# --------------------------------------------------------------------------


def test_transient_error_retries_exactly_as_configured() -> None:
    registry = ToolRegistry()
    handler = _FailThenOk(_Transient, fail_times=2)
    _register(registry, name="flaky", handler=handler.handler, retryable=True, idempotent=True)
    audit = _Collector()
    ex = ToolExecutor(registry, audit_sink=audit, transient_errors=(_Transient,))
    try:
        result = ex.execute(agent="financial", tool="flaky", args={"value": 5})
    finally:
        ex.close()
    # Two transient failures then success: three attempts total, two retries.
    assert result.value == 5
    assert handler.calls == 3
    ok_records = audit.with_outcome("ok")
    assert len(ok_records) == 1
    assert ok_records[0]["attempt"] == 3
    assert ok_records[0]["retries"] == 2
    assert len(audit.with_outcome("transient_error")) == 2


def test_transient_retries_are_capped_at_two() -> None:
    registry = ToolRegistry()
    handler = _FailThenOk(_Transient, fail_times=99)
    _register(registry, name="flaky", handler=handler.handler, retryable=True, idempotent=True)
    audit = _Collector()
    ex = ToolExecutor(registry, audit_sink=audit, transient_errors=(_Transient,))
    try:
        with pytest.raises(AppError) as excinfo:
            ex.execute(agent="financial", tool="flaky", args={"value": 1})
    finally:
        ex.close()
    # Initial attempt + two retries = three attempts, then it gives up.
    assert handler.calls == 3
    assert excinfo.value.code == ErrorCode.GUARDRAIL_BLOCKED
    assert excinfo.value.details.get("reason") == "retries_exhausted"
    assert excinfo.value.details.get("attempts") == 3
    assert len(audit.with_outcome("transient_error")) == 3


def test_timeout_retry_then_success() -> None:
    registry = ToolRegistry()
    handler = _BlockThenOk()
    _register(
        registry, name="slow", handler=handler.handler, timeout=0.05,
        retryable=True, idempotent=True,
    )
    audit = _Collector()
    ex = ToolExecutor(registry, audit_sink=audit)
    try:
        # First attempt blocks (times out); the retry succeeds immediately.
        result = ex.execute(agent="financial", tool="slow", args={"value": 9})
    finally:
        handler.gate.open()
        ex.close()
    assert result.value == 9
    assert handler.calls == 2
    ok_records = audit.with_outcome("ok")
    assert len(ok_records) == 1
    assert ok_records[0]["attempt"] == 2
    assert ok_records[0]["retries"] == 1
    assert len(audit.with_outcome("timeout")) == 1
    # No parked worker is left behind once the gate opens.
    assert _wait_until(lambda: ex.in_flight == 0)


def test_non_idempotent_tool_is_not_retried() -> None:
    registry = ToolRegistry()
    handler = _FailThenOk(_Transient, fail_times=99)
    _register(
        registry, name="write", handler=handler.handler,
        retryable=True, idempotent=False,
    )
    ex = ToolExecutor(registry, transient_errors=(_Transient,))
    try:
        with pytest.raises(AppError):
            ex.execute(agent="financial", tool="write", args={"value": 1})
    finally:
        ex.close()
    # Idempotency is mandatory for a retry: exactly one attempt happens.
    assert handler.calls == 1


def test_non_retryable_tool_is_not_retried() -> None:
    registry = ToolRegistry()
    handler = _FailThenOk(_Transient, fail_times=99)
    _register(
        registry, name="once", handler=handler.handler,
        retryable=False, idempotent=True,
    )
    ex = ToolExecutor(registry, transient_errors=(_Transient,))
    try:
        with pytest.raises(AppError):
            ex.execute(agent="financial", tool="once", args={"value": 1})
    finally:
        ex.close()
    assert handler.calls == 1


def test_arbitrary_exception_is_internal_error_not_retried() -> None:
    registry = ToolRegistry()
    raiser = _Raiser(lambda: ValueError("boom"))
    _register(
        registry, name="boom", handler=raiser.handler,
        retryable=True, idempotent=True,
    )
    audit = _Collector()
    ex = ToolExecutor(registry, audit_sink=audit, transient_errors=(_Transient,))
    try:
        with pytest.raises(AppError) as excinfo:
            ex.execute(agent="financial", tool="boom", args={"value": 1})
    finally:
        ex.close()
    # An untranslated exception is a tool defect and is never retried.
    assert excinfo.value.code == ErrorCode.INTERNAL_ERROR
    assert raiser.calls == 1
    assert len(audit.with_outcome("error")) == 1


def test_app_error_from_handler_is_not_retried() -> None:
    registry = ToolRegistry()

    def raise_app(inp: _EchoIn) -> _EchoOut:
        raise AppError(ErrorCode.VALIDATION_ERROR, "domain rejection")

    _register(registry, name="domain", handler=raise_app, retryable=True, idempotent=True)
    audit = _Collector()
    ex = ToolExecutor(registry, audit_sink=audit)
    try:
        with pytest.raises(AppError) as excinfo:
            ex.execute(agent="financial", tool="domain", args={"value": 1})
    finally:
        ex.close()
    # The original code is preserved; the executor never retries an AppError.
    assert excinfo.value.code == ErrorCode.VALIDATION_ERROR
    assert len(audit.with_outcome("error")) == 1



# --------------------------------------------------------------------------
# Deadlines: per-agent, per-run and timeout-vs-remaining
# --------------------------------------------------------------------------


def test_run_deadline_exceeded_rejects_before_submission() -> None:
    registry = ToolRegistry()
    echo = _Echo()
    _register(registry, name="ok", handler=echo.handler)
    clock = _Clock(start=1000.0)
    audit = _Collector()
    ex = ToolExecutor(
        registry, clock=clock, run_deadline_seconds=10.0, audit_sink=audit
    )
    try:
        clock.advance(11.0)  # run window (600s default overridden to 10s) exhausted
        with pytest.raises(AppError) as excinfo:
            ex.execute(agent="financial", tool="ok", args={"value": 1})
    finally:
        ex.close()
    assert excinfo.value.code == ErrorCode.RATE_LIMITED
    assert excinfo.value.details.get("reason") == "run_deadline"
    assert echo.calls == 0
    assert len(audit.with_outcome("rejected_deadline")) == 1


def test_agent_deadline_exceeded_rejects_before_submission() -> None:
    registry = ToolRegistry()
    echo = _Echo()
    # Tool timeout fits the 5s agent window so the first call can succeed and
    # anchor the agent's window; the second call overruns it.
    _register(registry, name="ok", handler=echo.handler, timeout=1.0)
    clock = _Clock(start=1000.0)
    audit = _Collector()
    ex = ToolExecutor(
        registry, clock=clock, run_deadline_seconds=600.0,
        agent_deadline_seconds=5.0, audit_sink=audit,
    )
    try:
        # First call anchors the agent window at t=1000.
        assert ex.execute(agent="financial", tool="ok", args={"value": 1}).value == 1
        assert echo.calls == 1
        clock.advance(6.0)  # agent window (5s) exhausted, run window still open
        with pytest.raises(AppError) as excinfo:
            ex.execute(agent="financial", tool="ok", args={"value": 2})
    finally:
        ex.close()
    assert excinfo.value.code == ErrorCode.RATE_LIMITED
    assert excinfo.value.details.get("reason") == "agent_deadline"
    assert echo.calls == 1  # second call never ran
    assert len(audit.with_outcome("rejected_deadline")) == 1


def test_timeout_would_exceed_remaining_deadline_is_rejected() -> None:
    registry = ToolRegistry()
    echo = _Echo()
    # A 30s tool timeout cannot fit inside a 10s agent window.
    _register(registry, name="slow", handler=echo.handler, timeout=30.0)
    clock = _Clock(start=1000.0)
    audit = _Collector()
    ex = ToolExecutor(
        registry, clock=clock, run_deadline_seconds=600.0,
        agent_deadline_seconds=10.0, audit_sink=audit,
    )
    try:
        with pytest.raises(AppError) as excinfo:
            ex.execute(agent="financial", tool="slow", args={"value": 1})
    finally:
        ex.close()
    assert excinfo.value.code == ErrorCode.RATE_LIMITED
    assert excinfo.value.details.get("reason") == "timeout_exceeds_deadline"
    assert echo.calls == 0
    assert len(audit.with_outcome("rejected_deadline")) == 1


# --------------------------------------------------------------------------
# Audit sanitisation and lifecycle
# --------------------------------------------------------------------------


def test_audit_never_logs_raw_arguments_or_secrets() -> None:
    registry = ToolRegistry()
    echo = _Echo()
    _register(registry, name="ok", handler=echo.handler)
    audit = _Collector()
    ex = ToolExecutor(registry, run_id="run-secret", audit_sink=audit)
    try:
        ex.execute(
            run_id="run-secret",
            agent="financial",
            tool="ok",
            args={"value": 1, "token": "sk-SUPER-SECRET-VALUE"},
        )
    finally:
        ex.close()
    assert len(audit.records) == 1
    serialized = json.dumps(audit.records[0], default=str)
    assert "sk-SUPER-SECRET-VALUE" not in serialized
    assert "token" not in audit.records[0]
    # The sanitized hash is still present and well-formed.
    assert re.fullmatch(r"[0-9a-f]{16}", audit.records[0]["args_hash"])


def test_close_prevents_new_calls() -> None:
    registry = ToolRegistry()
    echo = _Echo()
    _register(registry, name="ok", handler=echo.handler)
    audit = _Collector()
    ex = ToolExecutor(registry, audit_sink=audit)
    ex.close()
    with pytest.raises(AppError) as excinfo:
        ex.execute(agent="financial", tool="ok", args={"value": 1})
    assert excinfo.value.code == ErrorCode.INTERNAL_ERROR
    assert echo.calls == 0
    assert len(audit.with_outcome("rejected_closed")) == 1


def test_close_does_not_block_waiting_for_running_handlers() -> None:
    registry = ToolRegistry()
    blocker = _Blocker()
    _register(registry, name="slow", handler=blocker.handler, timeout=30.0)
    ex = ToolExecutor(registry)
    call = _Call()
    thread = _run_in_thread(ex, call, agent="financial", tool="slow", args={"value": 1})
    try:
        assert _wait_until(lambda: blocker.gate.entered.is_set())
        # close() uses shutdown(wait=False): it returns promptly even though a
        # handler is still running. A blocked running thread is NOT force-stopped.
        start = time.monotonic()
        ex.close()
        assert time.monotonic() - start < _SAFE_WAIT
    finally:
        blocker.gate.open()
        thread.join(timeout=_SAFE_WAIT)
    assert call.error is None
    assert call.result.value == 1
    assert _wait_until(lambda: ex.in_flight == 0)

