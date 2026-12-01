"""Phase 9 M3 system &amp; scenario read-only tool adapters (Part 3).

Two tools from the frozen ``docs/01_architecture/agents.md`` §4 table:

- ``get_run_status`` (agent ``supervisor``) — a pure projection of the
  caller's run-state slice (status, the six ``RunCounters`` scalars,
  guardrail/error counts, run budgets) into ``RunStatusDTO``;
- ``list_presets`` (agent ``scenario_translator``) — a read-only listing of
  the frozen preset library from ``backend.simulation.scenarios``.

Approved M3 rules carried over from ``financial.py``:

- every input/output model declares ``extra="forbid"``;
- tools accept only minimal typed projections (scalars + nested DTOs) —
  never ``RiskState``, ``GraphState``, or an application object; the
  supervisor node maps state fields onto these projections before calling;
- read-only and deterministic; no database, filesystem, shell, network, or
  persistence capabilities (``list_presets`` reads module-level frozen
  constants only) and no arithmetic — ``get_run_status`` mirrors values;
- failures use ``AppError``/``ErrorCode`` with sanitized fragments only;
- importing this module registers both specs (read-only,
  ``retryable=True``, ``idempotent=True``).
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.agents.state import RunStatus
from backend.agents.tools.registry import (
    DEFAULT_TOOL_TIMEOUT_SECONDS,
    ToolSpec,
    register_tool,
)
from backend.core.errors import AppError, ErrorCode
from backend.simulation.scenarios import list_presets as list_scenario_presets


def _validation_fragments(exc: ValidationError) -> list[dict[str, Any]]:
    """Pydantic error fragments minus raw values (arguments never leak)."""
    return [
        {
            "loc": [str(part) for part in error.get("loc", ())],
            "msg": str(error.get("msg", "")),
            "type": str(error.get("type", "")),
        }
        for error in exc.errors()
    ]


class RunCountersDTO(BaseModel):
    """Projection of the frozen ``RunCounters`` scalars (agents.md §1)."""

    model_config = ConfigDict(extra="forbid")

    llm_calls: int = Field(default=0, ge=0)
    tool_calls: int = Field(default=0, ge=0)
    retries: int = Field(default=0, ge=0)
    replans: int = Field(default=0, ge=0)
    tokens_in: int = Field(default=0, ge=0)
    tokens_out: int = Field(default=0, ge=0)


class RunBudgetDTO(BaseModel):
    """Projection of the frozen ``RunBudgets`` (timeout + token budget)."""

    model_config = ConfigDict(extra="forbid")

    timeout_seconds: int = Field(default=600, ge=1)
    tokens: int | None = Field(default=None, ge=0)


class GetRunStatusInput(BaseModel):
    """``get_run_status`` arguments: the caller's run-state slice.

    Frozen §4 declares ``()`` (no business arguments); the stateless tool
    boundary still needs the slice, so the supervisor passes these typed
    projections instead of the ``RiskState`` object itself.
    """

    model_config = ConfigDict(extra="forbid")

    status: RunStatus = "running"
    counters: RunCountersDTO = Field(default_factory=RunCountersDTO)
    guardrail_event_count: int = Field(default=0, ge=0)
    error_count: int = Field(default=0, ge=0)
    budget: RunBudgetDTO = Field(default_factory=RunBudgetDTO)


class RunStatusDTO(BaseModel):
    """``() → RunStatusDTO`` (frozen §4)."""

    model_config = ConfigDict(extra="forbid")

    status: RunStatus
    counters: RunCountersDTO
    guardrail_event_count: int
    error_count: int
    budget: RunBudgetDTO


class ListPresetsInput(BaseModel):
    """``()`` — the frozen signature takes no arguments (``extra="forbid"``)."""

    model_config = ConfigDict(extra="forbid")


class PresetDTO(BaseModel):
    """One frozen §4 preset row (``backend.simulation.scenarios``)."""

    model_config = ConfigDict(extra="forbid")

    preset_id: str
    name: str
    description: str
    scenario_version: str
    params: dict[str, float]


class PresetListDTO(BaseModel):
    """Frozen §4 ``list[PresetDTO]`` wrapped in the executor's DTO schema."""

    model_config = ConfigDict(extra="forbid")

    presets: list[PresetDTO]


# ---------------------------------------------------------------------------
# Handlers (pure projections / frozen-constant reads — no arithmetic)
# ---------------------------------------------------------------------------


def get_run_status(inp: GetRunStatusInput) -> RunStatusDTO:
    """Pure projection — mirrors values and performs no arithmetic."""
    return RunStatusDTO(
        status=inp.status,
        counters=inp.counters.model_copy(deep=True),
        guardrail_event_count=inp.guardrail_event_count,
        error_count=inp.error_count,
        budget=inp.budget.model_copy(deep=True),
    )


def list_presets(inp: ListPresetsInput) -> PresetListDTO:
    """List the frozen preset library (module-level constants only)."""
    del inp
    presets: list[PresetDTO] = []
    for row in list_scenario_presets():
        try:
            presets.append(PresetDTO.model_validate(row))
        except ValidationError as exc:
            raise AppError(
                ErrorCode.INTERNAL_ERROR,
                "preset library row violates its PresetDTO schema",
                {"errors": _validation_fragments(exc)},
            ) from exc
    return PresetListDTO(presets=presets)


# ---------------------------------------------------------------------------
# Registration (frozen agents.md §4; read-only: retryable + idempotent)
# ---------------------------------------------------------------------------

register_tool(
    ToolSpec(
        name="get_run_status",
        allowed_agents=frozenset({"supervisor"}),
        input_model=GetRunStatusInput,
        output_model=RunStatusDTO,
        handler=get_run_status,
        timeout_seconds=DEFAULT_TOOL_TIMEOUT_SECONDS,
        retryable=True,
        idempotent=True,
    )
)
register_tool(
    ToolSpec(
        name="list_presets",
        allowed_agents=frozenset({"scenario_translator"}),
        input_model=ListPresetsInput,
        output_model=PresetListDTO,
        handler=list_presets,
        timeout_seconds=DEFAULT_TOOL_TIMEOUT_SECONDS,
        retryable=True,
        idempotent=True,
    )
)