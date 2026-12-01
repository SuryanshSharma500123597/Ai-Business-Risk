"""Phase 9 M3 tool registry foundation (Part 1 — registry mechanics only).

Authoritative contract: ``docs/01_architecture/agents.md`` §4 (frozen): the
15-tool table and the per-agent permission matrix — "anything not listed is
denied and logged as ``guardrail_events``". This module implements the
registry, the frozen matrix, the frozen 18-metric ``compute_ratios``
allowlist, and strict input/output validation helpers. It registers **no**
tools: the five approved M3 tools arrive in Part 2 together with their
backing callables (registering an unimplemented tool is forbidden).

Conventions carried over from the existing codebase:
- every tool input/output model must declare
  ``model_config = ConfigDict(extra="forbid")`` (the pattern used
  throughout ``backend/agents/state.py``); registration enforces it so
  unknown arguments can never slip through a tool call;
- failures use ``AppError``/``ErrorCode``: unknown tool, invalid
  registration, invalid arguments -> ``VALIDATION_ERROR``; permission denial
  -> ``FORBIDDEN``; duplicate registration and output-schema violations ->
  ``INTERNAL_ERROR``;
- validation error details carry only ``loc``/``msg``/``type`` fragments --
  raw argument values are never copied into errors or audit records.

Retry semantics (applied by the executor in M3 Part 2): a call may be
retried only when ``ToolSpec.retryable`` **and** ``ToolSpec.idempotent``
are both true -- at most two retries after the initial attempt (three
attempts total), matching the "<=2 retries" policy in agents.md §4. All five
M3 tools are read-only and declare both flags explicitly.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ValidationError

from backend.core.errors import AppError, ErrorCode

InputT = TypeVar("InputT", bound=BaseModel)
OutputT = TypeVar("OutputT", bound=BaseModel)

#: Default per-tool deadline in seconds (the 30s per-tool budget of the
#: frozen "30s/120s/run-timeout" control limits, agents.md §2). Passed
#: explicitly by every :class:`ToolSpec` -- there are no implicit timeouts.
DEFAULT_TOOL_TIMEOUT_SECONDS = 30.0

#: Frozen permission matrix -- verbatim from ``docs/01_architecture/agents.md``
#: §4 (8 agents, 15 tools). Entries mirror the documented table exactly;
#: nothing may be added, removed or moved without changing the frozen doc.
PERMISSION_MATRIX: dict[str, frozenset[str]] = {
    "supervisor": frozenset({"get_run_status"}),
    "financial": frozenset({"get_financials", "compute_ratios", "compute_altman_z"}),
    "market": frozenset(
        {"get_market_series", "compute_market_risk", "get_fx_commodity_exposure"}
    ),
    "operational": frozenset({"compute_efficiency_metrics", "get_operations_profile"}),
    "macro": frozenset({"get_macro_series"}),
    "scenario_translator": frozenset({"validate_scenario", "list_presets"}),
    "mitigation": frozenset({"get_risk_profile", "search_mitigation_library"}),
    "report": frozenset({"get_result_pack"}),
}

#: Tool -> agents reverse index derived deterministically from
#: :data:`PERMISSION_MATRIX`. Registration cross-checks every spec against it
#: so a registered spec can never silently contradict the frozen matrix.
TOOL_ALLOWED_AGENTS: dict[str, frozenset[str]] = {}
for _agent, _tools in PERMISSION_MATRIX.items():
    for _tool in _tools:
        TOOL_ALLOWED_AGENTS.setdefault(_tool, frozenset())
        TOOL_ALLOWED_AGENTS[_tool] = TOOL_ALLOWED_AGENTS[_tool] | {_agent}

#: Frozen ``compute_ratios`` allowlist (approved M3 plan): exactly these 18
#: registry metric ids may be requested -- arbitrary registry functions or
#: other calculator names are rejected at input validation. Excluded by
#: design: ``altman_z_distance`` (owned by ``compute_altman_z``),
#: ``merton_dd`` (optional listed-mode), ``supplier_concentration`` (not
#: exposed by this tool; the engine reports it), and every other registered metric outside
#: the approved M3 surface.
RATIO_METRIC_ALLOWLIST: tuple[str, ...] = (
    "dso",
    "dpo",
    "ccc",
    "receivable_trend",
    "revenue_volatility",
    "cash_runway_months",
    "hhi",
    "cr1",
    "cr3",
    "opex_rigidity",
    "equity_volatility",
    "beta",
    "var_95",
    "es_95",
    "inflation_passthrough",
    "rate_environment",
    "fx_volatility",
    "gdp_sensitivity",
)


@dataclass(frozen=True)
class ToolSpec(Generic[InputT, OutputT]):
    """One registered tool: identity, permission, schemas and runtime policy.

    All fields are explicit (no defaults) so every registration states its
    contract outright:

    - ``name``: exact tool name from agents.md §4;
    - ``allowed_agents``: non-empty ``frozenset`` of permitted agents --
      must equal the frozen matrix entry when ``name`` appears in
      :data:`PERMISSION_MATRIX` (wrap literals as ``frozenset({...})``);
    - ``input_model``/``output_model``: Pydantic models declaring
      ``extra="forbid"`` (enforced by :meth:`ToolRegistry.register`);
    - ``handler``: backing callable ``InputT -> OutputT`` -- only ever a
      real, implemented function, never a placeholder;
    - ``timeout_seconds``: per-call deadline handed to the executor;
    - ``retryable``/``idempotent``: the executor retries only when both are
      true, at most twice after the initial attempt.
    """

    name: str
    allowed_agents: frozenset[str]
    input_model: type[InputT]
    output_model: type[OutputT]
    handler: Callable[[InputT], OutputT]
    timeout_seconds: float
    retryable: bool
    idempotent: bool


class ToolRegistry:
    """Explicit registry: exact-name dict lookup, deterministic listings.

    Unknown tools are rejected with ``AppError(VALIDATION_ERROR)`` -- there
    is no fuzzy matching, no fallback and no implicit default tool.
    """

    def __init__(self) -> None:
        self._specs: dict[str, ToolSpec[Any, Any]] = {}

    def register(self, spec: ToolSpec[InputT, OutputT]) -> None:
        """Register ``spec`` after validating conventions and matrix fit.

        Raises ``AppError`` (``VALIDATION_ERROR``) for malformed specs or
        allowlists that contradict the frozen matrix, and ``INTERNAL_ERROR``
        for duplicate names.
        """
        if not isinstance(spec.name, str) or not spec.name.strip():
            raise AppError(
                ErrorCode.VALIDATION_ERROR,
                "tool name must be a non-empty string",
                {"name": repr(spec.name)},
            )
        if spec.name in self._specs:
            raise AppError(
                ErrorCode.INTERNAL_ERROR,
                f"duplicate tool registration: {spec.name!r}",
                {"tool": spec.name},
            )
        if not isinstance(spec.allowed_agents, frozenset) or not spec.allowed_agents:
            raise AppError(
                ErrorCode.VALIDATION_ERROR,
                "allowed_agents must be a non-empty frozenset",
                {"tool": spec.name},
            )
        for role, model in (("input", spec.input_model), ("output", spec.output_model)):
            if not isinstance(model, type) or not issubclass(model, BaseModel):
                raise AppError(
                    ErrorCode.VALIDATION_ERROR,
                    f"tool {role} schema must be a Pydantic BaseModel subclass",
                    {"tool": spec.name, "schema": role},
                )
            if model.model_config.get("extra") != "forbid":
                raise AppError(
                    ErrorCode.VALIDATION_ERROR,
                    f"tool {role} schema must set extra='forbid'",
                    {"tool": spec.name, "schema": role},
                )
        if not callable(spec.handler):
            raise AppError(
                ErrorCode.VALIDATION_ERROR,
                "tool handler must be callable",
                {"tool": spec.name},
            )
        if not math.isfinite(spec.timeout_seconds) or spec.timeout_seconds <= 0.0:
            raise AppError(
                ErrorCode.VALIDATION_ERROR,
                "tool timeout_seconds must be a finite positive number",
                {"tool": spec.name, "timeout_seconds": spec.timeout_seconds},
            )
        frozen = TOOL_ALLOWED_AGENTS.get(spec.name)
        if frozen is not None and spec.allowed_agents != frozen:
            raise AppError(
                ErrorCode.VALIDATION_ERROR,
                f"tool {spec.name!r} allowlist contradicts the frozen permission matrix",
                {
                    "tool": spec.name,
                    "frozen": sorted(frozen),
                    "declared": sorted(spec.allowed_agents),
                },
            )
        self._specs[spec.name] = spec

    def get(self, tool: str) -> ToolSpec[Any, Any]:
        """Return the spec for ``tool``; unknown tools are safely rejected."""
        spec = self._specs.get(tool)
        if spec is None:
            raise AppError(
                ErrorCode.VALIDATION_ERROR,
                f"unknown tool: {tool!r}",
                {"tool": tool},
            )
        return spec

    def __contains__(self, tool: object) -> bool:
        return tool in self._specs

    def registered_names(self) -> tuple[str, ...]:
        """All registered tool names, sorted (deterministic ordering)."""
        return tuple(sorted(self._specs))

    def check_permission(self, tool: str, agent: str) -> ToolSpec[Any, Any]:
        """Return the spec iff ``agent`` may call ``tool``.

        Unknown tool -> ``VALIDATION_ERROR``; disallowed agent ->
        ``FORBIDDEN`` (the executor logs these as guardrail events).
        """
        spec = self.get(tool)
        if agent not in spec.allowed_agents:
            raise AppError(
                ErrorCode.FORBIDDEN,
                f"agent {agent!r} may not call tool {tool!r}",
                {"tool": tool, "agent": agent},
            )
        return spec


def _error_fragments(exc: ValidationError) -> list[dict[str, Any]]:
    """Pydantic error fragments minus raw values (arguments never leak)."""
    fragments: list[dict[str, Any]] = []
    for error in exc.errors():
        fragments.append(
            {
                "loc": [str(part) for part in error.get("loc", ())],
                "msg": str(error.get("msg", "")),
                "type": str(error.get("type", "")),
            }
        )
    return fragments


def validate_input(
    spec: ToolSpec[InputT, OutputT], payload: Mapping[str, Any]
) -> InputT:
    """Run the Pydantic args check (agents.md §4 step 1) for ``spec``.

    ``extra="forbid"`` rejects unknown keys; any ``ValidationError`` is
    re-raised as ``AppError(VALIDATION_ERROR)`` with sanitized fragments.
    """
    try:
        return spec.input_model.model_validate(payload)
    except ValidationError as exc:
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            f"invalid arguments for tool {spec.name!r}",
            {"tool": spec.name, "errors": _error_fragments(exc)},
        ) from exc


def validate_output(spec: ToolSpec[InputT, OutputT], value: object) -> OutputT:
    """Enforce the tool's output schema on a handler result.

    A correct instance passes through untouched; anything else is validated
    against ``output_model``. A schema violation is a tool defect rather than
    a caller error, so it surfaces as ``AppError(INTERNAL_ERROR)``.
    """
    if isinstance(value, spec.output_model):
        return value
    try:
        return spec.output_model.model_validate(value)
    except ValidationError as exc:
        raise AppError(
            ErrorCode.INTERNAL_ERROR,
            f"tool {spec.name!r} produced output violating its schema",
            {"tool": spec.name, "errors": _error_fragments(exc)},
        ) from exc


#: Process-wide registry. Empty in Part 1: M3 tools are registered by the
#: adapter modules in Part 2, each with its real backing callable.
TOOL_REGISTRY = ToolRegistry()


def register_tool(spec: ToolSpec[InputT, OutputT]) -> None:
    """Register ``spec`` into :data:`TOOL_REGISTRY`."""
    TOOL_REGISTRY.register(spec)


def get_tool(tool: str) -> ToolSpec[Any, Any]:
    """Look up ``tool`` in :data:`TOOL_REGISTRY` (unknown -> VALIDATION_ERROR)."""
    return TOOL_REGISTRY.get(tool)


def check_permission(tool: str, agent: str) -> ToolSpec[Any, Any]:
    """Permission check against :data:`TOOL_REGISTRY` (denial -> FORBIDDEN)."""
    return TOOL_REGISTRY.check_permission(tool, agent)