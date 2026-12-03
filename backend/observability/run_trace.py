"""Per-run trace collection: agent steps, LLM calls and run counters (M8 P1 step 6).

Design:

- **One ``RunRecorder`` per run.** ``AnalysisRunner.start`` creates it together with
  the run's own compiled graph and its own instrumented chat model, and keeps it with
  the paused run. Nothing is global or thread-local, so concurrent runs cannot see
  each other's records; the recorder's lock only guards its own lists.
- **Steps:** ``instrument_node`` wraps every node of the orchestration graph. Each
  execution becomes one ``StepRecord`` with status ``ok``, ``error`` (the exception
  propagates unchanged) or ``interrupted`` (the ``scenario_confirm`` pause). LangGraph
  re-executes an interrupted node on resume, so that node appears again as a new step.
- **LLM calls:** ``InstrumentedChatModel`` wraps the run's chat model. Each provider
  request becomes one ``LLMCallRecord``: SHA-256 hashes of the prompt and response
  (never the text), the provider's reported token counts (``None`` when absent or
  invalid, never estimated), latency, and ``ok``/``error`` with the exception class
  name only. Its ``purpose`` is the node that made the call.
- **Counters:** after a node returns a plain update, the wrapper writes the run's
  running totals (``llm_calls``, ``retries``, ``tokens_in``/``tokens_out``) into
  ``counters``, keeping ``replans``/``tool_calls`` as they are, and only when a value
  changed. Totals are cumulative for the run, so a pause/resume keeps them right.
- **Persistence** is the caller's: ``pending()`` returns records not yet saved,
  ``mark_saved`` advances after a successful commit. Every save point inserts only
  new records, so a resumed run neither loses nor duplicates steps.

- **Run limits (guardrail 13):** the recorder also carries the run's token budget and execution
  deadline. A new LLM call is refused once the tokens reported so far reach the budget (a single
  call may overshoot it: usage is never estimated in advance, and calls whose provider reports no
  usage count as zero). No node and no LLM call is started after the deadline; the deadline clock
  runs only while the graph executes, never during the wait for a scenario confirmation, and an
  in-flight provider request is not interrupted (the HTTP client's own timeout bounds it). Both
  stops raise ``GUARDRAIL_BLOCKED`` errors that the analysis runner stores as the run's error.

- **Progress hooks (Stage 4C-1):** an optional ``progress`` sink (``ProgressSink``, implemented
  by ``run_progress.RunProgress``) is told about node starts/ends, guardrail events and LLM calls.
  It is *inert*: without a sink nothing below changes, and with one the recorder's own records,
  counters, limits and ``pending()``/``mark_saved()`` behave exactly the same. A sink failure is
  swallowed here, so progress reporting can never fail or alter a run.

Summaries hold names and counts only (state status, keys written, routing target);
state values, prompts, scenario text and model output are never recorded.
"""

from __future__ import annotations

import hashlib
import logging
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from langgraph.errors import GraphBubbleUp
from langgraph.types import Command

from backend.agents.llm import ChatCompletion, ChatModel, usage_count
from backend.agents.state import RunCounters
from backend.core.errors import AppError, ErrorCode

logger = logging.getLogger(__name__)

StepStatus = Literal["ok", "error", "interrupted"]
CallStatus = Literal["ok", "error"]


class ProgressSink(Protocol):
    """Receives a run's progress as it happens (see ``run_progress.RunProgress``)."""

    def emit(self, event_type: str, payload: Mapping[str, Any] | None = None) -> None: ...

    def flush(self) -> bool: ...

#: ``details["rule"]`` of the two run-stopping guardrail-13 errors.
RULE_TOKEN_BUDGET = "token_budget"
RULE_RUN_TIMEOUT = "run_timeout"


class RunLimitExceeded(AppError):
    """A run budget stopped the run: ``GUARDRAIL_BLOCKED`` with the rule named in ``details``."""

    def __init__(self, rule: str, message: str, details: dict[str, Any]) -> None:
        super().__init__(ErrorCode.GUARDRAIL_BLOCKED, message, {"rule": rule, **details})
        self.rule = rule


class TokenBudgetExceeded(RunLimitExceeded):
    """The run's token budget is used up; no further LLM call was started."""


