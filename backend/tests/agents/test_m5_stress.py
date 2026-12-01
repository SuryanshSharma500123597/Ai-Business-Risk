"""Phase 9 M5-E: stress-engine node tests.

Drives the real ``make_stress_engine_node`` node and the frozen Phase 8
``run_stress`` engine directly — no test-only substitutions, except the
undefined-ratio test, which wraps the real engine (see its docstring).
"""

from __future__ import annotations

from typing import Any

import pytest

from backend.agents.graph_state import GraphState
from backend.agents.nodes import stress_engine as stress_engine_module
from backend.agents.nodes.stress_engine import make_stress_engine_node
from backend.agents.state import (
    GuardrailEvent,
    RunConfig,
    RunStatus,
    TwinResult,
    ValidatedData,
    ValidatedScenario,
)
from backend.data_engine.contracts import CompanyDataset, SyntheticCompanyConfig
from backend.data_engine.ingest.synthetic import generate_company
from backend.simulation.contracts import SimulationRatio, SimulationStatus
from backend.simulation.scenarios import (
    ScenarioConfirmationStatus,
    ScenarioOrigin,
    ScenarioParams,
    ScenarioProvenance,
)
from backend.simulation.scenarios import (
    ValidatedScenario as EngineValidatedScenario,
)
from backend.simulation.stress import StressTestResult


def _canonical_dataset() -> CompanyDataset:
    return generate_company(SyntheticCompanyConfig(seed=1001, periods=24))


def _engine_scenario(
    *,
    confirmation_status: ScenarioConfirmationStatus = ScenarioConfirmationStatus.VALIDATED,
    revenue_change_pct: float = -10.0,
) -> EngineValidatedScenario:
    """Build an engine-level ``ValidatedScenario`` for direct ``run_stress`` calls."""
    return EngineValidatedScenario(
        params=ScenarioParams(name="test scenario", revenue_change_pct=revenue_change_pct),
        confirmation_status=confirmation_status,
        origin=ScenarioOrigin.FORM,
        clamped=[],
        guardrail_events=[],
        mapping_notes=[],
        provenance=ScenarioProvenance(origin=ScenarioOrigin.FORM),
    )


def _state(
    *,
    scenario_params: dict[str, Any] | None = None,
    scenario_provenance: str = "form",
    data: ValidatedData | None = None,
    status: RunStatus = "running",
    events: list[GuardrailEvent] | None = None,
) -> GraphState:
    """Build a partial ``GraphState`` for direct node invocation."""
    if data is None:
        dataset = _canonical_dataset()
        data = ValidatedData(
            financials=dataset.model_dump(mode="json"),
            currency=str(dataset.profile.currency),
        )
    state: GraphState = {
        "config": RunConfig(seed=1001),
        "data": data,
        "status": status,
        "guardrail_events": events or [],
    }
    if scenario_params is not None:
        state["scenario"] = ValidatedScenario(
            params=scenario_params,
            provenance=scenario_provenance,
            mapping_notes=[],
        )
    return state


def _lifecycle_count(result: dict[str, Any]) -> int:
    events = result.get("guardrail_events") or []
    return sum(1 for e in events if e.rule == "node_execution")


def _seq_values(result: dict[str, Any]) -> list[int]:
    return [e.seq for e in (result.get("guardrail_events") or [])]


# ---------------------------------------------------------------------------
# Valid confirmed scenario — end-to-end through the node
# ---------------------------------------------------------------------------

def test_stress_valid_confirmed_scenario_populates_all_channels() -> None:
    """A valid confirmed scenario yields sim_baseline, sim_stressed, stress_comparison."""
    node = make_stress_engine_node(lambda: _canonical_dataset())
    state = _state(
        scenario_params={"name": "test", "revenue_change_pct": -10.0},
    )
    result = node(state)

    assert "sim_baseline" in result
    assert "sim_stressed" in result
    assert "stress_comparison" in result
    assert isinstance(result["sim_baseline"], TwinResult)
    assert isinstance(result["sim_stressed"], TwinResult)
    assert len(result["sim_baseline"].trajectory) > 0
    assert len(result["sim_stressed"].trajectory) > 0
    assert len(result["sim_baseline"].kpis) > 0
    assert len(result["sim_stressed"].kpis) > 0


def test_stress_maps_sim_baseline_from_engine_output() -> None:
    """``sim_baseline`` carries the baseline twin trajectory and KPIs."""
    node = make_stress_engine_node(lambda: _canonical_dataset())
    state = _state(
        scenario_params={"name": "test", "revenue_change_pct": -10.0},
    )
    result = node(state)

    baseline = result["sim_baseline"]
    assert baseline.trajectory[0].keys() >= {
        "period", "revenue", "cogs", "opex", "ebitda",
        "net_income", "cash", "debt", "interest_expense", "tax",
    }


def test_stress_maps_sim_stressed_from_engine_output() -> None:
    """``sim_stressed`` carries the stressed twin trajectory and KPIs."""
    node = make_stress_engine_node(lambda: _canonical_dataset())
    state = _state(
        scenario_params={"name": "test", "revenue_change_pct": -10.0},
    )
    result = node(state)

    stressed = result["sim_stressed"]
    assert stressed.trajectory[0].keys() >= {
        "period", "revenue", "cogs", "opex", "ebitda",
        "net_income", "cash", "debt", "interest_expense", "tax",
    }


def test_stress_maps_stress_comparison_from_engine_output() -> None:
    """``stress_comparison`` carries deltas, breaches and waterfall from the engine result."""
    node = make_stress_engine_node(lambda: _canonical_dataset())
    state = _state(
        scenario_params={"name": "test", "revenue_change_pct": -10.0},
    )
    result = node(state)

    comparison = result["stress_comparison"]
    assert isinstance(comparison.deltas, dict)
    assert isinstance(comparison.breaches, list)
    assert isinstance(comparison.waterfall, list)


def test_stress_node_keeps_undefined_ratios_as_none(monkeypatch: pytest.MonkeyPatch) -> None:
    """An undefined monthly ratio (``value=None``) reaches state as None, never a crash.

    The node used to call ``float(month.dscr.value)``. The synthetic data never
    yield an undefined DSCR (zero debt service scores 999), so this test wraps the
    real engine and marks the stressed run's first-month ratios undefined before
    the node maps them.
    """
    real_run_stress = stress_engine_module.run_stress
    undefined = SimulationRatio(value=None, status=SimulationStatus.MISSING_INPUT)

    def first_month_undefined(
        dataset: CompanyDataset, scenario: EngineValidatedScenario
    ) -> StressTestResult:
        result = real_run_stress(dataset, scenario)
        months = list(result.stressed.months)
        months[0] = months[0].model_copy(
            update={
                "dscr": undefined,
                "interest_coverage": undefined,
                "cash_runway_months": undefined,
            }
        )
        stressed = result.stressed.model_copy(update={"months": months})
        return result.model_copy(update={"stressed": stressed})

    monkeypatch.setattr(stress_engine_module, "run_stress", first_month_undefined)
    node = make_stress_engine_node(lambda: _canonical_dataset())
    result = node(_state(scenario_params={"name": "test", "revenue_change_pct": -10.0}))

    first, second = result["sim_stressed"].trajectory[:2]
    assert (first["dscr"], first["interest_coverage"], first["cash_runway_months"]) == (
        None,
        None,
        None,
    )
    assert isinstance(second["dscr"], float)  # defined months still map to floats
    assert all(m["dscr"] is not None for m in result["sim_baseline"].trajectory)
    assert "stress_comparison" in result
