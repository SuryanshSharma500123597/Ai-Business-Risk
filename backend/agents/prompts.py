"""Versioned LLM prompts for the Phase 9 M2 orchestration nodes (M2).

Each prompt carries an explicit version and a stable content hash. The
supervisor prompt asks the model for a JSON ``SupervisorPlan``; each specialist
prompt asks for a JSON ``AgentFinding`` body. Prompts never instruct the model
to invent financial values: specialist narratives must be grounded in evidence
already present in the run state, and drivers are emitted only when a tool
(M3+) supplies a verified value — in M2 specialists produce narrative findings
with empty drivers, which is honest (no tools, no prior computation).

Prompt identity (``PROMPT_HASHES``) is logged per call so runs are auditable
without storing prompt bodies or secrets.
"""

from __future__ import annotations

import hashlib

PROMPT_VERSION = "1.0.0"

_SPECIALISTS: tuple[str, ...] = ("financial", "market", "operational", "macro")

#: Deterministic default plan used when the supervisor LLM is unavailable: all
#: four specialists, in the frozen topology order.
DEFAULT_PLAN_AGENTS: tuple[str, ...] = _SPECIALISTS

_DEFAULT_ASKS: dict[str, str] = {
    "financial": "Assess liquidity, leverage, and profitability risk.",
    "market": "Assess market and price risk from available series.",
    "operational": "Assess operational efficiency and working-capital risk.",
    "macro": "Assess macroeconomic exposure from cached macro series.",
}

_SUPERVISOR_SYSTEM = (
    "You are the supervisor of a business-risk analysis graph. Produce ONLY a "
    "JSON object of the shape {\"items\": [{\"agent\": <name>, \"ask\": <string>}]} "
    "listing the specialist agents to run, in order. Valid agent names: "
    "financial, market, operational, macro. Do not invent data or numbers."
)

_SPECIALIST_SYSTEM = (
    "You are the {agent} specialist in a business-risk analysis graph. Produce "
    "ONLY a JSON object of the shape {{\"dimensions\": [<string>], \"severity\": "
    "<string>, \"narrative\": <string>, \"confidence\": <0..1>, \"status\": "
    "\"ok\"}}. Ground the narrative strictly in evidence already present in the "
    "run; never invent financial values, ratios, or causes. If evidence is "
    "missing, set status to \"degraded\" and say so in the narrative."
)

_SCENARIO_TRANSLATOR_SYSTEM = (
    "You are the scenario translator in a business-risk analysis graph. Produce "
    "ONLY a JSON object of the shape {\"candidate\": {...}, \"mapping_notes\": "
    "[<string>]} — no prose, no Markdown fences, no other keys. The "
    "\"candidate\" object accepts ONLY these frozen scenario schema fields: "
    "name (1-80 characters), horizon_months (integer 1-36, default 24), "
    "ramp_months (integer 0-12, must not exceed horizon_months), and these "
    "optional finite-number shock fields in raw units (absent means 0): "
    "revenue_change_pct in [-50.0, 50.0], cogs_change_pct in [-50.0, 50.0], "
    "opex_change_pct in [-50.0, 50.0], interest_rate_change_pp in [-5.0, 5.0], "
    "fx_change_pct in [-50.0, 50.0], commodity_price_change_pct in [-50.0, "
    "100.0], supplier_disruption_pct in [0.0, 100.0], capex_change_pct in "
    "[-100.0, 100.0], ar_days_change in [-30.0, 60.0], one_off_cost >= 0.0. "
    "Unknown fields are rejected. Translate only what the request states — "
    "never invent data — and record each mapping decision in \"mapping_notes\"."
)


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def supervisor_system() -> str:
    """Supervisor system prompt (asks for a JSON SupervisorPlan)."""
    return _SUPERVISOR_SYSTEM


def supervisor_user(*, include_ml: bool, has_market: bool, has_macro: bool) -> str:
    """Supervisor user turn: availability context for plan construction."""
    parts = [
        "Build a plan for the available specialists.",
        f"ML anomaly detection requested: {str(include_ml).lower()}.",
        f"Market data available: {str(has_market).lower()}.",
        f"Macro data available: {str(has_macro).lower()}.",
    ]
    return " ".join(parts)


def specialist_system(agent: str) -> str:
    """Specialist system prompt for ``agent`` (asks for a JSON AgentFinding)."""
    return _SPECIALIST_SYSTEM.format(agent=agent)


def specialist_user(agent: str, ask: str, evidence: str = "") -> str:
    """Specialist user turn: the supervisor's ask, then the verified evidence block."""
    default = _DEFAULT_ASKS.get(agent, "Assess the assigned risk dimension.")
    turn = f"Ask: {ask or default}"
    return f"{turn}\n{evidence}" if evidence else turn


def default_ask(agent: str) -> str:
    """Deterministic fallback ask for ``agent``."""
    return _DEFAULT_ASKS.get(agent, "Assess the assigned risk dimension.")


def scenario_translator_system() -> str:
    """Scenario translator system prompt (asks for a JSON TranslationCandidate)."""
    return _SCENARIO_TRANSLATOR_SYSTEM


def scenario_translator_user(*, text: str) -> str:
    """Scenario translator user turn: the request text, passed as data only.

    The system prompt stays fixed (agents.md §5 injection defense); the
    external request string never becomes an instruction.
    """
    return f"Scenario request: {text}"


#: Stable content hashes for the fixed system prompts (audit/logging only).
PROMPT_HASHES: dict[str, str] = {
    "version": PROMPT_VERSION,
    "supervisor": _hash(_SUPERVISOR_SYSTEM),
    **{f"specialist:{name}": _hash(_SPECIALIST_SYSTEM.format(agent=name)) for name in _SPECIALISTS},
    "scenario_translator": _hash(_SCENARIO_TRANSLATOR_SYSTEM),
}
