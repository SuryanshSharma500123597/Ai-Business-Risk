"""Provider resolution, request shape and failure handling for the Gemini integration.

No test makes a network call: ``httpx.post`` is replaced, and the key used here is a dummy string.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx
import pytest

from backend.agents import llm
from backend.agents.llm import (
    MAX_BACKOFF_SECONDS,
    ChatCompletion,
    OpenAICompatChatModel,
    ProviderUnavailable,
    get_chat_model,
)
from backend.agents.nodes.orchestration import _plan_from_model, _run_specialist
from backend.agents.nodes.scenario import translate_text
from backend.core.config import Settings

DUMMY_KEY = "dummy-key-not-a-real-credential"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"

_PROVIDER_ENV = (
    "LLM_PROVIDER",
    "GEMINI_API_KEY",
    "GEMINI_MODEL",
    "GEMINI_BASE_URL",
    "GLM_API_KEY",
    "GLM_MODEL",
    "GLM_BASE_URL",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "OLLAMA_BASE_URL",
    "OPENROUTER_API_KEY",
    "OPENROUTER_MODEL",
    "OPENROUTER_BASE_URL",
    "LLM_TIMEOUT_SECONDS",
    "LLM_MAX_RETRIES",
    "LLM_RETRY_BACKOFF_SECONDS",
)


@pytest.fixture(autouse=True)
def _clean_provider_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _PROVIDER_ENV:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Record the backoff waits instead of sleeping through them."""
    waited: list[float] = []
    monkeypatch.setattr(llm.time, "sleep", waited.append)
    return waited


