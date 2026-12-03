"""Provider resolution, request shape and failure handling for the Gemini integration.

No test makes a network call: ``httpx.post`` is replaced, and the key used here is a dummy string.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from backend.agents.llm import (
    ChatCompletion,
    OpenAICompatChatModel,
    ProviderUnavailable,
    get_chat_model,
)
from backend.agents.nodes.orchestration import _plan_from_model, _run_specialist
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
)


@pytest.fixture(autouse=True)
def _clean_provider_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _PROVIDER_ENV:
        monkeypatch.delenv(name, raising=False)


def _gemini(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "llm_provider": "gemini",
        "gemini_api_key": DUMMY_KEY,
        "gemini_model": "test-model-id",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


class _Response:
    def __init__(self, status_code: int = 200, body: Any = None) -> None:
        self.status_code = status_code
        self._body = body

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
