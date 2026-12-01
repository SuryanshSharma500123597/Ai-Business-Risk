"""Phase 9 M3 read-only financial tool adapters (Part 3).

Three tools, one per approved backing in the frozen architecture
(``docs/01_architecture/agents.md`` §4):

- ``get_financials`` (agent ``financial``) — validated projection of the
  supplied ``data.financials`` payload; reuses ``CompanyDataset`` /
  ``PeriodFinancials`` / ``CompanyProfile`` normalization exactly;
- ``compute_ratios`` (agent ``financial``) — delegates to the real
  ``calc_*`` functions through the real ``FormulaRegistry`` calculators;
  the adapter performs **no** arithmetic of its own (the only numeric
  operation it performs is mapping the engine's outputs into the
  tool-output models unchanged);
- ``compute_altman_z`` (agent ``financial``) — delegates to the existing
  ``calc_altman_z`` implementation verbatim.

Rules carried over from the approved M3 plan:

- every input/output model declares ``extra="forbid"``;
- tools accept only minimal typed projections (plain ``dict`` payloads plus
  scalars) — never ``RiskState``, ``GraphState``, or an application object;
- read-only and deterministic for a given input and engine version; no
  database, filesystem, shell, network, or persistence capabilities;
- missing inputs are **data, not fabricated numbers**: the engine's own
  ``MISSING_INPUT`` / ``INSUFFICIENT_HISTORY`` / ``UNAVAILABLE`` statuses
  pass through with ``value=None`` / ``score=None``;
- strict output contracts are enforced in the executor via
  ``registry.validate_output`` after execution; the handlers below return
  valid model instances, raising ``AppError`` only for genuine engine
  failures (never converting a typed engine ``AppError`` into a success).

The ``compute_ratios`` allowlist is :data:`RATIO_METRIC_ALLOWLIST`
(the exact 18-metric tuple from ``registry``). Unknown, excluded, or
duplicated ids, ``metric_ids`` outside 1..8, and ``period_index != -1``
are rejected with ``AppError(VALIDATION_ERROR)`` **before** calculation.

Stateless inputs (approved M3 plan): no tool ever receives ``RiskState`` /
``GraphState``, so each financial tool takes the caller's ``data.financials``
payload projection as a plain ``dict`` (plus scalars); ``compute_ratios``
additionally accepts an optional ``market_inputs`` dict projection of the
Stage 5 legs -- absent legs flow through as the engine's own ``UNAVAILABLE`` /
``MISSING_INPUT`` results, never fabricated numbers. Concentration ids
(``hhi``/``cr1``/``cr3``) use the engine's own period-level calculators
(``calc_*_buckets``: the per-bucket value averaged over the reported customer,
supplier, product and region buckets), so the tool and the engine always report
the same number for the same metric id. Importing this module
registers the three specs via ``register_tool`` (``system.py`` holds the
other two): read-only, ``retryable=True``, ``idempotent=True``.
"""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from backend.agents.tools.registry import (
    DEFAULT_TOOL_TIMEOUT_SECONDS,
    RATIO_METRIC_ALLOWLIST,
    ToolSpec,
    register_tool,
)
from backend.core.errors import AppError, ErrorCode
from backend.data_engine.contracts import (
    CompanyDataset,
    CompanyProfile,
    PeriodFinancials,
)
from backend.risk_engine.contracts import (
    REGISTRY_VERSION,
    MetricResult,
    MetricStatus,
    RiskEngineMarketInputs,
)
from backend.risk_engine.metrics import (
    calc_altman_z,
    calc_beta,
    calc_cash_runway_months,
    calc_ccc,
    calc_cr1_buckets,
    calc_cr3_buckets,
    calc_dio,
    calc_dpo,
    calc_dso,
    calc_equity_volatility,
    calc_es_95,
    calc_gdp_sensitivity,
    calc_hhi_buckets,
    calc_inflation_passthrough,
    calc_macro_fx_volatility,
    calc_opex_rigidity,
    calc_rate_environment,
    calc_receivable_trend,
    calc_revenue_volatility,
    calc_var_95,
)
from backend.risk_engine.registry import FormulaRegistry, build_default_registry
from backend.risk_engine.scoring import score_metric

# ---------------------------------------------------------------------------
# Shared engine surface: the real FormulaRegistry (metadata + anchors) and
# the sanitized-validation pattern every handler below relies on.
# ---------------------------------------------------------------------------