def _gemini(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "llm_provider": "gemini",
        "gemini_api_key": DUMMY_KEY,
        "gemini_model": "test-model-id",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


class _Response:
    def __init__(
        self, status_code: int = 200, body: Any = None, headers: dict[str, str] | None = None
    ) -> None:
        self.status_code = status_code
        self._body = body
        self.headers = headers or {}

    def json(self) -> Any:
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


# --- provider resolution -----------------------------------------------------------------


def test_gemini_resolves_to_the_openai_compatible_client() -> None:
    model = get_chat_model(_gemini())
    assert isinstance(model, OpenAICompatChatModel)
    assert (model.provider, model.model_name) == ("gemini", "test-model-id")
    assert model._endpoint() == GEMINI_URL


def test_gemini_needs_key_and_model_and_never_guesses_a_model() -> None:
    assert Settings(_env_file=None).gemini_model == ""  # no default model id
    assert _gemini(gemini_model="").llm_configured is False
    assert get_chat_model(_gemini(gemini_model="")) is None
    assert _gemini(gemini_api_key="").llm_configured is False
    assert get_chat_model(_gemini(gemini_api_key="")) is None
    assert _gemini().llm_configured is True


def test_configured_checks_the_selected_provider_only() -> None:
    # A key for ANOTHER provider must not make Gemini look configured (the health check
    # would otherwise say "configured" while no client could be built).
    only_glm = Settings(_env_file=None, llm_provider="gemini", glm_api_key=DUMMY_KEY)
    assert only_glm.llm_configured is False
    assert get_chat_model(only_glm) is None
    gemini_key_but_glm_selected = Settings(
        _env_file=None,
        llm_provider="glm",
        gemini_api_key=DUMMY_KEY,
        gemini_model="test-model-id",
    )
    assert gemini_key_but_glm_selected.llm_configured is False
    assert get_chat_model(gemini_key_but_glm_selected) is None


def test_legacy_glm_still_resolves_and_anthropic_stays_unavailable() -> None:
    glm = Settings(_env_file=None, llm_provider="glm", glm_api_key=DUMMY_KEY)
    model = get_chat_model(glm)
    assert isinstance(model, OpenAICompatChatModel) and model.provider == "glm"
    anthropic = Settings(_env_file=None, llm_provider="anthropic", anthropic_api_key=DUMMY_KEY)
    assert anthropic.llm_configured is False
    assert get_chat_model(anthropic) is None


def test_the_key_never_appears_in_settings_text() -> None:
    settings = _gemini()
    assert DUMMY_KEY not in repr(settings)
    assert DUMMY_KEY not in str(settings.model_dump())


# --- request shape and response handling -------------------------------------------------


def test_request_shape_and_usage_parsing(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def fake_post(
        url: str, *, headers: dict[str, str], json: dict[str, Any], timeout: float
    ) -> Any:
        seen.update(url=url, headers=headers, json=json, timeout=timeout)
        return _Response(
            200,
            {
                "choices": [{"message": {"content": '{"ok": true}'}}],
                "usage": {"prompt_tokens": 11, "completion_tokens": 7},
            },
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    model = get_chat_model(_gemini())
    assert model is not None
    result = model.complete_with_usage(system="S", user="U")  # type: ignore[attr-defined]
    assert result == ChatCompletion('{"ok": true}', 11, 7)
    assert seen["url"] == GEMINI_URL
    assert seen["headers"] == {"Authorization": f"Bearer {DUMMY_KEY}"}
    assert seen["json"]["model"] == "test-model-id"
    assert seen["json"]["temperature"] == 0
    assert seen["json"]["messages"] == [
        {"role": "system", "content": "S"},
        {"role": "user", "content": "U"},
    ]
    assert seen["timeout"] == 30.0  # the existing per-request timeout is unchanged


def test_missing_usage_is_none_never_estimated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        httpx,
        "post",
        lambda *a, **k: _Response(200, {"choices": [{"message": {"content": "hi"}}]}),
    )
    model = get_chat_model(_gemini())
    assert model is not None
    assert model.complete_with_usage(system="S", user="U") == ChatCompletion("hi", None, None)  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    "response",
    [
        _Response(429, {"error": {"message": f"quota {DUMMY_KEY}"}}),
        _Response(500, None),
        _Response(200, ValueError("not json")),
        _Response(200, {"choices": []}),
    ],
)
def test_provider_failures_become_provider_unavailable_without_leaking(
    monkeypatch: pytest.MonkeyPatch, response: _Response
) -> None:
    monkeypatch.setattr(httpx, "post", lambda *a, **k: response)
    model = get_chat_model(_gemini())
    assert model is not None
    with pytest.raises(ProviderUnavailable) as caught:
        model.complete(system="S", user="U")
    assert DUMMY_KEY not in str(caught.value)  # the response body is never copied into the error


def test_timeout_and_network_errors_become_provider_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def boom(*a: Any, **k: Any) -> Any:
        raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr(httpx, "post", boom)
    model = get_chat_model(_gemini())
    assert model is not None
    with pytest.raises(ProviderUnavailable):
        model.complete(system="S", user="U")


# --- deterministic fallback through the real orchestration helpers -----------------------


class _Unavailable:
    """A chat model whose provider is down: every call raises ProviderUnavailable."""

    def complete(self, *, system: str, user: str) -> str:
        raise ProviderUnavailable("provider returned HTTP 503")


def test_supervisor_falls_back_to_the_default_plan_when_the_provider_is_down() -> None:
    plan = _plan_from_model(_Unavailable(), {})
    assert [item.agent for item in plan.items] == ["financial", "market", "operational", "macro"]


def test_specialist_is_marked_degraded_when_the_provider_is_down() -> None:
    finding = _run_specialist("financial", _Unavailable(), "ask")
    assert finding.status == "degraded"
    assert "provider unavailable" in finding.narrative
    assert finding.drivers == []  # the LLM never supplies scored values


# --- bounded retries, backoff and timeout ------------------------------------------------

OK_BODY = {"choices": [{"message": {"content": "hi"}}]}


def _script(monkeypatch: pytest.MonkeyPatch, *outcomes: Any) -> list[float]:
    """``httpx.post`` returns (or raises) each outcome in turn, repeating the last one.

    Returns a list that receives the timeout of every call made.
    """
    timeouts: list[float] = []

    def fake_post(*args: Any, **kwargs: Any) -> Any:
        outcome = outcomes[min(len(timeouts), len(outcomes) - 1)]
        timeouts.append(kwargs["timeout"])
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(httpx, "post", fake_post)
    return timeouts


def _ask(settings: Settings | None = None) -> str:
    model = get_chat_model(settings or _gemini())
    assert model is not None
    return model.complete(system="S", user="U")


@pytest.mark.parametrize(
    "failure",
    [
        _Response(408),
        _Response(429),
        _Response(500),
        _Response(502),
        _Response(503),
        _Response(504),
        httpx.ReadTimeout("timed out"),
        httpx.ConnectTimeout("timed out"),
        httpx.ConnectError("refused"),
        httpx.RemoteProtocolError("dropped"),
    ],
)
def test_a_transient_failure_is_retried_and_can_succeed(
    monkeypatch: pytest.MonkeyPatch, sleeps: list[float], failure: Any
) -> None:
    calls = _script(monkeypatch, failure, _Response(200, OK_BODY))
    assert _ask() == "hi"
    assert len(calls) == 2 and sleeps == [2.0]


def test_a_lasting_failure_stops_after_the_retry_limit(
    monkeypatch: pytest.MonkeyPatch, sleeps: list[float]
) -> None:
    calls = _script(monkeypatch, _Response(503))
    with pytest.raises(ProviderUnavailable, match="provider returned HTTP 503"):
        _ask()
    assert len(calls) == 3 and sleeps == [2.0, 8.0]  # the frozen policy: 2 retries, 2 s then 8 s


@pytest.mark.parametrize(
    "failure",
    [
        _Response(400),
        _Response(401),
        _Response(403),
        _Response(404),
        _Response(422),
        _Response(200, {"choices": []}),
        httpx.UnsupportedProtocol("bad base url"),
    ],
)
def test_a_permanent_failure_is_not_retried(
    monkeypatch: pytest.MonkeyPatch, sleeps: list[float], failure: Any
) -> None:
    calls = _script(monkeypatch, failure)
    with pytest.raises(ProviderUnavailable):
        _ask()
    assert len(calls) == 1 and sleeps == []


@pytest.mark.parametrize(
    ("retry_after", "waited"),
    [("5", 5.0), ("600", MAX_BACKOFF_SECONDS), ("0", 2.0), ("soon", 2.0)],
)
def test_retry_after_is_honoured_up_to_the_cap(
    monkeypatch: pytest.MonkeyPatch, sleeps: list[float], retry_after: str, waited: float
) -> None:
    limited = _Response(429, headers={"Retry-After": retry_after})
    _script(monkeypatch, limited, _Response(200, OK_BODY))
    assert _ask() == "hi"
    assert sleeps == [waited]


def test_timeout_and_retry_count_come_from_configuration(
    monkeypatch: pytest.MonkeyPatch, sleeps: list[float]
) -> None:
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "7")
    monkeypatch.setenv("LLM_MAX_RETRIES", "4")
    monkeypatch.setenv("LLM_RETRY_BACKOFF_SECONDS", "3")
    calls = _script(monkeypatch, httpx.ReadTimeout("timed out"))
    with pytest.raises(ProviderUnavailable, match="ReadTimeout"):
        _ask()
    assert calls == [7.0] * 5
    assert sleeps == [3.0, MAX_BACKOFF_SECONDS, MAX_BACKOFF_SECONDS, MAX_BACKOFF_SECONDS]