class RunTimeoutExceeded(RunLimitExceeded):
    """The run's execution deadline passed; the next node or LLM call was not started."""

#: Node -> agent (agents.md §1-§3); deterministic nodes have no agent.
AGENT_BY_NODE: dict[str, str] = {
    "supervisor": "supervisor",
    "supervisor_gate": "supervisor",
    "financial": "financial",
    "market": "market",
    "operational": "operational",
    "macro": "macro",
    "scenario_translator": "scenario_translator",
    "mitigation": "mitigation",
    "report": "report",
}


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def prompt_sha(system: str, user: str) -> str:
    """Hash of one request's messages (agents.md §5: prompt hash logged per call)."""
    return sha256_text(f"system\x00{system}\x00user\x00{user}")


@dataclass(frozen=True)
class StepRecord:
    seq: int
    node: str
    agent: str | None
    status: StepStatus
    latency_ms: int
    input_summary: dict[str, Any]
    output_summary: dict[str, Any]
    error: dict[str, Any] | None
    tool_calls: list[Any] = field(default_factory=list)


@dataclass(frozen=True)
class LLMCallRecord:
    seq: int
    provider: str | None
    model: str | None
    purpose: str | None
    prompt_sha: str
    response_sha: str | None
    tokens_in: int | None
    tokens_out: int | None
    latency_ms: int
    status: CallStatus
    error_type: str | None


