"""OpenRouter provider: resolution, request shape, failures and the deterministic fallback.

All mocked: ``httpx.post`` is replaced and the key is a dummy string. No network call is made.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from backend.agents import llm
from backend.agents.llm import OpenAICompatChatModel, ProviderUnavailable, get_chat_model
from backend.app.services.intelligence import EvidenceItem, ExplanationFacts, explain
from backend.core.config import Settings

DUMMY_KEY = "dummy-key-not-a-real-credential"
URL = "https://openrouter.ai/api/v1/chat/completions"
MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"
SECRET_REASONING = "PRIVATE-CHAIN-OF-THOUGHT"

FACTS = ExplanationFacts(
    composite=47.1,
    severity="Moderate",
    dimensions=[("liquidity", 48.4, "Moderate")],
    weak=[("liquidity", "Current ratio 0.9 (risk score 60.0, High)")],
    anomalies=None,
    breaches=[],
    unavailable=[],
    warnings=[],
    items=[
        EvidenceItem(
            "I1",
            "current_ratio",
            "liquidity",
            "Current ratio 0.9 (risk score 60.0, High)",
            "observed",
        )
    ],
)
ITEMS = {
    "items": [
        {
            "id": "I1",
            "implication": "Short-term bills may be harder to pay.",
            "investigate": "Review the cash forecast.",
        }
    ]
}


@pytest.fixture(autouse=True)
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    for name in ("OPENROUTER_MODEL", "OPENROUTER_BASE_URL", "LLM_TIMEOUT_SECONDS",
                 "LLM_MAX_RETRIES", "LLM_RETRY_BACKOFF_SECONDS"):
        monkeypatch.delenv(name, raising=False)
    waited: list[float] = []
    monkeypatch.setattr(llm.time, "sleep", waited.append)
    return waited


class _Response:
    def __init__(self, status_code: int = 200, body: Any = None) -> None:
        self.status_code = status_code
        self._body = body
        self.headers: dict[str, str] = {}

    def json(self) -> Any:
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


def _reply(content: Any, **message: Any) -> _Response:
    return _Response(200, {"choices": [{"message": {"content": content, **message}}]})


def _settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {"llm_provider": "openrouter", "openrouter_api_key": DUMMY_KEY}
    values.update(overrides)
    return Settings(_env_file=None, **values)


def _model() -> OpenAICompatChatModel:
    model = get_chat_model(_settings())
    assert isinstance(model, OpenAICompatChatModel)
    return model


def _post(monkeypatch: pytest.MonkeyPatch, outcome: Any) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    def fake_post(url: str, **kwargs: Any) -> Any:
        calls.append({"url": url, **kwargs})
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(httpx, "post", fake_post)
    return calls


def test_openrouter_resolves_with_the_exact_model_and_needs_a_key() -> None:
    model = _model()
    assert (model.provider, model.model_name) == ("openrouter", MODEL)
    assert model._endpoint() == URL
    assert get_chat_model(_settings(openrouter_api_key="")) is None
    assert DUMMY_KEY not in repr(_settings())


def test_another_providers_key_does_not_configure_openrouter() -> None:
    only_gemini = _settings(openrouter_api_key="", gemini_api_key=DUMMY_KEY, gemini_model="m")
    assert only_gemini.llm_configured is False
    gemini = get_chat_model(_settings(llm_provider="gemini", gemini_api_key=DUMMY_KEY,
                                      gemini_model="m"))
    assert isinstance(gemini, OpenAICompatChatModel) and gemini.provider == "gemini"


def test_success_sends_reasoning_and_returns_only_the_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    details = [{"type": "reasoning.text", "text": SECRET_REASONING}]
    calls = _post(monkeypatch, _reply("hi", reasoning=SECRET_REASONING, reasoning_details=details))
    assert _model().complete(system="S", user="U") == "hi"
    sent = calls[0]
    assert sent["url"] == URL
    assert sent["headers"] == {"Authorization": f"Bearer {DUMMY_KEY}"}
    assert sent["json"]["model"] == MODEL
    assert sent["json"]["reasoning"] == {"enabled": True}
    assert sent["timeout"] == 30.0


def test_gemini_requests_carry_no_reasoning_field(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _post(monkeypatch, _reply("hi"))
    model = get_chat_model(_settings(llm_provider="gemini", gemini_api_key=DUMMY_KEY,
                                     gemini_model="m"))
    assert model is not None
    model.complete(system="S", user="U")
    assert "reasoning" not in calls[0]["json"]


def test_missing_reasoning_details_is_not_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    _post(monkeypatch, _reply("hi"))
    assert _model().complete(system="S", user="U") == "hi"


def test_a_verified_reply_is_used_and_reasoning_never_reaches_the_user(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _post(monkeypatch, _reply(json.dumps(ITEMS), reasoning=SECRET_REASONING,
                              reasoning_details=[{"text": SECRET_REASONING}]))
    out = explain(_model(), FACTS)
    assert out.source == "ai" and out.fallback_reason is None
    assert SECRET_REASONING not in out.model_dump_json()
    assert out.facts == FACTS.lines()  # the engine's figures are not taken from the reply


def test_an_unsupported_figure_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    bad = json.dumps({"items": [{**ITEMS["items"][0], "implication": "The score is 73.4."}]})
    _post(monkeypatch, _reply(bad, reasoning=SECRET_REASONING,
                              reasoning_details=[{"text": SECRET_REASONING}]))
    out = explain(_model(), FACTS)
    assert out.source == "deterministic"
    assert "passed the checks" in str(out.fallback_reason)
    assert SECRET_REASONING not in out.model_dump_json() and "73.4" not in out.model_dump_json()
    # nothing from the model survives a rejection: the same text as with no provider at all
    assert out.sections == explain(None, FACTS).sections


@pytest.mark.parametrize(
    ("outcome", "attempts"),
    [
        (_Response(401, {"error": {"message": f"bad key {DUMMY_KEY}"}}), 1),
        (_Response(429), 3),
        (_Response(500), 3),
        (_Response(502), 3),
        (_Response(503), 3),
        (httpx.ReadTimeout("timed out"), 3),
        (_Response(200, ValueError("not json")), 1),
        (_Response(200, {"choices": []}), 1),
        (_Response(200, {"error": {"code": 502, "message": "upstream"}}), 1),
        (_reply(None, reasoning=SECRET_REASONING), 1),
    ],
    ids=["401", "429", "500", "502", "503", "timeout", "not-json", "no-choices",
         "error-in-200", "null-content"],
)
def test_failures_retry_as_before_then_fall_back(
    monkeypatch: pytest.MonkeyPatch, outcome: Any, attempts: int
) -> None:
    calls = _post(monkeypatch, outcome)
    with pytest.raises(ProviderUnavailable) as caught:
        _model().complete(system="S", user="U")
    assert len(calls) == attempts
    assert DUMMY_KEY not in str(caught.value) and SECRET_REASONING not in str(caught.value)

    out = explain(_model(), FACTS)
    assert out.source == "deterministic"
    assert out.fallback_reason == "the AI service did not respond"
    assert out.facts == FACTS.lines()


def test_no_key_gives_the_deterministic_explanation_without_a_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _post(monkeypatch, _reply("hi"))
    out = explain(get_chat_model(_settings(openrouter_api_key="")), FACTS)
    assert out.source == "deterministic" and out.fallback_reason == "no AI provider is configured"
    assert calls == []
