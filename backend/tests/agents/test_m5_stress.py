"""Phase 9 M5-E: stress-engine node tests.

Drives the real ``make_stress_engine_node`` node and the frozen Phase 8
``run_stress`` engine directly — no test-only substitutions.
"""

from __future__ import annotations

from typing import Any

from backend.agents.graph_state import GraphState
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
from backend.simulation.scenarios import (
    ScenarioConfirmationStatus,
    ScenarioOrigin,
    ScenarioParams,
    ScenarioProvenance,
)
from backend.simulation.scenarios import (
    ValidatedScenario as EngineValidatedScenario,
)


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
