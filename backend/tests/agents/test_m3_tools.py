"""Phase 9 M3 Part 3 adapter-tool tests — the five registered tools.

Covers the frozen registry contract (registration against the permission
matrix, retry/idempotence/timeout policy), strict input/output validation,
numeric parity with the real engines (``QuantitativeRiskEngine`` and the
direct ``calc_*`` functions), typed missing-input passthrough, Altman
variant enforcement, and executor round-trips with audit records.
Deterministic fixtures only — no network, no database, no sleeps.
"""

from __future__ import annotations

from typing import Any

import pytest

from backend.agents.tools import financial as financial_tools
from backend.agents.tools import system as system_tools
from backend.agents.tools.executor import ToolExecutor
from backend.agents.tools.registry import (
    DEFAULT_TOOL_TIMEOUT_SECONDS,
    PERMISSION_MATRIX,
    RATIO_METRIC_ALLOWLIST,
    TOOL_ALLOWED_AGENTS,
    TOOL_REGISTRY,
)
from backend.core.errors import AppError, ErrorCode
from backend.data_engine.contracts import CompanyDataset, Sector, SyntheticCompanyConfig
from backend.data_engine.ingest.synthetic import generate_company
from backend.risk_engine import period_basis
from backend.risk_engine.contracts import MetricResult, MetricStatus
from backend.risk_engine.engine import QuantitativeRiskEngine
from backend.risk_engine.metrics import (
    calc_altman_z,
    calc_cr1_buckets,
    calc_cr3_buckets,
    calc_hhi_buckets,
)
from backend.risk_engine.registry import FormulaRegistry, build_default_registry
from backend.risk_engine.scoring import score_metric
from backend.simulation.scenarios import SCENARIO_VERSION, list_presets

_FIVE_TOOLS = (
    "get_run_status",
    "get_financials",
    "compute_ratios",
    "compute_altman_z",
    "list_presets",
)


def _dataset(seed: int = 1001, periods: int = 24, sector: Sector | None = None) -> CompanyDataset:
    config = SyntheticCompanyConfig(
        seed=seed,
        periods=periods,
        sector=sector if sector is not None else Sector.MANUFACTURING,
    )
    return generate_company(config)


def _payload(seed: int = 1001, periods: int = 24, sector: Sector | None = None) -> dict[str, Any]:
    return _dataset(seed, periods, sector).model_dump(mode="json")


def _periods_of(dataset: CompanyDataset) -> list[dict[str, Any]]:
    return [period.model_dump(mode="python") for period in dataset.periods]


def _engine_metrics(dataset: CompanyDataset) -> dict[str, MetricResult]:
    report = QuantitativeRiskEngine().evaluate_company(dataset)
    return {metric.metric_id: metric for metric in report.metrics}


def _scored(calc_result: MetricResult, metric_id: str) -> MetricResult:
    """Score a direct ``calc_*`` result exactly like the engine does."""
    registry: FormulaRegistry = build_default_registry()
    definition = registry.get(metric_id)
    assert definition is not None, metric_id
    return score_metric(calc_result, definition.anchors)


# ---------------------------------------------------------------------------
# Registration & frozen permission matrix
# ---------------------------------------------------------------------------


def test_five_m3_tools_registered_with_frozen_contract() -> None:
    assert set(TOOL_REGISTRY.registered_names()) == set(_FIVE_TOOLS)
    for name in _FIVE_TOOLS:
        spec = TOOL_REGISTRY.get(name)
        allowed = {agent for agent, tools in PERMISSION_MATRIX.items() if name in tools}
        assert spec.allowed_agents == frozenset(allowed)
        assert spec.allowed_agents == TOOL_ALLOWED_AGENTS[name]
        assert spec.retryable is True
        assert spec.idempotent is True
        assert spec.timeout_seconds == DEFAULT_TOOL_TIMEOUT_SECONDS
        assert spec.input_model.model_config.get("extra") == "forbid"
        assert spec.output_model.model_config.get("extra") == "forbid"
        assert callable(spec.handler)


def test_every_allowlisted_metric_resolves_in_the_formula_registry() -> None:
    registry = build_default_registry()
    assert len(RATIO_METRIC_ALLOWLIST) == 18
    for metric_id in RATIO_METRIC_ALLOWLIST:
        assert registry.get(metric_id) is not None, metric_id


