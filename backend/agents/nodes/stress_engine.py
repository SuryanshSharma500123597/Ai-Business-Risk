"""Phase 9 M5-A: deterministic stress-engine node for the orchestration graph.

Connects a validated (confirmed) scenario to the frozen Phase 8 stress-testing
engine (``backend.simulation.stress.run_stress``) and maps engine outputs onto
the frozen state channels owned by ``stress_engine``:

- ``sim_baseline`` (TwinResult) — baseline trajectory + KPIs
- ``sim_stressed`` (TwinResult) — stressed trajectory + KPIs
- ``stress_comparison`` (StressComparison) — deltas, breaches, waterfall

Raw control node (self-auditing; same convention as ``supervisor_gate`` and the
scenario nodes): emits exactly one ``node_execution`` lifecycle event plus at
most one domain event per execution, allocated contiguously against committed
state through the trusted system path.

Failure policy (frozen, no new codes):
- Scenario not VALIDATED (not confirmed) → ``block`` event, no stress run,
  deterministic core unaffected.
- Engine failure (AppError from run_stress) → ``block`` event + RunError,
  no state writes except guardrail_events/errors.
- Twin invariant failure → same as engine failure; never papered over.
- Data too thin for the twin → ``block`` event naming what is missing; the risk
  profile is kept and no simulation runs.
- Missing inputs → ``block`` event, no simulation.
"""

from __future__ import annotations

from typing import Any

from backend.agents.graph_state import GraphState
from backend.agents.state import (
    GuardrailEvent,
    StressComparison,
    TwinResult,
    ValidatedScenario,
)
from backend.core.errors import AppError, ErrorCode
from backend.data_engine.contracts import CompanyDataset
from backend.simulation import scenarios as sc
from backend.simulation.assumptions import missing_twin_inputs
from backend.simulation.scenarios import (
    ScenarioConfirmationStatus,
    ScenarioOrigin,
    ScenarioParams,
    ScenarioProvenance,
)
from backend.simulation.stress import StressTestResult, run_stress

_NODE = "stress_engine"
_VALIDATION_CODES = (
    ErrorCode.SCENARIO_PENDING_CONFIRM,
    ErrorCode.VALIDATION_ERROR,
    ErrorCode.SCENARIO_OUT_OF_BOUNDS,
)


def _lifecycle(state: GraphState) -> list[GuardrailEvent]:
    base = len(state.get("guardrail_events") or [])
    return [
        GuardrailEvent(
            seq=base,
            rule="node_execution",
            severity="info",
            action="executed",
            detail=f"node '{_NODE}' completed",
        )
    ]


def _domain_event(
    state: GraphState,
    *,
    rule: str,
    severity: str,
    action: str,
    detail: str,
    seq_offset: int = 1,
) -> GuardrailEvent:
    base = len(state.get("guardrail_events") or [])
    return GuardrailEvent(
        seq=base + seq_offset,
        rule=rule,
        severity=severity,
        action=action,
        detail=detail,
    )


def _to_engine_scenario(state_scenario: ValidatedScenario) -> sc.ValidatedScenario:
    """Convert the state's simplified ValidatedScenario to the engine's schema.

    The state contract (agents.md §3) drops confirmation status, origin enum,
    clamp audit, and schema version. This node re-creates a full engine
    ``ValidatedScenario`` so the frozen ``run_stress`` engine code can
    safely consume it. ``confirmation_status`` is set to ``VALIDATED`` because
    the scenario was written to state (scenario_translator only writes
    confirmed scenarios; AI-origin still required the confirmation interrupt
    to return ``confirm`` first).
    """
    return sc.ValidatedScenario(
        params=ScenarioParams(**state_scenario.params),
        confirmation_status=ScenarioConfirmationStatus.VALIDATED,
        origin=ScenarioOrigin(state_scenario.provenance),
        clamped=[],
        guardrail_events=[],
        mapping_notes=list(state_scenario.mapping_notes),
        provenance=ScenarioProvenance(
            origin=ScenarioOrigin(state_scenario.provenance),
            source_text="",
            model="",
            preset_id=None,
        ),
    )


def _ratio_value(ratio: Any) -> float | None:
    """A monthly ratio's value, or None when the ratio is absent or undefined."""
    value = getattr(ratio, "value", None) if ratio is not None else None
    return float(value) if value is not None else None