_RISK_REGISTRY: FormulaRegistry = build_default_registry()

#: The one supported ``period_index`` (approved M3 plan): the latest period.
_LATEST_PERIOD_INDEX = -1

#: Maximum number of ``metric_ids`` per ``compute_ratios`` call (1..8).
_MAX_RATIO_IDS = 8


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


def _validated_dataset(payload: dict[str, Any]) -> CompanyDataset:
    """Normalize the supplied ``data.financials`` payload or fail typed.

    Reuses the exact ``CompanyDataset`` / ``PeriodFinancials`` /
    ``CompanyProfile`` validation path; failures surface as
    ``AppError(VALIDATION_ERROR)`` carrying sanitized fragments only.
    """
    try:
        dataset = CompanyDataset.model_validate(payload)
    except ValidationError as exc:
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            "financials payload failed dataset validation",
            {"errors": _validation_fragments(exc)},
        ) from exc
    if not dataset.periods:
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            "financials payload contains no periods",
            {"reason": "empty_periods"},
        )
    return dataset


def _validated_market_inputs(payload: dict[str, Any] | None) -> RiskEngineMarketInputs | None:
    """Validate the optional Stage 5 projection (``None`` stays ``None``)."""
    if payload is None:
        return None
    try:
        return RiskEngineMarketInputs.model_validate(payload)
    except ValidationError as exc:
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            "market_inputs payload failed validation",
            {"errors": _validation_fragments(exc)},
        ) from exc


def _profile_payload(profile: CompanyProfile) -> dict[str, Any]:
    """JSON-mode dump of the validated profile (normalization untouched)."""
    return profile.model_dump(mode="json")


def _period_payload(period: PeriodFinancials) -> dict[str, Any]:
    """JSON-mode dump of one validated period (normalization untouched)."""
    return period.model_dump(mode="json")


# ---------------------------------------------------------------------------
# Input / output contracts (every model: extra="forbid")
# ---------------------------------------------------------------------------


class GetFinancialsInput(BaseModel):
    """``(periods: int = 12)`` plus the required ``data.financials`` payload."""

    model_config = ConfigDict(extra="forbid")

    financials: dict[str, Any]
    periods: int = Field(default=12, ge=1)


class FinancialsDTO(BaseModel):
    """Validated projection of the supplied dataset (latest ``periods``)."""

    model_config = ConfigDict(extra="forbid")

    profile: dict[str, Any]
    periods: list[dict[str, Any]]
    requested_periods: int
    returned_periods: int
    total_periods: int
    as_of: str
    currency: str


def get_financials(inp: GetFinancialsInput) -> FinancialsDTO:
    """Latest ``periods`` of the validated payload, projected unchanged."""
    dataset = _validated_dataset(inp.financials)
    profile = _profile_payload(dataset.profile)
    all_periods = [_period_payload(period) for period in dataset.periods]
    selected = all_periods[-inp.periods :] if inp.periods < len(all_periods) else all_periods
    return FinancialsDTO(
        profile=profile,
        periods=selected,
        requested_periods=inp.periods,
        returned_periods=len(selected),
        total_periods=len(all_periods),
        as_of=str(selected[-1]["period_end"]),
        currency=str(profile.get("currency", "")),
    )


class RatioResult(BaseModel):
    """One ratio: the engine's scored ``MetricResult`` mapped unchanged."""

    model_config = ConfigDict(extra="forbid")

    metric_id: str
    name: str
    dimension: str
    value: float | None = None
    score: float | None = None
    severity: str | None = None
    status: MetricStatus = MetricStatus.VALID
    message: str | None = None
    unit: str = ""
    inputs_used: dict[str, Any] = Field(default_factory=dict)
    registry_version: str = REGISTRY_VERSION
    period: str = ""


class RatioListDTO(BaseModel):
    """Frozen §4 ``list[RatioResult]`` wrapped in the executor's DTO schema.

    ``ToolSpec.output_model`` must be a ``BaseModel`` (registry contract), so
    the promised list rides in ``results`` together with the period context
    that identifies the ``period_index`` it was computed on.
    """

    model_config = ConfigDict(extra="forbid")

    results: list[RatioResult]
    period: str
    period_index: int = _LATEST_PERIOD_INDEX
    requested_metric_ids: list[str]
    registry_version: str = REGISTRY_VERSION


