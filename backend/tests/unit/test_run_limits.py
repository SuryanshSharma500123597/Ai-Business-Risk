"""Stage 4B, guardrail 13: token budget and execution deadline on the run recorder.

The recorder is driven with a fake clock and fake models, so no test sleeps or touches a network.
"""

from __future__ import annotations

from typing import Any

import pytest

from backend.agents.state import RunBudgets
from backend.core.errors import AppError, ErrorCode
from backend.observability.run_trace import (
    RULE_RUN_TIMEOUT,
    RULE_TOKEN_BUDGET,
    RunRecorder,
    RunTimeoutExceeded,
    TokenBudgetExceeded,
    instrument_model,
    instrument_node,
)
from backend.tests.agents.fakes import FakeChatModel, UsageFakeChatModel

SYSTEM = "You are the supervisor. Plan the analysis."
USER = "ratios"


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _call(model: Any) -> str:
    return str(model.complete(system=SYSTEM, user=USER))


# --- token budget -------------------------------------------------------------------------


def test_defaults_are_unlimited_on_the_recorder_and_documented_on_the_run_budgets() -> None:
    recorder = RunRecorder()
    assert recorder.token_budget is None and recorder.timeout_seconds is None
    recorder.enforce_before_llm_call()  # nothing configured: nothing enforced
    assert RunBudgets().timeout_seconds == 600 and RunBudgets().tokens is None


def test_a_call_is_refused_once_reported_tokens_reach_the_budget() -> None:
    recorder = RunRecorder(token_budget=100)
    inner = UsageFakeChatModel(usage=(60, 50))  # 110 tokens per call
    model = instrument_model(inner, recorder)
    assert model is not None
    _call(model)  # 0 used when started: allowed, and it overshoots the budget (110 > 100)
    assert recorder.tokens_in + recorder.tokens_out == 110
    with pytest.raises(TokenBudgetExceeded) as caught:
        _call(model)
    error = caught.value
    assert isinstance(error, AppError) and error.code == ErrorCode.GUARDRAIL_BLOCKED
    assert error.details["rule"] == RULE_TOKEN_BUDGET
    assert error.details["budget"] == 100 and error.details["tokens_used"] == 110
    assert "token budget exhausted" in error.message
    # the refused call was never sent to the provider nor recorded; usage is preserved
    assert sum(inner.calls.values()) == 1 and len(recorder.calls) == 1
    assert (recorder.tokens_in, recorder.tokens_out, recorder.llm_calls) == (60, 50, 1)


def test_exactly_reaching_the_budget_blocks_but_staying_below_does_not() -> None:
    below = RunRecorder(token_budget=100)
    model = instrument_model(UsageFakeChatModel(usage=(40, 59)), below)
    assert model is not None
    _call(model)
    _call(model)  # 99 used (< 100): the next call may still start
    assert below.llm_calls == 2

    exact = RunRecorder(token_budget=100)
    model = instrument_model(UsageFakeChatModel(usage=(50, 50)), exact)
    assert model is not None
    _call(model)  # reaches 100 exactly
    with pytest.raises(TokenBudgetExceeded):
        _call(model)


def test_no_check_when_no_budget_is_configured() -> None:
    recorder = RunRecorder()
    model = instrument_model(UsageFakeChatModel(usage=(10**6, 10**6)), recorder)
    assert model is not None
    for _ in range(3):
        _call(model)
    assert recorder.llm_calls == 3


def test_providers_that_report_no_usage_are_counted_as_zero_never_estimated() -> None:
    recorder = RunRecorder(token_budget=10)
    model = instrument_model(FakeChatModel(), recorder)  # complete() only: no usage reported
    assert model is not None
    for _ in range(5):
        _call(model)  # the budget can never be reached by tokens nobody reported
    assert recorder.llm_calls == 5
    assert (recorder.tokens_in, recorder.tokens_out) == (0, 0)
    assert recorder.calls_without_usage == 5
    assert all(c.tokens_in is None and c.tokens_out is None for c in recorder.calls)


def test_the_blocked_stop_names_the_node_and_counts_in_the_details() -> None:
    recorder = RunRecorder(token_budget=5)
    model = instrument_model(UsageFakeChatModel(usage=(5, 5)), recorder)
    assert model is not None
    recorder.begin_step("financial")
    _call(model)
    with pytest.raises(TokenBudgetExceeded) as caught:
        _call(model)
    assert caught.value.details["node"] == "financial"
    assert caught.value.details["llm_calls"] == 1