def test_permission_matrix_is_enforced_by_the_executor() -> None:
    executor = ToolExecutor(TOOL_REGISTRY)
    try:
        allowed = executor.execute(agent="supervisor", tool="get_run_status", args={})
        assert isinstance(allowed, system_tools.RunStatusDTO)
        for agent, tool in (
            ("financial", "get_run_status"),
            ("report", "compute_ratios"),
            ("financial", "list_presets"),
            ("supervisor", "compute_altman_z"),
        ):
            with pytest.raises(AppError) as excinfo:
                executor.execute(agent=agent, tool=tool, args={})
            assert excinfo.value.code is ErrorCode.FORBIDDEN
    finally:
        executor.close()


def test_executor_round_trip_emits_one_ok_audit_record() -> None:
    records: list[dict[str, Any]] = []
    executor = ToolExecutor(TOOL_REGISTRY, run_id="m3-tools-test", audit_sink=records.append)
    try:
        out = executor.execute(
            agent="financial",
            tool="get_financials",
            args={"financials": _payload(), "periods": 3},
        )
    finally:
        executor.close()
    assert isinstance(out, financial_tools.FinancialsDTO)
    assert out.returned_periods == 3
    assert len(records) == 1
    assert records[0]["outcome"] == "ok"
    assert records[0]["tool"] == "get_financials"
    assert records[0]["agent"] == "financial"
    assert records[0]["error_code"] is None


# ---------------------------------------------------------------------------
# get_financials
# ---------------------------------------------------------------------------


def test_get_financials_returns_latest_periods_in_order() -> None:
    dataset = _dataset()
    out = financial_tools.get_financials(
        financial_tools.GetFinancialsInput(financials=_payload(), periods=6)
    )
    expected = [period.model_dump(mode="json") for period in dataset.periods[-6:]]
    assert out.periods == expected
    assert out.requested_periods == 6
    assert out.returned_periods == 6
    assert out.total_periods == 24
    assert out.as_of == expected[-1]["period_end"]
    assert out.profile["name"] == dataset.profile.name
    assert out.currency == str(dataset.profile.currency)


def test_get_financials_more_requested_than_available_returns_all() -> None:
    out = financial_tools.get_financials(
        financial_tools.GetFinancialsInput(financials=_payload(), periods=100)
    )
    assert out.requested_periods == 100
    assert out.returned_periods == 24
    assert out.total_periods == 24


def test_get_financials_invalid_payload_fails_typed_without_leaking_values() -> None:
    with pytest.raises(AppError) as excinfo:
        financial_tools.get_financials(
            financial_tools.GetFinancialsInput(financials={"periods": "nope"})
        )
    assert excinfo.value.code is ErrorCode.VALIDATION_ERROR
    assert "nope" not in str(excinfo.value.details)


def test_get_financials_empty_periods_payload_is_rejected() -> None:
    payload = {"profile": {"name": "Empty Co", "sector": "manufacturing"}, "periods": []}
    with pytest.raises(AppError) as excinfo:
        financial_tools.get_financials(financial_tools.GetFinancialsInput(financials=payload))
    assert excinfo.value.code is ErrorCode.VALIDATION_ERROR


def test_get_financials_rejects_bad_arguments_via_executor() -> None:
    executor = ToolExecutor(TOOL_REGISTRY)
    try:
        with pytest.raises(AppError) as zero:
            executor.execute(
                agent="financial",
                tool="get_financials",
                args={"financials": _payload(), "periods": 0},
            )
        assert zero.value.code is ErrorCode.VALIDATION_ERROR

        with pytest.raises(AppError) as extra:
            executor.execute(
                agent="financial",
                tool="get_financials",
                args={"financials": _payload(), "extra": 1},
            )
        assert extra.value.code is ErrorCode.VALIDATION_ERROR
    finally:
        executor.close()


# ---------------------------------------------------------------------------
# compute_ratios
# ---------------------------------------------------------------------------


def test_compute_ratios_matches_engine_for_period_routed_metrics() -> None:
    dataset = _dataset()
    metric_ids = [
        "dso",
        "dpo",
        "ccc",
        "opex_rigidity",
        "receivable_trend",
        "revenue_volatility",
        "cash_runway_months",
    ]
    out = financial_tools.compute_ratios(
        financial_tools.ComputeRatiosInput(financials=_payload(), metric_ids=metric_ids)
    )
    assert [result.metric_id for result in out.results] == metric_ids
    assert out.period_index == -1
    assert out.requested_metric_ids == metric_ids
    engine_by_id = _engine_metrics(dataset)
    for result in out.results:
        engine_result = engine_by_id[result.metric_id]
        assert result.value == engine_result.value, result.metric_id
        assert result.score == engine_result.score, result.metric_id
        assert result.status == engine_result.status, result.metric_id