class ComputeRatiosInput(BaseModel):
    """Arguments for ``compute_ratios`` (frozen §4 + the approved M3 rules).

    ``metric_ids`` selects 1..8 ids from :data:`RATIO_METRIC_ALLOWLIST`;
    ``period_index`` supports only the latest period (``-1``) in M3.
    """

    model_config = ConfigDict(extra="forbid")

    financials: dict[str, Any]
    metric_ids: list[str]
    period_index: int = -1
    market_inputs: dict[str, Any] | None = None

    @field_validator("metric_ids")
    @classmethod
    def _metric_ids_are_non_empty(cls, ids: list[str]) -> list[str]:
        for metric_id in ids:
            if not metric_id.strip():
                raise ValueError("metric ids must be non-empty strings")
        return ids


def _ratio_result(res: MetricResult, period: str) -> RatioResult:
    """Map one engine result onto the tool DTO without touching its numbers."""
    return RatioResult(
        metric_id=res.metric_id,
        name=res.name,
        dimension=res.dimension,
        value=res.value,
        score=res.score,
        severity=str(res.severity) if res.severity is not None else None,
        status=res.status,
        message=res.message,
        unit=res.unit,
        inputs_used=dict(res.inputs_used),
        registry_version=res.registry_version,
        period=period,
    )


def _calculate_metric(
    metric_id: str,
    *,
    latest_period: dict[str, Any],
    history: list[dict[str, Any]],
    profile: dict[str, Any],
    equity_returns: list[float] | None,
    benchmark_returns: list[float] | None,
    fx_returns: list[float] | None,
    gross_margin_change_pp: float | None,
    cpi_change_pct: float | None,
    fedfunds_current: float | None,
    fedfunds_median: float | None,
    gdp_volatility: float | None,
) -> MetricResult:
    """Run the real ``calc_*`` for ``metric_id`` with the engine's routing.

    Mirrors ``QuantitativeRiskEngine.evaluate_company`` input routing exactly,
    except (documented M3 adjustments): concentration ids receive the selected
    period's customer share buckets (the engine's period-object dispatch
    cannot carry share lists), and market/macro legs default to ``None`` so
    the calculators emit their own typed missing-data statuses.
    """
    if metric_id == "dso":
        return calc_dso(latest_period)
    if metric_id == "dpo":
        return calc_dpo(latest_period)
    if metric_id == "ccc":
        # Engine-exact: ccc consumes the three component values, never periods.
        return calc_ccc(
            calc_dso(latest_period).value,
            calc_dio(latest_period).value,
            calc_dpo(latest_period).value,
        )
    if metric_id == "receivable_trend":
        return calc_receivable_trend(history)
    if metric_id == "revenue_volatility":
        return calc_revenue_volatility(history)
    if metric_id == "cash_runway_months":
        return calc_cash_runway_months(latest_period, history=history)
    if metric_id == "hhi":
        return calc_hhi_buckets(latest_period)
    if metric_id == "cr1":
        return calc_cr1_buckets(latest_period)
    if metric_id == "cr3":
        return calc_cr3_buckets(latest_period)
    if metric_id == "opex_rigidity":
        return calc_opex_rigidity(latest_period)
    if metric_id == "equity_volatility":
        return calc_equity_volatility(equity_returns)
    if metric_id == "var_95":
        return calc_var_95(equity_returns)
    if metric_id == "es_95":
        return calc_es_95(equity_returns)
    if metric_id == "beta":
        return calc_beta(equity_returns, benchmark_returns)
    if metric_id == "fx_volatility":
        return calc_macro_fx_volatility(fx_returns)
    if metric_id == "inflation_passthrough":
        return calc_inflation_passthrough(gross_margin_change_pp, cpi_change_pct)
    if metric_id == "rate_environment":
        return calc_rate_environment(fedfunds_current, fedfunds_median)
    if metric_id == "gdp_sensitivity":
        sector = str(profile.get("sector", "manufacturing"))
        if gdp_volatility is None:
            return calc_gdp_sensitivity(sector)
        return calc_gdp_sensitivity(sector, gdp_volatility)
    raise AppError(
        ErrorCode.VALIDATION_ERROR,
        f"metric {metric_id!r} has no M3 calculation route",
        {"metric_id": metric_id},
    )


