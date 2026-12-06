"""Provider-agnostic chat-model adapter for the Phase 9 M2 orchestration nodes.

Design (approved plan):

- A single internal ``ChatModel`` protocol with one method, ``complete``. Both
  the real OpenAI-compatible client and the test ``FakeChatModel`` implement it,
  so no provider SDK is required and unit tests never make network calls.
- The real client speaks the OpenAI ``/chat/completions`` schema over ``httpx``
  and is parameterised by base URL + key, so Gemini (Google's OpenAI-compatible endpoint),
  OpenRouter, GLM, OpenAI and Ollama (and any OpenAI-compatible endpoint) are supported behind one
  class. No provider package (openai/anthropic/google) is imported.
- Credentials come only from ``backend.core.config.Settings`` (environment); no
  key is hard-coded, logged, or stored.

``get_chat_model`` returns ``None`` when the configured provider lacks
credentials, so callers degrade to a deterministic path instead of failing.

Transient failures (timeouts, dropped connections, HTTP 408/429/500/502/503/504) are
retried a bounded number of times with exponential backoff. Other failures (bad request,
bad key, unknown model, unreadable response) are raised at once. Only the status code or
exception class is logged: never the key, the endpoint, the prompt or the response.
"""

from __future__ import annotations

import logging
import time
from typing import Any, NamedTuple, Protocol

import httpx

from backend.core.config import Settings, get_settings

_log = logging.getLogger(__name__)

#: HTTP statuses that can succeed on a later attempt.
RETRYABLE_STATUS = frozenset({408, 429, 500, 502, 503, 504})

#: Network failures that can succeed on a later attempt.
RETRYABLE_ERRORS = (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError)

#: Longest single wait between attempts, including a server's ``Retry-After``.
MAX_BACKOFF_SECONDS = 8.0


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
        max_retries: int = 0,
        backoff_seconds: float = 2.0,
        provider: str | None = None,
        extra_body: dict[str, Any] | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._timeout = timeout
        self._max_retries = max_retries
        self._backoff_seconds = backoff_seconds
        #: Provider-specific request fields (OpenRouter's ``reasoning``).
        self._extra_body = dict(extra_body or {})
        #: Recorded with each LLM call (never the key or the endpoint).
        self.provider = provider
        self.model_name = model

    def _endpoint(self) -> str:
        return f"{self._base_url}/chat/completions"

    def complete(self, *, system: str, user: str) -> str:
        return self.complete_with_usage(system=system, user=user).text

    def _delay(self, attempt: int, retry_after: str | None) -> float:
        """Seconds to wait after failed attempt ``attempt`` (0 is the first)."""
        delay = self._backoff_seconds * 4.0**attempt
        if retry_after is not None and retry_after.strip().isdigit():
            delay = max(delay, float(retry_after))
        return min(delay, MAX_BACKOFF_SECONDS)

    def _post(self, headers: dict[str, str], payload: dict[str, Any]) -> httpx.Response:
        """One successful response, or ``ProviderUnavailable`` after bounded retries."""
        attempts = self._max_retries + 1
        for attempt in range(attempts):
            cause: Exception | None = None
            retry_after: str | None = None
            try:
                response = httpx.post(
                    self._endpoint(), headers=headers, json=payload, timeout=self._timeout
                )
            except httpx.HTTPError as exc:  # network/timeout/connection errors
                cause = exc
                reason = type(exc).__name__
                message = f"provider request failed: {reason}"
                retryable = isinstance(exc, RETRYABLE_ERRORS)
            else:
                if response.status_code < 400:
                    return response
                reason = f"HTTP {response.status_code}"
                message = f"provider returned {reason}"
                retryable = response.status_code in RETRYABLE_STATUS
                retry_after = getattr(response, "headers", {}).get("Retry-After")
            if not retryable or attempt == attempts - 1:
                break
            delay = self._delay(attempt, retry_after)
            _log.warning(
                "LLM request failed (provider=%s, attempt %d of %d, %s); retrying in %.1fs",
                self.provider, attempt + 1, attempts, reason, delay,
            )
            time.sleep(delay)
        _log.warning(
            "LLM request gave up (provider=%s, attempts=%d, %s)",
            self.provider, attempt + 1, reason,
        )
        raise ProviderUnavailable(message) from cause

    def complete_with_usage(self, *, system: str, user: str) -> ChatCompletion:
        """Complete and return the provider's ``usage`` token counts when present."""
        headers = {"Authorization": f"Bearer {self._api_key}"}
        payload: dict[str, Any] = {
            **self._extra_body,
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0,
        }
        response = self._post(headers, payload)
        # Only ``content`` is read: reasoning fields are dropped here and never leave this method.
        try:
            body = response.json()
            content = body["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderUnavailable(f"malformed provider response: {exc}") from exc
        if content is None:  # e.g. a reasoning model that stopped before answering
            raise ProviderUnavailable("malformed provider response: no content")
        text = str(content)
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
    limits: dict[str, Any] = {
        "timeout": resolved.llm_timeout_seconds,
        "max_retries": resolved.llm_max_retries,
        "backoff_seconds": resolved.llm_retry_backoff_seconds,
    }
    if provider == "gemini":
        # The model id comes only from GEMINI_MODEL (never assumed); ``llm_configured`` already
        # guarantees it, the key and the base URL are non-empty.
        return OpenAICompatChatModel(
            base_url=resolved.gemini_base_url,
            api_key=resolved.gemini_api_key.get_secret_value(),
            model=resolved.gemini_model,
            provider="gemini",
            **limits,
        )
    if provider == "openrouter":
        return OpenAICompatChatModel(
            base_url=resolved.openrouter_base_url,
            api_key=resolved.openrouter_api_key.get_secret_value(),
            model=resolved.openrouter_model,
            provider="openrouter",
            extra_body={"reasoning": {"enabled": True}},
            **limits,
        )
    if provider == "glm":
        return OpenAICompatChatModel(
            base_url=resolved.glm_base_url,
            api_key=resolved.glm_api_key,
            model=resolved.glm_model,
            provider="glm",
            **limits,
        )
    if provider == "openai":
        return OpenAICompatChatModel(
            base_url="https://api.openai.com/v1",
            api_key=resolved.openai_api_key,
            model="gpt-4o-mini",
            provider="openai",
            **limits,
        )
    if provider == "ollama":
        return OpenAICompatChatModel(
            base_url=resolved.ollama_base_url,
            api_key="ollama",
            model="llama3.1",
            provider="ollama",
            **limits,
        )
    # anthropic has no OpenAI-compatible endpoint wired here; treat as unavailable
    # rather than importing a provider SDK (out of M2 scope).
    return None
