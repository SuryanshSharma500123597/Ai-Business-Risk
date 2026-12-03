"""Check the Gemini configuration against the real API, without ever printing the key.

Run from the project root, after putting GEMINI_API_KEY and GEMINI_MODEL in ``.env`` (or the shell):

    python -m scripts.check_gemini

1. reads the settings the application uses;
2. asks Google's OpenAI-compatible endpoint which models this key can use, and requires
   ``GEMINI_MODEL`` to be one of them (a model id is never guessed or substituted);
3. sends one small chat request through the application's own client;
4. translates one plain-English scenario with the application's translator (nothing is stored).

Exit code 0 means all four steps worked. It makes at most a few billable requests.
"""

from __future__ import annotations

import sys

import httpx

from backend.agents.llm import ProviderUnavailable, get_chat_model
from backend.agents.nodes.scenario import translate_text
from backend.core.config import get_settings

SCENARIO_TEXT = "Revenue falls 10 percent and interest rates rise by 2 percentage points."


def fail(message: str) -> int:
    print(f"FAILED: {message}")
    return 1


def main() -> int:
    settings = get_settings()
    key = settings.gemini_api_key.get_secret_value()
    print(f"provider       : {settings.llm_provider}")
    print(f"model id       : {settings.gemini_model or '(not set)'}")
    print(f"API key set    : {'yes' if key else 'no'}")
    if settings.llm_provider != "gemini":
        return fail("set LLM_PROVIDER=gemini")
    if not key:
        return fail("set GEMINI_API_KEY (in .env or the shell)")
    if not settings.gemini_model:
        return fail("set GEMINI_MODEL")

    # 2. which models can this key use?
    url = f"{settings.gemini_base_url.rstrip('/')}/models"
    try:
        response = httpx.get(url, headers={"Authorization": f"Bearer {key}"}, timeout=30.0)
    except httpx.HTTPError as exc:
        return fail(f"could not reach the model list ({type(exc).__name__})")
    if response.status_code != 200:
        return fail(f"model list returned HTTP {response.status_code} (check the key)")
    ids = [str(item.get("id", "")).removeprefix("models/") for item in response.json()["data"]]
    if settings.gemini_model not in ids:
        gemini_ids = sorted(i for i in ids if i.startswith("gemini"))
        print("models this key can use:", ", ".join(gemini_ids) or "(none listed)")
        return fail(
            f"'{settings.gemini_model}' is not in that list; set GEMINI_MODEL to one of them"
        )
    print(f"model list     : '{settings.gemini_model}' is available ({len(ids)} models listed)")

    # 3. one real request through the application's own client
    model = get_chat_model(settings)
    if model is None:
        return fail("the application did not build a client from these settings")
    try:
        completion = model.complete_with_usage(  # type: ignore[attr-defined]
            system="Reply with the single word OK.", user="Say OK."
        )
    except ProviderUnavailable as exc:
        return fail(f"chat request failed: {exc}")
    print(
        f"chat request   : reply={completion.text.strip()[:40]!r} "
        f"tokens_in={completion.tokens_in} tokens_out={completion.tokens_out}"
    )

    # 4. the one LLM feature the application uses: scenario translation
    outcome = translate_text(SCENARIO_TEXT, model)
    if outcome.validated is None:
        return fail(f"scenario translation {outcome.failure}: {outcome.detail}")
    params = outcome.validated.params.model_dump(mode="json")
    changed = {k: v for k, v in params.items() if v not in (0, 0.0, None)}
    print(f"translation    : {changed}")
    print("OK: Gemini is configured and working.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