def compute_ratios(inp: ComputeRatiosInput) -> RatioListDTO:
    """Compute the requested allowlisted metrics on the latest period."""
    metric_ids = list(inp.metric_ids)

    # Contract checks run before any calculation (approved M3 plan).
    if not metric_ids:
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            "at least one metric_id is required",
            {"count": 0},
        )
    if len(metric_ids) > _MAX_RATIO_IDS:
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            f"at most {_MAX_RATIO_IDS} metric_ids per call",
            {"count": len(metric_ids), "limit": _MAX_RATIO_IDS},
        )
    unknown = sorted({m for m in metric_ids if m not in RATIO_METRIC_ALLOWLIST})
    if unknown:
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            "metric_ids outside the frozen compute_ratios allowlist",
            {"unknown": unknown},
        )
    if len(set(metric_ids)) != len(metric_ids):
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            "duplicate metric_ids are not allowed",
            {"count": len(metric_ids)},
        )
    if inp.period_index != _LATEST_PERIOD_INDEX:
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            "only the latest period is supported (period_index = -1)",
            {"period_index": inp.period_index},
        )

    dataset = _validated_dataset(inp.financials)
    market = _validated_market_inputs(inp.market_inputs)

    history = [period.model_dump(mode="python") for period in dataset.periods]
    latest_period = history[-1]
    profile = dataset.profile.model_dump(mode="python")
    period_end = str(latest_period.get("period_end", ""))

    # Stage-5 legs, extracted exactly like the engine (absent -> None).
    equity_returns = (
        market.equity_returns.returns
        if market is not None and market.equity_returns is not None
        else None
    )
    benchmark_returns = (
        market.benchmark_returns.returns
        if market is not None and market.benchmark_returns is not None
        else None
    )
    fx_returns = (
        market.fx_returns.returns if market is not None and market.fx_returns is not None else None
    )
    gross_margin_change = market.gross_margin_change_pp_24m if market is not None else None
    cpi_change = market.cpi_change_pct_24m if market is not None else None
    fed_current = market.fedfunds_current if market is not None else None
    fed_median = market.fedfunds_trailing_5y_median if market is not None else None
    gdp_volatility = market.gdp_volatility if market is not None else None

    results: list[RatioResult] = []
    for metric_id in metric_ids:
        raw = _calculate_metric(
            metric_id,
            latest_period=latest_period,
            history=history,
            profile=profile,
            equity_returns=equity_returns,
            benchmark_returns=benchmark_returns,
            fx_returns=fx_returns,
            gross_margin_change_pp=gross_margin_change,
            cpi_change_pct=cpi_change,
            fedfunds_current=fed_current,
            fedfunds_median=fed_median,
            gdp_volatility=gdp_volatility,
        )
        definition = _RISK_REGISTRY.get(metric_id)
        if definition is None:  # pragma: no cover -- allowlist/registry consistency
            raise AppError(
                ErrorCode.INTERNAL_ERROR,
                "allowlisted metric missing from the formula registry",
                {"metric_id": metric_id},
            )
        results.append(_ratio_result(score_metric(raw, definition.anchors), period_end))

    return RatioListDTO(
        results=results,
        period=period_end,
        period_index=inp.period_index,
        requested_metric_ids=metric_ids,
        registry_version=REGISTRY_VERSION,
    )


# ---------------------------------------------------------------------------
# compute_altman_z (frozen agents.md §4: (variant) → AltmanResult)
# ---------------------------------------------------------------------------

#: Frozen tool variant (``docs/01_architecture/agents.md`` §4) → the engine's
#: own variant label produced by ``calc_altman_z`` (Spec §5/§9 auto-selection).
_ALTMAN_VARIANT_LABELS: dict[str, str] = {
    "public": "Z (Public Manufacturer)",
    "private": "Z' (Private Manufacturer)",
    "emerging": "Z'' (Non-Manufacturer)",
}