class RunRecorder:
    """Trace records and running totals of exactly one run."""

    def __init__(
        self,
        *,
        token_budget: int | None = None,
        timeout_seconds: float | None = None,
        clock: Callable[[], float] = time.monotonic,
        progress: ProgressSink | None = None,
    ) -> None:
        #: Optional live-progress sink (Stage 4C-1); ``None``: the recorder is exactly as before.
        self._progress = progress
        self._announced: str | None = None
        #: Guardrail 13 limits; ``None`` means unlimited. Enforced by ``check_*`` below.
        self.token_budget = token_budget
        self.timeout_seconds = timeout_seconds
        self._clock = clock
        self._active_seconds = 0.0
        self._clock_started: float | None = None
        self._lock = threading.Lock()
        self._steps: list[StepRecord] = []
        self._calls: list[LLMCallRecord] = []
        self._saved_steps = 0
        self._saved_calls = 0
        self._node: str | None = None
        self._node_calls = 0
        self.llm_calls = 0
        self.retries = 0
        self.tokens_in = 0
        self.tokens_out = 0
        #: Calls whose provider reported no usable token count (counted as zero, never estimated).
        self.calls_without_usage = 0

    # execution clock and limits (guardrail 13) --------------------------------------------

    def resume_clock(self) -> None:
        """Start counting execution time (a graph invocation begins or resumes)."""
        with self._lock:
            if self._clock_started is None:
                self._clock_started = self._clock()

    def pause_clock(self) -> None:
        """Stop counting (the invocation ended or paused for a human confirmation)."""
        with self._lock:
            if self._clock_started is not None:
                self._active_seconds += self._clock() - self._clock_started
                self._clock_started = None

    @property
    def elapsed_seconds(self) -> float:
        """Execution time so far; the wait for a human confirmation is not included."""
        with self._lock:
            running = 0.0 if self._clock_started is None else self._clock() - self._clock_started
            return self._active_seconds + running

    def check_deadline(self, what: str) -> None:
        """Raise ``RunTimeoutExceeded`` when the deadline has passed (``what`` was not started)."""
        if self.timeout_seconds is None:
            return
        elapsed = self.elapsed_seconds
        if elapsed >= self.timeout_seconds:
            raise RunTimeoutExceeded(
                RULE_RUN_TIMEOUT,
                f"run time limit of {self.timeout_seconds:g}s reached after {elapsed:.0f}s of "
                f"execution; {what} was not started",
                {
                    "timeout_seconds": self.timeout_seconds,
                    "elapsed_seconds": round(elapsed, 1),
                    "not_started": what,
                },
            )

    def check_token_budget(self) -> None:
        """Raise ``TokenBudgetExceeded`` when the tokens reported so far reach the budget."""
        if self.token_budget is None:
            return
        with self._lock:
            used = self.tokens_in + self.tokens_out
            snapshot = {
                "budget": self.token_budget,
                "tokens_used": used,
                "tokens_in": self.tokens_in,
                "tokens_out": self.tokens_out,
                "llm_calls": self.llm_calls,
                "calls_without_usage": self.calls_without_usage,
                "node": self._node,
            }
        if used >= self.token_budget:
            raise TokenBudgetExceeded(
                RULE_TOKEN_BUDGET,
                f"token budget exhausted: {used} of {self.token_budget} tokens used; no further "
                "LLM call was started (only tokens the provider reported are counted)",
                snapshot,
            )

    def enforce_before_llm_call(self) -> None:
        """Both limits, checked before a new LLM request is sent."""
        self.check_deadline("an LLM call")
        self.check_token_budget()

    # progress hooks (inert without a sink) ---------------------------------------------------

    def _tell(self, event_type: str, payload: Mapping[str, Any], *, flush: bool = False) -> None:
        """Pass an event to the sink. Never raises, never holds the recorder lock."""
        sink = self._progress
        if sink is None:
            return
        try:
            sink.emit(event_type, payload)
            if flush:
                sink.flush()
        except Exception:  # noqa: BLE001 - progress reporting must never affect the run
            logger.exception("progress sink failed (ignored)")

    def announce_node(self, node: str) -> None:
        """A node is about to execute (called after the deadline check, so a refused node is
        never announced)."""
        if self._progress is None:
            return
        self._announced = node
        # flushed at once, so a watcher sees the node as in progress while it runs (a node can
        # spend seconds inside one LLM call before its next flush point)
        self._tell("node_started", {"node": node, "agent": AGENT_BY_NODE.get(node)}, flush=True)

    def record_guardrail_events(self, result: Any) -> None:
        """Pass the guardrail events of a node result to the sink (lifecycle events are skipped:
        ``node_started``/``node_completed`` already carry them)."""
        if self._progress is None:
            return
        update = result.update if isinstance(result, Command) else result
        if not isinstance(update, Mapping):
            return
        raw = update.get("guardrail_events")
        events = raw if isinstance(raw, list | tuple) else ([] if raw is None else [raw])
        for event in events:
            rule = getattr(event, "rule", None)
            if rule is None or rule == "node_execution":
                continue
            self._tell(
                "guardrail_event",
                {
                    "rule": str(rule),
                    "severity": str(getattr(event, "severity", "")),
                    "action": str(getattr(event, "action", "")),
                    "detail": str(getattr(event, "detail", "")),
                },
            )

    def _after_step(self, record: StepRecord) -> None:
        if self._progress is None:
            return
        announced = self._announced == record.node
        self._announced = None
        if not announced:
            return  # e.g. refused at the deadline before it started: the terminal event explains
        if record.status == "interrupted":
            self._tell(
                "node_interrupted",
                {"node": record.node, "agent": record.agent, "latency_ms": record.latency_ms},
                flush=True,
            )
            return
        summary = {
            "llm_calls": record.output_summary.get("llm_calls"),
            "keys": record.output_summary.get("keys"),
        }
        payload: dict[str, Any] = {
            "node": record.node,
            "agent": record.agent,
            "status": "ok" if record.status == "ok" else "error",
            "latency_ms": record.latency_ms,
            "summary": summary,
        }
        if record.error is not None:
            payload["error"] = dict(record.error)
        self._tell("node_completed", payload, flush=True)

    def _after_call(self, record: LLMCallRecord) -> None:
        if self._progress is None:
            return
        payload: dict[str, Any] = {
            "purpose": record.purpose,
            "provider": record.provider,
            "model": record.model,
            "tokens_in": record.tokens_in,
            "tokens_out": record.tokens_out,
            "status": record.status,
            "latency_ms": record.latency_ms,
        }
        if record.error_type is not None:
            payload["error_type"] = record.error_type
        self._tell("llm_call", payload, flush=True)

    # steps --------------------------------------------------------------------------------

    def begin_step(self, node: str) -> None:
        with self._lock:
            self._node = node
            self._node_calls = 0

    def end_step(
        self,
        node: str,
        status: StepStatus,
        *,
        latency_ms: int,
        input_summary: dict[str, Any],
        output_summary: dict[str, Any],
        error: dict[str, Any] | None = None,
    ) -> StepRecord:
        with self._lock:
            record = StepRecord(
                seq=len(self._steps),
                node=node,
                agent=AGENT_BY_NODE.get(node),
                status=status,
                latency_ms=latency_ms,
                input_summary=input_summary,
                output_summary=output_summary,
                error=error,
            )
            self._steps.append(record)
            self._node = None
            self._node_calls = 0
        self._after_step(record)
        return record

    @property
    def node_llm_calls(self) -> int:
        """LLM calls made so far by the node currently executing."""
        with self._lock:
            return self._node_calls

    # LLM calls ----------------------------------------------------------------------------

    def record_llm_call(
        self,
        *,
        provider: str | None,
        model: str | None,
        prompt_sha: str,
        response_sha: str | None,
        tokens_in: int | None,
        tokens_out: int | None,
        latency_ms: int,
        status: CallStatus,
        error_type: str | None = None,
    ) -> LLMCallRecord:
        with self._lock:
            if self._node_calls > 0:
                self.retries += 1  # a further attempt inside the same node execution
            self._node_calls += 1
            self.llm_calls += 1
            self.tokens_in += tokens_in or 0
            self.tokens_out += tokens_out or 0
            if tokens_in is None and tokens_out is None:
                self.calls_without_usage += 1
            record = LLMCallRecord(
                seq=len(self._calls),
                provider=provider,
                model=model,
                purpose=self._node,
                prompt_sha=prompt_sha,
                response_sha=response_sha,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                latency_ms=latency_ms,
                status=status,
                error_type=error_type,
            )
            self._calls.append(record)
        self._after_call(record)
        return record

    # totals and persistence ---------------------------------------------------------------

    def counters(self, base: RunCounters) -> RunCounters:
        """``base`` with this run's LLM totals (replans/tool_calls kept)."""
        with self._lock:
            return base.model_copy(
                update={
                    "llm_calls": self.llm_calls,
                    "retries": self.retries,
                    "tokens_in": self.tokens_in,
                    "tokens_out": self.tokens_out,
                }
            )

    @property
    def steps(self) -> tuple[StepRecord, ...]:
        with self._lock:
            return tuple(self._steps)

    @property
    def calls(self) -> tuple[LLMCallRecord, ...]:
        with self._lock:
            return tuple(self._calls)

    def pending(self) -> tuple[list[StepRecord], list[LLMCallRecord]]:
        """Records not yet saved, in sequence order."""
        with self._lock:
            return list(self._steps[self._saved_steps :]), list(self._calls[self._saved_calls :])

    def mark_saved(self, steps: int, calls: int) -> None:
        """Advance the saved marks after the records from ``pending()`` were committed."""
        with self._lock:
            self._saved_steps = min(len(self._steps), self._saved_steps + steps)
            self._saved_calls = min(len(self._calls), self._saved_calls + calls)