# --- execution deadline ---------------------------------------------------------------------


def test_the_clock_counts_only_while_running() -> None:
    clock = Clock()
    recorder = RunRecorder(timeout_seconds=100, clock=clock)
    assert recorder.elapsed_seconds == 0.0  # not started: nothing elapsed
    recorder.resume_clock()
    clock.advance(30)
    assert recorder.elapsed_seconds == 30
    recorder.pause_clock()
    clock.advance(10_000)  # a human takes hours to confirm a scenario: not execution time
    assert recorder.elapsed_seconds == 30
    recorder.resume_clock()
    clock.advance(20)
    assert recorder.elapsed_seconds == 50
    recorder.pause_clock()
    recorder.pause_clock()  # idempotent
    assert recorder.elapsed_seconds == 50


def test_no_node_starts_after_the_deadline() -> None:
    clock = Clock()
    recorder = RunRecorder(timeout_seconds=60, clock=clock)
    ran: list[str] = []

    def slow(state: dict[str, Any]) -> dict[str, Any]:
        ran.append("slow")
        clock.advance(61)  # the node itself overruns; it is not interrupted
        return {}

    def next_node(state: dict[str, Any]) -> dict[str, Any]:
        ran.append("next")
        return {}

    recorder.resume_clock()
    assert instrument_node("slow", slow, recorder)({}) == {}
    with pytest.raises(RunTimeoutExceeded) as caught:
        instrument_node("next", next_node, recorder)({})
    assert ran == ["slow"]  # the next node never started
    error = caught.value
    assert error.code == ErrorCode.GUARDRAIL_BLOCKED and error.details["rule"] == RULE_RUN_TIMEOUT
    assert error.details["timeout_seconds"] == 60 and error.details["not_started"] == "node 'next'"
    assert "run time limit of 60s" in error.message
    # the refused node is recorded as a failed step, so the partial trace shows where it stopped
    assert [s.node for s in recorder.steps] == ["slow", "next"]
    assert recorder.steps[-1].status == "error"


def test_a_node_started_before_the_deadline_is_not_interrupted() -> None:
    clock = Clock()
    recorder = RunRecorder(timeout_seconds=60, clock=clock)
    recorder.resume_clock()
    clock.advance(59.9)

    def long_node(state: dict[str, Any]) -> dict[str, Any]:
        clock.advance(500)
        return {"done": True}

    assert instrument_node("long", long_node, recorder)({}) == {"done": True}


def test_an_llm_call_is_refused_after_the_deadline_without_reaching_the_provider() -> None:
    clock = Clock()
    recorder = RunRecorder(timeout_seconds=60, clock=clock)
    inner = UsageFakeChatModel()
    model = instrument_model(inner, recorder)
    assert model is not None
    recorder.resume_clock()
    _call(model)
    clock.advance(60)
    with pytest.raises(RunTimeoutExceeded) as caught:
        _call(model)
    assert caught.value.details["not_started"] == "an LLM call"
    assert sum(inner.calls.values()) == 1 and recorder.llm_calls == 1


def test_no_deadline_when_none_is_configured() -> None:
    clock = Clock()
    recorder = RunRecorder(clock=clock)
    recorder.resume_clock()
    clock.advance(10**9)
    recorder.check_deadline("anything")


def test_the_deadline_is_not_reached_during_a_confirmation_pause() -> None:
    clock = Clock()
    recorder = RunRecorder(timeout_seconds=60, clock=clock)
    recorder.resume_clock()
    clock.advance(40)
    recorder.pause_clock()  # paused for scenario_confirm
    clock.advance(86_400)
    recorder.resume_clock()  # resumed
    recorder.check_deadline("node 'stress_engine'")  # 40s of 60s used: allowed
    clock.advance(20)
    with pytest.raises(RunTimeoutExceeded):
        recorder.check_deadline("node 'mitigation'")


def test_the_token_stop_wins_nothing_over_the_deadline_both_use_the_same_error_code() -> None:
    clock = Clock()
    recorder = RunRecorder(token_budget=1, timeout_seconds=1, clock=clock)
    recorder.resume_clock()
    clock.advance(5)
    with pytest.raises(AppError) as caught:
        recorder.enforce_before_llm_call()  # the deadline is checked first
    assert caught.value.details["rule"] == RULE_RUN_TIMEOUT
    assert caught.value.code == ErrorCode.GUARDRAIL_BLOCKED