def _twin_result_from_run(run: Any) -> TwinResult:
    """Map a ``SimulationRunResult`` onto the frozen ``TwinResult`` state shape.

    ``trajectory`` carries one dict per month (read-only projection of the
    emitted month records); ``kpis`` carries the summary's scalar metrics.
    No computed values are invented — every key comes from the engine output.
    """
    trajectory: list[dict[str, Any]] = []
    for month in run.months:
        trajectory.append(
            {
                "period": month.period_index,
                "revenue": month.revenue,
                "cogs": month.cogs,
                "opex": month.opex,
                "ebitda": month.ebitda,
                "net_income": month.net_income,
                "cash": month.cash,
                "debt": month.total_debt,
                "interest_expense": month.interest_expense,
                "tax": month.tax,
                # A ratio can be undefined (e.g. DSCR with no debt service): its
                # ``value`` is then None and must stay None, never float(None).
                "cash_runway_months": _ratio_value(month.cash_runway_months),
                "dscr": _ratio_value(month.dscr),
                "interest_coverage": _ratio_value(month.interest_coverage),
            }
        )
    kpis: dict[str, float] = {}
    summary = run.summary
    for key in ("min_cash", "min_cash_period", "final_cash", "final_debt",
                "final_revenue", "final_ebitda", "lowest_ebitda",
                "total_draws", "total_principal"):
        value = getattr(summary, key, None)
        if value is not None:
            kpis[key] = float(value)
    if summary.min_dscr is not None:
        kpis["min_dscr"] = float(summary.min_dscr)
    if summary.min_interest_coverage is not None:
        kpis["min_interest_coverage"] = float(summary.min_interest_coverage)
    return TwinResult(trajectory=trajectory, kpis=kpis)


def _stress_comparison_from_result(
    result: StressTestResult,
) -> StressComparison:
    """Map a ``StressTestResult`` onto the frozen ``StressComparison`` state shape.

    ``deltas`` carries KPI absolute deltas keyed by ``metric.scope``; ``breaches``
    carries breached rule names in frozen order; ``waterfall`` carries the
    frozen-order waterfall/bridge components. ``dimension_deltas`` is
    intentionally absent (deferred — see stress.py decision B2).
    """
    deltas: dict[str, float] = {}
    for impact in result.kpi_impacts:
        if impact.delta_absolute is not None:
            deltas[f"{impact.metric}.{impact.scope}"] = impact.delta_absolute
    breaches: list[str] = [
        b.rule for b in result.breaches if b.status == "breached"
    ]
    waterfall: list[dict[str, Any]] = []
    for comp in result.waterfall:
        entry: dict[str, Any] = {
            "component": comp.component,
            "delta_ebitda": comp.delta_ebitda,
        }
        if comp.delta_ni is not None:
            entry["delta_ni"] = comp.delta_ni
        if comp.note:
            entry["note"] = comp.note
        waterfall.append(entry)
    for comp in result.below_bridge:
        entry = {
            "component": comp.component,
            "delta_ebitda": comp.delta_ebitda,
        }
        if comp.delta_ni is not None:
            entry["delta_ni"] = comp.delta_ni
        if comp.note:
            entry["note"] = comp.note
        waterfall.append(entry)
    return StressComparison(
        deltas=deltas,
        breaches=breaches,
        waterfall=waterfall,
    )


def make_stress_engine_node(
    dataset_factory: Any,
) -> Any:
    """Build the ``stress_engine`` node.

    ``dataset_factory`` supplies the canonical ``CompanyDataset`` for the run
    (same seam used by ``validate_data`` / ``aggregator`` in M1b).
    """

    def stress_engine(state: GraphState) -> dict[str, Any]:
        events = _lifecycle(state)
        if state.get("status") == "failed":
            return {"guardrail_events": events}
        scenario = state.get("scenario")
        if scenario is None:
            events.append(
                _domain_event(
                    state,
                    rule="stress_engine",
                    severity="block",
                    action="denied",
                    detail="no committed scenario; stress skipped",
                    seq_offset=1,
                )
            )
            return {"guardrail_events": events}
        # Confirmation gate: a scenario is only committed to state after it has
        # been validated/confirmed (scenario_translator writes nothing on
        # cancel or unconfirmed). Presence of ``scenario`` in state means it
        # passed confirmation.
        data = state.get("data")
        try:
            dataset = CompanyDataset.model_validate(data.financials if data is not None else None)
        except (AttributeError, TypeError, ValueError) as exc:
            events.append(
                _domain_event(
                    state,
                    rule="stress_engine",
                    severity="block",
                    action="denied",
                    detail=f"cannot reconstruct dataset from committed data: {exc}",
                    seq_offset=1,
                )
            )
            return {"guardrail_events": events}
        gap = missing_twin_inputs(dataset)
        if gap is not None:
            events.append(
                _domain_event(
                    state,
                    rule="stress_engine",
                    severity="block",
                    action="denied",
                    detail=f"stress skipped: {gap}",
                    seq_offset=1,
                )
            )
            return {"guardrail_events": events}
        try:
            result = run_stress(dataset, _to_engine_scenario(scenario))
        except AppError as exc:
            if exc.code not in _VALIDATION_CODES:
                raise
            events.append(
                _domain_event(
                    state,
                    rule="stress_engine",
                    severity="block",
                    action="denied",
                    detail=f"stress execution refused ({exc.code})",
                    seq_offset=1,
                )
            )
            return {"guardrail_events": events}
        return {
            "guardrail_events": events,
            "sim_baseline": _twin_result_from_run(result.baseline),
            "sim_stressed": _twin_result_from_run(result.stressed),
            "stress_comparison": _stress_comparison_from_result(result),
        }

    return stress_engine