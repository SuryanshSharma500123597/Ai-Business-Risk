"""M8 P1 step 6: per-run recorder, instrumented chat model, node wrapper, usage parsing."""

from __future__ import annotations

import json
from dataclasses import asdict
from typing import Any

import httpx
import pytest
from langgraph.errors import GraphInterrupt
from langgraph.types import Command

from backend.agents import llm
from backend.agents.llm import (
    MAX_TOKEN_COUNT,
    ChatCompletion,
    OpenAICompatChatModel,
    model_label,
    usage_count,
)
from backend.agents.state import RunCounters
from backend.core.errors import AppError, ErrorCode
from backend.observability.run_trace import (
    InstrumentedChatModel,
    RunRecorder,
    instrument_model,
    instrument_node,
    prompt_sha,
    sha256_text,
)
from backend.tests.agents.fakes import FakeChatModel, UsageFakeChatModel

SYSTEM = "You are the supervisor. Plan the analysis."
USER = "Company data: confidential-figure-123"


def _in_step(recorder: RunRecorder, node: str, fn: Any) -> Any:
    recorder.begin_step(node)
    try:
        return fn()
    finally:
        recorder.end_step(node, "ok", latency_ms=0, input_summary={}, output_summary={})


# --- usage parsing ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (0, 0),
        (42, 42),
        (2_147_483_647, 2_147_483_647),  # PostgreSQL INTEGER maximum
        (2_147_483_648, None),  # one above: rejected, not clamped
        (10**12, None),
        (-1, None),
        (-(10**12), None),
        (True, None),
        (False, None),
        (1.5, None),
        (12.0, None),
        ("12", None),
        (None, None),
    ],
)
def test_usage_count_accepts_only_integers_in_the_column_range(
    value: object, expected: int | None
) -> None:
    assert usage_count(value) == expected
    assert MAX_TOKEN_COUNT == 2**31 - 1


def test_oversized_reported_usage_is_recorded_as_none() -> None:
    recorder = RunRecorder()
    model = InstrumentedChatModel(UsageFakeChatModel(usage=(10**12, 2_147_483_648)), recorder)
    _in_step(recorder, "supervisor", lambda: model.complete(system=SYSTEM, user=USER))
    (call,) = recorder.calls
    assert (call.tokens_in, call.tokens_out, call.status) == (None, None, "ok")
    assert (recorder.tokens_in, recorder.tokens_out) == (0, 0)  # nothing added, nothing clamped


# --- instrumented chat model ---------------------------------------------------------------


def test_call_with_usage_records_hashes_tokens_provider_and_purpose() -> None:
    recorder = RunRecorder()
    model = InstrumentedChatModel(UsageFakeChatModel(usage=(120, 30)), recorder)
    text = _in_step(recorder, "supervisor", lambda: model.complete(system=SYSTEM, user=USER))
    (call,) = recorder.calls
    assert call.status == "ok" and call.error_type is None
    assert (call.tokens_in, call.tokens_out) == (120, 30)
    assert (call.provider, call.model, call.purpose) == (
        "fake-provider",
        "fake-model-1",
        "supervisor",
    )
    assert call.prompt_sha == prompt_sha(SYSTEM, USER)
    assert call.response_sha == sha256_text(text)
    assert (recorder.llm_calls, recorder.tokens_in, recorder.tokens_out) == (1, 120, 30)


def test_missing_usage_is_recorded_as_none_never_estimated() -> None:
    recorder = RunRecorder()
    model = InstrumentedChatModel(FakeChatModel(), recorder)  # no complete_with_usage
    _in_step(recorder, "financial", lambda: model.complete(system=SYSTEM, user=USER))
    (call,) = recorder.calls
    assert (call.tokens_in, call.tokens_out, call.provider, call.model) == (None, None, None, None)
    assert (recorder.llm_calls, recorder.tokens_in, recorder.tokens_out) == (1, 0, 0)


def test_invalid_reported_usage_is_dropped() -> None:
    recorder = RunRecorder()
    model = InstrumentedChatModel(UsageFakeChatModel(usage=(-5, "many")), recorder)
    _in_step(recorder, "market", lambda: model.complete(system=SYSTEM, user=USER))
    assert (recorder.calls[0].tokens_in, recorder.calls[0].tokens_out) == (None, None)


