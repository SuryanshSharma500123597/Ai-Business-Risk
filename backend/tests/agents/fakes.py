"""Deterministic ``FakeChatModel`` for Phase 9 M2 tests — no network, no SDK.

Dispatches on a tag embedded in each node's system prompt (see
``backend.agents.orchestration._TAGS``): the supervisor tag is ``supervisor``
and each specialist tag is its agent name. Responses are scripted per tag:

- ``responses[tag]`` may be a single string (returned every call) or a list of
  strings (popped in call order, last value repeats) — the latter supports the
  bounded-replan test, where the supervisor returns a reduced plan first and a
  full plan second.
- ``fail_for`` tags raise ``ProviderUnavailable`` (simulating an unavailable
  provider).
- Any tag not scripted returns a valid default (an ``ok`` finding / full plan),
  so a test only scripts the behaviour it cares about.
"""

from __future__ import annotations

from backend.agents.llm import ChatCompletion, ChatModel, ProviderUnavailable

_TAG_PREFIX = "you are the "


def tag_from_system(system: str) -> str:
    """Extract the dispatch tag from a system prompt.

    Specialist prompts start ``"You are the <agent> specialist..."`` and the
    supervisor prompt starts ``"You are the supervisor..."``.
    """
    lowered = system.strip().lower()
    if lowered.startswith(_TAG_PREFIX):
        rest = lowered[len(_TAG_PREFIX) :]
        head = rest.split()[0] if rest.split() else ""
        return head.rstrip(",.")
    return ""


class FakeChatModel:
    """Scripted, deterministic chat model implementing ``ChatModel``."""

    def __init__(
        self,
        responses: dict[str, object] | None = None,
        *,
        fail_for: set[str] | None = None,
    ) -> None:
        self._responses = responses or {}
        self._fail_for = fail_for or set()
        self._queues: dict[str, list[str]] = {
            tag: list(value) if isinstance(value, list) else []
            for tag, value in self._responses.items()
            if isinstance(value, list)
        }
        self._singles: dict[str, str] = {
            tag: value
            for tag, value in self._responses.items()
            if isinstance(value, str)
        }
        self.calls: dict[str, int] = {}

    def complete(self, *, system: str, user: str) -> str:
        del user  # dispatch is by system tag only
        tag = tag_from_system(system)
        self.calls[tag] = self.calls.get(tag, 0) + 1
        if tag in self._fail_for:
            raise ProviderUnavailable(f"provider unavailable for '{tag}'")
        queue = self._queues.get(tag)
        if queue:
            if len(queue) > 1:
                return queue.pop(0)
            return queue[0]
        if tag in self._singles:
            return self._singles[tag]
        return _default_response(tag)


def _default_response(tag: str) -> str:
    """A valid default response for an unscripted tag."""
    if tag == "supervisor":
        agents = ["financial", "market", "operational", "macro"]
        items = ", ".join(f'{{"agent": "{a}", "ask": "Assess {a} risk."}}' for a in agents)
        return f'{{"items": [{items}]}}'
    # A specialist default: an ok finding with empty drivers (no tools in M2).
    return (
        '{"dimensions": [], "severity": "info", "narrative": '
        f'"Narrative from the {tag} specialist (default).", '
        '"confidence": 0.5, "status": "ok"}'
    )


class UsageFakeChatModel(FakeChatModel):
    """``FakeChatModel`` that also reports token usage (M8 P1 step 6).

    ``usage`` is ``(tokens_in, tokens_out)`` returned for every call; any value is
    passed through unchanged, so tests can feed invalid counts to the adapter.
    """

    def __init__(
        self,
        responses: dict[str, object] | None = None,
        *,
        fail_for: set[str] | None = None,
        usage: tuple[object, object] = (11, 7),
        provider: str = "fake-provider",
        model_name: str = "fake-model-1",
    ) -> None:
        super().__init__(responses, fail_for=fail_for)
        self.usage = usage
        self.provider = provider
        self.model_name = model_name

    def complete_with_usage(self, *, system: str, user: str) -> ChatCompletion:
        text = self.complete(system=system, user=user)
        tokens_in, tokens_out = self.usage
        return ChatCompletion(text, tokens_in, tokens_out)  # type: ignore[arg-type]


__all__ = [
    "ChatModel",
    "FakeChatModel",
    "ProviderUnavailable",
    "UsageFakeChatModel",
    "tag_from_system",
]