def test_compute_ratios_concentration_matches_the_engine_bucket_averages() -> None:
    """The tool and the engine must report the same number for the same metric id."""
    dataset = _dataset()
    out = financial_tools.compute_ratios(
        financial_tools.ComputeRatiosInput(financials=_payload(), metric_ids=["hhi", "cr1", "cr3"])
    )
    latest = dataset.periods[-1].model_dump(mode="python")
    expected = {
        "hhi": _scored(calc_hhi_buckets(latest), "hhi"),
        "cr1": _scored(calc_cr1_buckets(latest), "cr1"),
        "cr3": _scored(calc_cr3_buckets(latest), "cr3"),
    }
    by_id = {result.metric_id: result for result in out.results}
    for metric_id, engine_result in expected.items():
        assert by_id[metric_id].value == engine_result.value, metric_id
        assert by_id[metric_id].score == engine_result.score, metric_id
        assert by_id[metric_id].status == engine_result.status, metric_id

    # ... and it is the number the full engine puts in the Concentration dimension.
    report = QuantitativeRiskEngine().evaluate_company(dataset)
    engine_metrics = {m.metric_id: m for m in report.composite.dimensions["concentration"].metrics}
    for metric_id in ("hhi", "cr1", "cr3"):
        assert by_id[metric_id].value == pytest.approx(engine_metrics[metric_id].value)
        assert by_id[metric_id].score == pytest.approx(engine_metrics[metric_id].score)

    reported = [b for b in ("customers", "suppliers", "products", "regions") if latest.get(b)]
    assert by_id["hhi"].inputs_used["bucket_count"] == len(reported) >= 2
    assert by_id["hhi"].value is not None and by_id["hhi"].value > 0.0
    assert by_id["cr1"].value is not None and 0.0 < by_id["cr1"].value <= 1.0


# ---------------------------------------------------------------------------
# compute_ratios — contract rejections (raised before any calculation)
# ---------------------------------------------------------------------------


def test_compute_ratios_rejects_empty_metric_ids() -> None:
    with pytest.raises(AppError) as excinfo:
        financial_tools.compute_ratios(
            financial_tools.ComputeRatiosInput(financials=_payload(), metric_ids=[])
        )
    assert excinfo.value.code is ErrorCode.VALIDATION_ERROR
    assert excinfo.value.details["count"] == 0


def test_compute_ratios_rejects_more_than_eight_metric_ids() -> None:
    too_many = list(RATIO_METRIC_ALLOWLIST)[:9]
    assert len(too_many) == 9
    with pytest.raises(AppError) as excinfo:
        financial_tools.compute_ratios(
            financial_tools.ComputeRatiosInput(financials=_payload(), metric_ids=too_many)
        )
    assert excinfo.value.code is ErrorCode.VALIDATION_ERROR
    assert excinfo.value.details["count"] == 9
    assert excinfo.value.details["limit"] == 8


def test_compute_ratios_rejects_unknown_metric_ids() -> None:
    with pytest.raises(AppError) as excinfo:
        financial_tools.compute_ratios(
            financial_tools.ComputeRatiosInput(
                financials=_payload(), metric_ids=["dso", "not_a_metric"]
            )
        )
    assert excinfo.value.code is ErrorCode.VALIDATION_ERROR
    assert excinfo.value.details["unknown"] == ["not_a_metric"]


def test_compute_ratios_rejects_duplicate_metric_ids() -> None:
    with pytest.raises(AppError) as excinfo:
        financial_tools.compute_ratios(
            financial_tools.ComputeRatiosInput(financials=_payload(), metric_ids=["dso", "dso"])
        )
    assert excinfo.value.code is ErrorCode.VALIDATION_ERROR
    assert excinfo.value.details["count"] == 2


def test_compute_ratios_rejects_non_latest_period_index() -> None:
    with pytest.raises(AppError) as excinfo:
        financial_tools.compute_ratios(
            financial_tools.ComputeRatiosInput(
                financials=_payload(), metric_ids=["dso"], period_index=0
            )
        )
    assert excinfo.value.code is ErrorCode.VALIDATION_ERROR
    assert excinfo.value.details["period_index"] == 0