class ComputeAltmanZInput(BaseModel):
    """Arguments for ``compute_altman_z`` (frozen §4) + payload projection.

    ``variant`` is the frozen argument; ``market_equity`` is the public-market
    input the engine's ``calc_altman_z`` consumes — required for
    ``variant="public"``, rejected otherwise so the selected formula cannot
    silently change under the caller's feet.
    """

    model_config = ConfigDict(extra="forbid")

    financials: dict[str, Any]
    variant: Literal["public", "private", "emerging"]
    market_equity: float | None = None

    @field_validator("market_equity", mode="after")
    @classmethod
    def _finite_market_equity(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("market_equity must be finite")
        return value


class AltmanResult(BaseModel):
    """``compute_altman_z`` output: the scored ``MetricResult`` mapped unchanged."""

    model_config = ConfigDict(extra="forbid")

    metric_id: str
    name: str
    dimension: str
    value: float | None = None
    score: float | None = None
    severity: str | None = None
    status: MetricStatus = MetricStatus.VALID
    message: str | None = None
    unit: str = ""
    inputs_used: dict[str, Any] = Field(default_factory=dict)
    registry_version: str = REGISTRY_VERSION
    period: str = ""
    variant: Literal["public", "private", "emerging"]


def compute_altman_z(inp: ComputeAltmanZInput) -> AltmanResult:
    """Delegate to ``calc_altman_z`` verbatim and enforce the frozen variant.

    The engine's calculator auto-selects Z/Z'/Z'' from the payload facts
    (sector + ``market_equity``); the adapter only verifies that the produced
    variant equals the requested one — it never fabricates profile facts to
    force a formula. Missing balance-sheet concepts pass through as the
    engine's own ``MISSING_INPUT`` / ``FLAGGED`` statuses.
    """
    if inp.variant == "public" and inp.market_equity is None:
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            "variant 'public' requires market_equity",
            {"variant": inp.variant, "reason": "missing_market_equity"},
        )
    if inp.variant != "public" and inp.market_equity is not None:
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            "market_equity is only accepted for variant 'public'",
            {"variant": inp.variant, "reason": "unexpected_market_equity"},
        )

    dataset = _validated_dataset(inp.financials)
    latest_period = dataset.periods[-1].model_dump(mode="python")
    profile = dataset.profile.model_dump(mode="python")
    period_end = str(latest_period.get("period_end", ""))

    raw = calc_altman_z(latest_period, profile, inp.market_equity)
    computed = raw.inputs_used.get("variant")
    if computed is not None and str(computed) != _ALTMAN_VARIANT_LABELS[inp.variant]:
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            "payload profile does not produce the requested Altman variant",
            {"requested": inp.variant, "computed": str(computed)},
        )

    definition = _RISK_REGISTRY.get("altman_z_distance")
    if definition is None:  # pragma: no cover -- registry consistency
        raise AppError(
            ErrorCode.INTERNAL_ERROR,
            "altman_z_distance missing from the formula registry",
            {"metric_id": "altman_z_distance"},
        )
    scored = score_metric(raw, definition.anchors)

    return AltmanResult(
        metric_id=scored.metric_id,
        name=scored.name,
        dimension=scored.dimension,
        value=scored.value,
        score=scored.score,
        severity=str(scored.severity) if scored.severity is not None else None,
        status=scored.status,
        message=scored.message,
        unit=scored.unit,
        inputs_used=dict(scored.inputs_used),
        registry_version=scored.registry_version,
        period=period_end,
        variant=inp.variant,
    )


# ---------------------------------------------------------------------------
# Registration (frozen agents.md §4; read-only: retryable + idempotent)
# ---------------------------------------------------------------------------

register_tool(
    ToolSpec(
        name="get_financials",
        allowed_agents=frozenset({"financial"}),
        input_model=GetFinancialsInput,
        output_model=FinancialsDTO,
        handler=get_financials,
        timeout_seconds=DEFAULT_TOOL_TIMEOUT_SECONDS,
        retryable=True,
        idempotent=True,
    )
)
register_tool(
    ToolSpec(
        name="compute_ratios",
        allowed_agents=frozenset({"financial"}),
        input_model=ComputeRatiosInput,
        output_model=RatioListDTO,
        handler=compute_ratios,
        timeout_seconds=DEFAULT_TOOL_TIMEOUT_SECONDS,
        retryable=True,
        idempotent=True,
    )
)
register_tool(
    ToolSpec(
        name="compute_altman_z",
        allowed_agents=frozenset({"financial"}),
        input_model=ComputeAltmanZInput,
        output_model=AltmanResult,
        handler=compute_altman_z,
        timeout_seconds=DEFAULT_TOOL_TIMEOUT_SECONDS,
        retryable=True,
        idempotent=True,
    )
)