# --- chat model ---------------------------------------------------------------------------


def _elapsed_ms(start: float) -> int:
    return max(0, round((time.perf_counter() - start) * 1000))


def _text_attr(obj: Any, name: str) -> str | None:
    value = getattr(obj, name, None)
    return value if isinstance(value, str) and value else None


class InstrumentedChatModel:
    """A run's chat model that records every request on the run's recorder."""

    def __init__(self, model: ChatModel, recorder: RunRecorder) -> None:
        #: Read by ``llm.model_label`` so provenance names the real model class.
        self.wrapped_model = model
        self._recorder = recorder

    def _complete(self, system: str, user: str) -> ChatCompletion:
        with_usage = getattr(self.wrapped_model, "complete_with_usage", None)
        if callable(with_usage):
            result = with_usage(system=system, user=user)
            return ChatCompletion(
                str(result.text), usage_count(result.tokens_in), usage_count(result.tokens_out)
            )
        return ChatCompletion(self.wrapped_model.complete(system=system, user=user), None, None)

    def complete(self, *, system: str, user: str) -> str:
        self._recorder.enforce_before_llm_call()  # a refused call is never sent nor recorded
        request_sha = prompt_sha(system, user)
        provider = _text_attr(self.wrapped_model, "provider")
        model = _text_attr(self.wrapped_model, "model_name")
        start = time.perf_counter()
        try:
            completion = self._complete(system, user)
        except Exception as exc:
            self._recorder.record_llm_call(
                provider=provider,
                model=model,
                prompt_sha=request_sha,
                response_sha=None,
                tokens_in=None,
                tokens_out=None,
                latency_ms=_elapsed_ms(start),
                status="error",
                error_type=type(exc).__name__,
            )
            raise
        self._recorder.record_llm_call(
            provider=provider,
            model=model,
            prompt_sha=request_sha,
            response_sha=sha256_text(completion.text),
            tokens_in=completion.tokens_in,
            tokens_out=completion.tokens_out,
            latency_ms=_elapsed_ms(start),
            status="ok",
        )
        return completion.text


