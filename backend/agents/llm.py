"""Provider-agnostic chat-model adapter for the Phase 9 M2 orchestration nodes.

Design (approved plan):

- A single internal ``ChatModel`` protocol with one method, ``complete``. Both
  the real OpenAI-compatible client and the test ``FakeChatModel`` implement it,
  so no provider SDK is required and unit tests never make network calls.
- The real client speaks the OpenAI ``/chat/completions`` schema over ``httpx``
  and is parameterised by base URL + key, so Gemini (Google's OpenAI-compatible endpoint),
  GLM, OpenAI and Ollama (and any OpenAI-compatible endpoint) are supported behind one
  class. No provider package (openai/anthropic/google) is imported.
- Credentials come only from ``backend.core.config.Settings`` (environment); no
  key is hard-coded, logged, or stored.

``get_chat_model`` returns ``None`` when the configured provider lacks
credentials, so callers degrade to a deterministic path instead of failing.
"""

from __future__ import annotations

from typing import Any, NamedTuple, Protocol

import httpx

from backend.core.config import Settings, get_settings


class ProviderUnavailable(RuntimeError):
    """The configured LLM provider could not serve a request.

    Distinct from a malformed response: an unavailable provider is a hard,
    non-retryable failure for this call; a malformed response is retried by the
    caller up to its bounded budget.
    """


class ChatModel(Protocol):
    """Minimal provider-agnostic completion interface (M2)."""

    def complete(self, *, system: str, user: str) -> str: ...


class ChatCompletion(NamedTuple):
    """A completion plus the token usage the provider reported (M8 P1 step 6).

    ``tokens_in``/``tokens_out`` are ``None`` when the provider reported no usable
    count; they are never estimated.
    """

    text: str
    tokens_in: int | None
    tokens_out: int | None


#: Largest value of a PostgreSQL ``INTEGER`` (``llm_calls.tokens_in``/``tokens_out``).
MAX_TOKEN_COUNT = 2_147_483_647


def usage_count(value: Any) -> int | None:
    """A reported token count, or ``None`` unless it is an integer in ``[0, MAX_TOKEN_COUNT]``.

    Out-of-range values are rejected, never clamped: a count the column cannot hold
    would otherwise fail the run's save.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    if value < 0 or value > MAX_TOKEN_COUNT:
        return None
    return value


def model_label(model: Any) -> str:
    """The class name of the underlying chat model (instrumentation wrappers unwrapped)."""
    return type(getattr(model, "wrapped_model", model)).__name__


class OpenAICompatChatModel:
    """OpenAI-compatible chat client over ``httpx`` (no provider SDK)."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float = 30.0,
        provider: str | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._timeout = timeout
        #: Recorded with each LLM call (never the key or the endpoint).
        self.provider = provider
        self.model_name = model

    def _endpoint(self) -> str:
        return f"{self._base_url}/chat/completions"

    def complete(self, *, system: str, user: str) -> str:
        return self.complete_with_usage(system=system, user=user).text

    def complete_with_usage(self, *, system: str, user: str) -> ChatCompletion:
        """Complete and return the provider's ``usage`` token counts when present."""
        headers = {"Authorization": f"Bearer {self._api_key}"}
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0,
        }
        try:
            response = httpx.post(
                self._endpoint(), headers=headers, json=payload, timeout=self._timeout
            )
        except httpx.HTTPError as exc:  # network/timeout/connection errors
            raise ProviderUnavailable(f"provider request failed: {exc}") from exc
        if response.status_code >= 400:
            raise ProviderUnavailable(
                f"provider returned HTTP {response.status_code}"
            )
        try:
            body = response.json()
            text = str(body["choices"][0]["message"]["content"])
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderUnavailable(f"malformed provider response: {exc}") from exc
        usage = body.get("usage") if isinstance(body, dict) else None
        if not isinstance(usage, dict):
            return ChatCompletion(text, None, None)
        return ChatCompletion(
            text,
            usage_count(usage.get("prompt_tokens")),
            usage_count(usage.get("completion_tokens")),
        )


def get_chat_model(settings: Settings | None = None) -> ChatModel | None:
    """Resolve the configured provider's chat model, or ``None`` if unconfigured.

    Returns ``None`` (never raises) when the selected provider has no
    credentials, so the graph degrades to its deterministic path.
    """
    resolved = settings or get_settings()
    if not resolved.llm_configured:
        return None
    provider = resolved.llm_provider
    if provider == "gemini":
        # The model id comes only from GEMINI_MODEL (never assumed); ``llm_configured`` already
        # guarantees it, the key and the base URL are non-empty.
        return OpenAICompatChatModel(
            base_url=resolved.gemini_base_url,
            api_key=resolved.gemini_api_key.get_secret_value(),
            model=resolved.gemini_model,
            provider="gemini",
        )
    if provider == "glm":
        return OpenAICompatChatModel(
            base_url=resolved.glm_base_url,
            api_key=resolved.glm_api_key,
            model=resolved.glm_model,
            provider="glm",
        )
    if provider == "openai":
        return OpenAICompatChatModel(
            base_url="https://api.openai.com/v1",
            api_key=resolved.openai_api_key,
            model="gpt-4o-mini",
            provider="openai",
        )
    if provider == "ollama":
        return OpenAICompatChatModel(
            base_url=resolved.ollama_base_url,
            api_key="ollama",
            model="llama3.1",
            provider="ollama",
        )
    # anthropic has no OpenAI-compatible endpoint wired here; treat as unavailable
    # rather than importing a provider SDK (out of M2 scope).
    return None