def test_provider_error_is_recorded_and_reraised() -> None:
    recorder = RunRecorder()
    model = InstrumentedChatModel(FakeChatModel(fail_for={"supervisor"}), recorder)
    with pytest.raises(llm.ProviderUnavailable):
        _in_step(recorder, "supervisor", lambda: model.complete(system=SYSTEM, user=USER))
    (call,) = recorder.calls
    assert (call.status, call.error_type, call.response_sha) == (
        "error",
        "ProviderUnavailable",
        None,
    )
    assert recorder.llm_calls == 1


def test_prompts_and_responses_are_never_stored() -> None:
    recorder = RunRecorder()
    model = InstrumentedChatModel(UsageFakeChatModel(), recorder)
    text = _in_step(recorder, "supervisor", lambda: model.complete(system=SYSTEM, user=USER))
    dumped = json.dumps([asdict(c) for c in recorder.calls] + [asdict(s) for s in recorder.steps])
    for secret in (SYSTEM, USER, "confidential-figure-123", text):
        assert secret not in dumped


def test_retries_count_further_calls_in_one_node_execution_only() -> None:
    recorder = RunRecorder()
    model = InstrumentedChatModel(FakeChatModel(), recorder)

    def twice() -> None:
        model.complete(system=SYSTEM, user=USER)
        model.complete(system=SYSTEM, user=USER)

    _in_step(recorder, "supervisor", twice)
    _in_step(recorder, "financial", lambda: model.complete(system=SYSTEM, user=USER))
    assert (recorder.llm_calls, recorder.retries) == (3, 1)
    assert [c.seq for c in recorder.calls] == [0, 1, 2]


def test_model_label_unwraps_the_instrumentation() -> None:
    fake = FakeChatModel()
    assert model_label(InstrumentedChatModel(fake, RunRecorder())) == "FakeChatModel"
    assert model_label(fake) == "FakeChatModel"
    assert instrument_model(None, RunRecorder()) is None


# --- OpenAI-compatible adapter: usage from the response --------------------------------


def _client(monkeypatch: pytest.MonkeyPatch, body: object, status: int = 200) -> Any:
    sent: dict[str, Any] = {}

    def fake_post(url: str, **kwargs: Any) -> httpx.Response:
        sent.update(kwargs)
        return httpx.Response(status, json=body, request=httpx.Request("POST", url))

    monkeypatch.setattr(llm.httpx, "post", fake_post)
    return sent


def test_adapter_reads_usage_when_present(monkeypatch: pytest.MonkeyPatch) -> None:
    _client(
        monkeypatch,
        {"choices": [{"message": {"content": "hi"}}],
         "usage": {"prompt_tokens": 9, "completion_tokens": 4}},
    )
    model = OpenAICompatChatModel(base_url="http://x", api_key="k", model="m", provider="glm")
    assert model.complete_with_usage(system="s", user="u") == ChatCompletion("hi", 9, 4)
    assert model.complete(system="s", user="u") == "hi"
    assert (model.provider, model.model_name) == ("glm", "m")


@pytest.mark.parametrize(
    "usage",
    [
        None,
        "x",
        {},
        {"prompt_tokens": None},
        {"prompt_tokens": -3, "completion_tokens": "7"},
        {"prompt_tokens": 2_147_483_648, "completion_tokens": 10**12},
    ],
)
def test_adapter_missing_or_invalid_usage_is_none(
    monkeypatch: pytest.MonkeyPatch, usage: object
) -> None:
    body: dict[str, Any] = {"choices": [{"message": {"content": "hi"}}]}
    if usage is not None:
        body["usage"] = usage
    _client(monkeypatch, body)
    model = OpenAICompatChatModel(base_url="http://x", api_key="k", model="m")
    assert model.complete_with_usage(system="s", user="u") == ChatCompletion("hi", None, None)