def instrument_model(model: ChatModel | None, recorder: RunRecorder) -> ChatModel | None:
    """``model`` wrapped for ``recorder`` (``None`` stays ``None``: no LLM configured)."""
    return None if model is None else InstrumentedChatModel(model, recorder)


# --- nodes --------------------------------------------------------------------------------


def _input_summary(state: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "state_status": state.get("status"),
        "guardrail_events": len(state.get("guardrail_events") or []),
    }


def _output_summary(result: Any, llm_calls: int) -> dict[str, Any]:
    summary: dict[str, Any] = {"llm_calls": llm_calls}
    if isinstance(result, Command):
        goto: Any = result.goto
        if isinstance(goto, str):
            summary["goto"] = goto
        else:
            targets = goto if isinstance(goto, (list, tuple)) else [goto]
            summary["goto"] = [getattr(t, "node", str(t)) for t in targets if t is not None]
        update = result.update
        summary["keys"] = sorted(update) if isinstance(update, Mapping) else []
    elif isinstance(result, Mapping):
        summary["keys"] = sorted(result)
    else:
        summary["keys"] = []
    return summary


def _error_summary(exc: BaseException) -> dict[str, Any]:
    error: dict[str, Any] = {"type": type(exc).__name__}
    if isinstance(exc, AppError):
        error["code"] = exc.code
    return error


def _with_counters(result: Any, state: Mapping[str, Any], recorder: RunRecorder) -> Any:
    """Add the run's LLM totals to a plain update when they changed (Commands untouched)."""
    if isinstance(result, Command) or not (result is None or isinstance(result, Mapping)):
        return result
    update = dict(result or {})
    base = update.get("counters")
    if not isinstance(base, RunCounters):
        base = state.get("counters") or RunCounters()
    current = recorder.counters(base)
    if current == base:
        return result
    update["counters"] = current
    return update


def instrument_node(
    node: str, fn: Callable[[Any], Any], recorder: RunRecorder
) -> Callable[[Any], Any]:
    """Record each execution of ``fn`` as one step of ``recorder``'s run."""

    def instrumented(state: Any) -> Any:
        recorder.begin_step(node)
        summary_in = _input_summary(state)
        start = time.perf_counter()
        try:
            recorder.check_deadline(f"node '{node}'")  # no node starts after the deadline
            recorder.announce_node(node)
            result = fn(state)
        except GraphBubbleUp:  # the scenario_confirm interrupt: control flow, not failure
            recorder.end_step(
                node,
                "interrupted",
                latency_ms=_elapsed_ms(start),
                input_summary=summary_in,
                output_summary={"llm_calls": recorder.node_llm_calls, "keys": []},
            )
            raise
        except Exception as exc:
            recorder.end_step(
                node,
                "error",
                latency_ms=_elapsed_ms(start),
                input_summary=summary_in,
                output_summary={"llm_calls": recorder.node_llm_calls, "keys": []},
                error=_error_summary(exc),
            )
            raise
        result = _with_counters(result, state, recorder)
        recorder.record_guardrail_events(result)
        recorder.end_step(
            node,
            "ok",
            latency_ms=_elapsed_ms(start),
            input_summary=summary_in,
            output_summary=_output_summary(result, recorder.node_llm_calls),
        )
        return result

    return instrumented