def test_retries_can_be_switched_off(
    monkeypatch: pytest.MonkeyPatch, sleeps: list[float]
) -> None:
    calls = _script(monkeypatch, _Response(503))
    with pytest.raises(ProviderUnavailable):
        _ask(_gemini(llm_max_retries=0))
    assert len(calls) == 1 and sleeps == []


@pytest.mark.parametrize(
    "override",
    [{"llm_max_retries": 6}, {"llm_max_retries": -1}, {"llm_timeout_seconds": 0},
     {"llm_retry_backoff_seconds": 9}],
)
def test_unbounded_retry_settings_are_refused(override: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        _gemini(**override)


def test_a_missing_key_sends_no_request(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _script(monkeypatch, _Response(200, OK_BODY))
    assert get_chat_model(_gemini(gemini_api_key="")) is None
    assert calls == []


def test_retry_logs_name_the_failure_and_nothing_secret(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    _script(monkeypatch, _Response(503, {"error": {"message": f"busy {DUMMY_KEY}"}}))
    with caplog.at_level(logging.WARNING, logger=llm.__name__), pytest.raises(ProviderUnavailable):
        _ask()
    messages = [record.getMessage() for record in caplog.records if record.name == llm.__name__]
    assert len(messages) == 3  # two retries, then giving up
    text = " ".join(messages)
    assert "HTTP 503" in text and "gemini" in text
    assert DUMMY_KEY not in text and "https://" not in text and "busy" not in text


# --- scenario translation through the real client ----------------------------------------


def test_translation_survives_a_transient_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    candidate = {"candidate": {"name": "Sales fall", "revenue_change_pct": -10.0},
                 "mapping_notes": []}
    reply = {"choices": [{"message": {"content": json.dumps(candidate)}}]}
    calls = _script(monkeypatch, _Response(503), _Response(200, reply))
    model = get_chat_model(_gemini())
    assert model is not None
    outcome = translate_text("sales fall ten percent", model)
    assert outcome.failure is None and outcome.validated is not None
    assert outcome.validated.params.revenue_change_pct == -10.0
    assert outcome.validated.confirmation_status.value == "awaiting_confirmation"
    assert len(calls) == 2


@pytest.mark.parametrize("failure", [_Response(503), _Response(401), httpx.ReadTimeout("x")])
def test_translation_produces_no_parameters_when_the_provider_fails(
    monkeypatch: pytest.MonkeyPatch, failure: Any
) -> None:
    _script(monkeypatch, failure)
    model = get_chat_model(_gemini())
    assert model is not None
    outcome = translate_text("sales fall ten percent", model)
    assert outcome.validated is None and outcome.failure == "unavailable"
