"""Phase 9 M3 tool layer -- Part 1: registry foundation.

Exposes the registry contract only: :class:`ToolSpec`, :class:`ToolRegistry`,
the frozen permission matrix (agents.md §4), the frozen 18-metric
``compute_ratios`` allowlist from the approved M3 plan, and strict
``extra="forbid"`` input/output validation helpers. The process registry is
intentionally **empty** -- the five approved tools (``get_run_status``,
``get_financials``, ``compute_ratios``, ``compute_altman_z``,
``list_presets``) are registered in Part 2 only once their backing
callables exist (frozen contract: ``docs/01_architecture/agents.md`` §4).
"""

from backend.agents.tools.registry import (
    DEFAULT_TOOL_TIMEOUT_SECONDS,
    PERMISSION_MATRIX,
    RATIO_METRIC_ALLOWLIST,
    TOOL_ALLOWED_AGENTS,
    TOOL_REGISTRY,
    ToolRegistry,
    ToolSpec,
    check_permission,
    get_tool,
    register_tool,
    validate_input,
    validate_output,
)

__all__ = [
    "DEFAULT_TOOL_TIMEOUT_SECONDS",
    "PERMISSION_MATRIX",
    "RATIO_METRIC_ALLOWLIST",
    "TOOL_ALLOWED_AGENTS",
    "TOOL_REGISTRY",
    "ToolRegistry",
    "ToolSpec",
    "check_permission",
    "get_tool",
    "register_tool",
    "validate_input",
    "validate_output",
]