def test_adapter_http_error_still_raises_provider_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _client(monkeypatch, {"error": "x"}, status=503)
    recorder = RunRecorder()
    model = InstrumentedChatModel(
        OpenAICompatChatModel(base_url="http://x", api_key="secret-key", model="m"), recorder
    )
    with pytest.raises(llm.ProviderUnavailable):
        model.complete(system="s", user="u")
    assert recorder.calls[0].error_type == "ProviderUnavailable"
    assert "secret-key" not in json.dumps(asdict(recorder.calls[0]))


# --- node wrapper -------------------------------------------------------------------------


def test_node_ok_step_records_names_and_counts_only() -> None:
    recorder = RunRecorder()
    node = instrument_node(
        "aggregator", lambda state: {"composite": {"score": 51.2}, "status": "running"}, recorder
    )
    result = node({"status": "running", "guardrail_events": [1, 2]})
    assert result == {"composite": {"score": 51.2}, "status": "running"}  # unchanged: no LLM
    (step,) = recorder.steps
    assert (step.seq, step.node, step.agent, step.status, step.error) == (
        0,
        "aggregator",
        None,
        "ok",
        None,
    )
    assert step.input_summary == {"state_status": "running", "guardrail_events": 2}
    assert step.output_summary == {"llm_calls": 0, "keys": ["composite", "status"]}
    assert "51.2" not in json.dumps(asdict(step))


def test_node_error_step_records_type_and_code_and_reraises() -> None:
    recorder = RunRecorder()

    def boom(state: Any) -> Any:
        raise AppError(ErrorCode.RUN_STATE_INVALID, "secret detail must not be stored")

    with pytest.raises(AppError):
        instrument_node("validate_data", boom, recorder)({})
    (step,) = recorder.steps
    assert step.status == "error"
    assert step.error == {"type": "AppError", "code": ErrorCode.RUN_STATE_INVALID}
    assert "secret detail" not in json.dumps(asdict(step))


def test_node_interrupt_is_recorded_as_interrupted() -> None:
    recorder = RunRecorder()

    def pause(state: Any) -> Any:
        raise GraphInterrupt(())

    with pytest.raises(GraphInterrupt):
        instrument_node("scenario_translator", pause, recorder)({})
    assert recorder.steps[0].status == "interrupted"
    assert recorder.steps[0].agent == "scenario_translator"


def test_command_results_pass_through_with_routing_summary() -> None:
    recorder = RunRecorder()
    command = Command(goto="finalize", update={"guardrail_events": []})
    out = instrument_node("supervisor_gate", lambda state: command, recorder)({})
    assert out is command
    assert recorder.steps[0].output_summary == {
        "llm_calls": 0,
        "goto": "finalize",
        "keys": ["guardrail_events"],
    }


def test_counters_get_run_totals_and_keep_replans() -> None:
    recorder = RunRecorder()
    model = InstrumentedChatModel(UsageFakeChatModel(usage=(10, 5)), recorder)

    def calls_twice(state: Any) -> dict[str, Any]:
        model.complete(system=SYSTEM, user=USER)
        model.complete(system=SYSTEM, user=USER)
        return {"plan": "p"}

    state = {"counters": RunCounters(replans=1, tool_calls=0)}
    out = instrument_node("supervisor", calls_twice, recorder)(state)
    assert out["counters"] == RunCounters(
        llm_calls=2, retries=1, replans=1, tokens_in=20, tokens_out=10
    )
    assert out["plan"] == "p"
    assert recorder.steps[0].output_summary == {"llm_calls": 2, "keys": ["counters", "plan"]}


def test_pending_returns_only_unsaved_records() -> None:
    recorder = RunRecorder()
    model = InstrumentedChatModel(FakeChatModel(), recorder)
    _in_step(recorder, "supervisor", lambda: model.complete(system=SYSTEM, user=USER))
    steps, calls = recorder.pending()
    assert (len(steps), len(calls)) == (1, 1)
    recorder.mark_saved(len(steps), len(calls))
    assert recorder.pending() == ([], [])
    _in_step(recorder, "financial", lambda: model.complete(system=SYSTEM, user=USER))
    steps, calls = recorder.pending()
    assert [s.seq for s in steps] == [1] and [c.seq for c in calls] == [1]