# ---------------------------------------------------------------------------
# compute_ratios — typed passthrough of missing market legs (data, not numbers)
# ---------------------------------------------------------------------------


def test_compute_ratios_missing_market_legs_match_engine_typed_statuses() -> None:
    dataset = _dataset()
    metric_ids = ["equity_volatility", "var_95", "es_95", "beta", "fx_volatility"]
    out = financial_tools.compute_ratios(
        financial_tools.ComputeRatiosInput(financials=_payload(), metric_ids=metric_ids)
    )
    engine_by_id = _engine_metrics(dataset)
    for result in out.results:
        engine_result = engine_by_id[result.metric_id]
        assert result.status == engine_result.status, result.metric_id
        assert result.value == engine_result.value, result.metric_id
        assert result.score == engine_result.score, result.metric_id
        assert result.value is None, result.metric_id
        assert result.score is None, result.metric_id


# ---------------------------------------------------------------------------
# compute_altman_z — variant enforcement & numeric parity
# ---------------------------------------------------------------------------


def test_compute_altman_z_public_variant_requires_market_equity() -> None:
    with pytest.raises(AppError) as excinfo:
        financial_tools.compute_altman_z(
            financial_tools.ComputeAltmanZInput(financials=_payload(), variant="public")
        )
    assert excinfo.value.code is ErrorCode.VALIDATION_ERROR
    assert excinfo.value.details["reason"] == "missing_market_equity"


def test_compute_altman_z_rejects_market_equity_for_non_public_variants() -> None:
    with pytest.raises(AppError) as excinfo:
        financial_tools.compute_altman_z(
            financial_tools.ComputeAltmanZInput(
                financials=_payload(), variant="private", market_equity=1000.0
            )
        )
    assert excinfo.value.code is ErrorCode.VALIDATION_ERROR
    assert excinfo.value.details["reason"] == "unexpected_market_equity"


def test_compute_altman_z_public_variant_matches_direct_calc_with_market_equity() -> None:
    dataset = _dataset()
    latest = dataset.periods[-1].model_dump(mode="python")
    market_equity = float(latest["equity"]) * 1.5
    out = financial_tools.compute_altman_z(
        financial_tools.ComputeAltmanZInput(
            financials=_payload(), variant="public", market_equity=market_equity
        )
    )
    expected = _scored(
        period_basis.calculate_altman(
            _periods_of(dataset), dataset.profile.model_dump(mode="python"), market_equity
        ),
        "altman_z_distance",
    )
    assert out.value == expected.value
    assert out.score == expected.score
    assert out.status == expected.status
    assert out.name == "Altman Z (Public Manufacturer)"
    assert out.variant == "public"
    assert out.metric_id == "altman_z_distance"
    assert out.inputs_used["variant"] == "Z (Public Manufacturer)"


def test_compute_altman_z_private_variant_matches_engine() -> None:
    dataset = _dataset()
    out = financial_tools.compute_altman_z(
        financial_tools.ComputeAltmanZInput(financials=_payload(), variant="private")
    )
    engine_result = _engine_metrics(dataset)["altman_z_distance"]
    assert out.value == engine_result.value
    assert out.score == engine_result.score
    assert out.status == engine_result.status
    assert out.inputs_used["variant"] == "Z' (Private Manufacturer)"


def test_compute_altman_z_emerging_variant_matches_non_manufacturer_calc() -> None:
    dataset = _dataset(sector=Sector.RETAIL)
    out = financial_tools.compute_altman_z(
        financial_tools.ComputeAltmanZInput(
            financials=_payload(sector=Sector.RETAIL), variant="emerging"
        )
    )
    expected = _scored(
        period_basis.calculate_altman(
            _periods_of(dataset), dataset.profile.model_dump(mode="python"), None
        ),
        "altman_z_distance",
    )
    assert out.value == expected.value
    assert out.score == expected.score
    assert out.status is MetricStatus.VALID
    assert out.variant == "emerging"
    assert out.inputs_used["variant"] == "Z'' (Non-Manufacturer)"


def test_compute_altman_z_variant_mismatch_is_typed_validation_error() -> None:
    # The manufacturing payload computes as Z' (Private) and cannot answer
    # "emerging" — the adapter refuses instead of returning the wrong model.
    with pytest.raises(AppError) as excinfo:
        financial_tools.compute_altman_z(
            financial_tools.ComputeAltmanZInput(financials=_payload(), variant="emerging")
        )
    assert excinfo.value.code is ErrorCode.VALIDATION_ERROR
    assert excinfo.value.details == {
        "requested": "emerging",
        "computed": "Z' (Private Manufacturer)",
    }


def test_compute_altman_z_missing_balance_sheet_passes_typed_status_through() -> None:
    thin = {
        "profile": {"name": "Thin Co", "sector": "manufacturing"},
        "periods": [
            {
                "period_start": "2025-01-01",
                "period_end": "2025-12-31",
                "frequency": "annual",
                "source": "synthetic",
            }
        ],
    }
    out = financial_tools.compute_altman_z(
        financial_tools.ComputeAltmanZInput(financials=thin, variant="private")
    )
    assert out.status is MetricStatus.MISSING_INPUT
    assert out.value is None
    assert out.score is None
    assert out.message  # the engine's own message — never a fabricated number


def test_compute_altman_z_zero_assets_flags_with_engine_score() -> None:
    payload = _payload()
    payload["periods"][-1]["total_assets"] = 0.0
    out = financial_tools.compute_altman_z(
        financial_tools.ComputeAltmanZInput(financials=payload, variant="private")
    )
    dataset = CompanyDataset.model_validate(payload)
    latest = dataset.periods[-1].model_dump(mode="python")
    expected = _scored(
        calc_altman_z(latest, dataset.profile.model_dump(mode="python")), "altman_z_distance"
    )
    assert out.status is MetricStatus.FLAGGED
    assert out.value == -5.0 == expected.value
    assert out.score == expected.score
    assert out.period == str(latest["period_end"])


# ---------------------------------------------------------------------------
# get_run_status / list_presets (system.py)
# ---------------------------------------------------------------------------


def test_get_run_status_is_a_pure_projection_with_copied_slices() -> None:
    inp = system_tools.GetRunStatusInput(
        counters=system_tools.RunCountersDTO(
            llm_calls=3, tool_calls=5, retries=1, replans=0, tokens_in=120, tokens_out=80
        ),
        guardrail_event_count=2,
        error_count=1,
        budget=system_tools.RunBudgetDTO(timeout_seconds=300, tokens=50_000),
    )
    out = system_tools.get_run_status(inp)
    assert out.status == inp.status
    assert out.counters.model_dump() == inp.counters.model_dump()
    assert out.budget.model_dump() == inp.budget.model_dump()
    assert out.guardrail_event_count == 2
    assert out.error_count == 1
    # Mutating the returned projection must not touch the caller's slice.
    out.counters.llm_calls = 999
    out.budget.timeout_seconds = 1
    assert inp.counters.llm_calls == 3
    assert inp.budget.timeout_seconds == 300


def test_get_run_status_rejects_extra_and_invalid_arguments_via_executor() -> None:
    executor = ToolExecutor(TOOL_REGISTRY)
    try:
        with pytest.raises(AppError) as extra:
            executor.execute(
                agent="supervisor", tool="get_run_status", args={"unexpected": True}
            )
        assert extra.value.code is ErrorCode.VALIDATION_ERROR
        with pytest.raises(AppError) as negative:
            executor.execute(
                agent="supervisor", tool="get_run_status", args={"counters": {"llm_calls": -1}}
            )
        assert negative.value.code is ErrorCode.VALIDATION_ERROR
    finally:
        executor.close()


def test_list_presets_returns_the_frozen_preset_rows() -> None:
    out = system_tools.list_presets(system_tools.ListPresetsInput())
    expected = list_presets()
    assert len(out.presets) == len(expected) == 8
    for preset, row in zip(out.presets, expected, strict=True):
        assert preset.preset_id == row["preset_id"]
        assert preset.name == row["name"]
        assert preset.description == row["description"]
        assert preset.scenario_version == SCENARIO_VERSION == row["scenario_version"]
        assert dict(preset.params) == row["params"]


def test_list_presets_round_trip_and_argument_rejection_via_executor() -> None:
    executor = ToolExecutor(TOOL_REGISTRY)
    try:
        out = executor.execute(agent="scenario_translator", tool="list_presets", args={})
        assert isinstance(out, system_tools.PresetListDTO)
        assert len(out.presets) == 8
        with pytest.raises(AppError) as excinfo:
            executor.execute(
                agent="scenario_translator", tool="list_presets", args={"preset_id": "recession"}
            )
        assert excinfo.value.code is ErrorCode.VALIDATION_ERROR
    finally:
        executor.close()