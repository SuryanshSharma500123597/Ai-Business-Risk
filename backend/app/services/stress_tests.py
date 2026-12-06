"""Stress tests against a finished analysis (M8 P1; reuses the frozen stress engine).

``create`` runs ``simulation.stress.run_stress`` once (no duplicate engine) and
persists, in ONE transaction, exactly two ``simulation_runs`` rows (baseline:
``is_baseline=true``, ``scenario_id`` NULL; stressed: ``scenario_id`` set) and one
``stress_comparisons`` row that owns them. The response is always rebuilt from
those three rows (``build_response``), never from the scenario or policy rows,
which may later be versioned or deleted.

Guards (each before any write):

- the analysis is the user's and ``completed``/``needs_review``;
- the scenario belongs to this analysis and is ``validated``
  (``awaiting_confirmation`` -> 409 ``SCENARIO_PENDING_CONFIRM``; ``cancelled`` -> 409);
- an optional breach policy is the user's **latest** version;
- the company's stored data still hashes to the analysis's
  ``input_snapshot.dataset_sha256`` (otherwise 409: the stress test would describe
  different data than the analysis).

Storage layout (all JSON):

- ``simulation_runs.trajectories`` = ``{"months": [SimulationMonth, ...]}``;
  ``kpis`` = the run summary; ``params_snapshot`` = the rest of the engine run
  (``run_meta``: dates, invariants, diagnostics, provenance) plus what was applied
  (dataset hash, horizon, and for the stressed run the scenario params).
- ``stress_comparisons.versions`` = engine provenance: the four versions, the
  validated-params hash and the engine's causality/advice notes.

With that, the engine's ``StressTestResult`` can be rebuilt exactly and its
``result_hash`` recomputed (``rebuild_engine_result``).
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.services.analyses import dataset_sha256
from backend.app.services.audit import record_audit
from backend.app.services.breach_policies import (
    BreachPolicyService,
    engine_policy,
    resolved_thresholds,
)
from backend.core.errors import AppError, ErrorCode
from backend.data_engine.storage import load_company
from backend.database.models import (
    Analysis,
    Company,
    Scenario,
    SimulationRun,
    StressComparison,
)
from backend.simulation import scenarios as sc
from backend.simulation.assumptions import missing_twin_inputs
from backend.simulation.contracts import SimulationRunResult
from backend.simulation.scenarios import ScenarioConfirmationStatus, ScenarioOrigin
from backend.simulation.scenarios import confirm as confirm_scenario
from backend.simulation.stress import StressTestResult, _hash_result, run_stress

#: Frozen simulation.md §5 trajectory series, as API field -> SimulationMonth field.
TRAJECTORY_FIELDS: dict[str, str] = {
    "revenue": "revenue",
    "gross_profit": "gross_profit",
    "ebitda": "ebitda",
    "ebit": "ebit",
    "net_income": "net_income",
    "cash": "cash",
    "debt": "total_debt",
    "receivables": "receivables",
    "inventory": "inventory",
    "payables": "payables",
}
RATIO_FIELDS: dict[str, str] = {
    "dscr": "dscr",
    "interest_coverage": "interest_coverage",
    "runway_months": "cash_runway_months",
}
_RUN_BODY = ("months", "summary")


def _engine_scenario(row: Scenario) -> sc.ValidatedScenario:
    """The engine scenario for a stored, validated scenario row.

    The stored params are revalidated through the engine (idempotent for params
    that already passed validation), which also yields the provenance hash. An
    AI scenario stored as ``validated`` was confirmed by the user, so the engine's
    ``confirm`` step is applied to it.
    """
    validated = sc.validate_params(
        dict(row.params),
        origin=ScenarioOrigin(row.type),
        mapping_notes=list((row.translation or {}).get("mapping_notes") or []),
        source_text=row.source_text or "",
    )
    if validated.confirmation_status is ScenarioConfirmationStatus.AWAITING_CONFIRMATION:
        validated = confirm_scenario(validated)
    return validated


def _run_row(
    run: SimulationRunResult,
    *,
    analysis_id: UUID,
    scenario_id: UUID | None,
    horizon_months: int,
    applied: dict[str, Any],
) -> SimulationRun:
    dumped = run.model_dump(mode="json")
    return SimulationRun(
        analysis_id=analysis_id,
        scenario_id=scenario_id,
        is_baseline=scenario_id is None,
        horizon_months=horizon_months,
        trajectories={"months": dumped["months"]},
        kpis=dumped["summary"],
        params_snapshot={
            **applied,
            "run_meta": {k: v for k, v in dumped.items() if k not in _RUN_BODY},
        },
    )


class StressTestService:
    def __init__(self, session: Session) -> None:
        self.session = session

    # lookups ------------------------------------------------------------------------------

    def owned(self, stress_test_id: str, user_id: UUID) -> StressComparison:
        try:
            row = self.session.get(StressComparison, UUID(stress_test_id))
        except (ValueError, AttributeError):
            row = None
        if row is None:
            raise AppError(ErrorCode.NOT_FOUND, "stress test not found")
        analysis = self.session.get(Analysis, row.analysis_id)
        company = self.session.get(Company, analysis.company_id) if analysis else None
        if company is None or company.user_id != user_id:
            raise AppError(ErrorCode.NOT_FOUND, "stress test not found")
        return row

    def list_for_analysis(
        self, analysis: Analysis, *, limit: int, offset: int
    ) -> tuple[int, list[tuple[StressComparison, int]]]:
        """The analysis's stored stress tests with their horizon, newest first.

        Read-only. The caller has already checked ownership of ``analysis``. The horizon
        comes from the stressed simulation run the comparison owns.
        """
        total = self.session.scalar(
            select(func.count())
            .select_from(StressComparison)
            .where(StressComparison.analysis_id == analysis.id)
        )
        rows = self.session.execute(
            select(StressComparison, SimulationRun.horizon_months)
            .join(SimulationRun, SimulationRun.id == StressComparison.stressed_run_id)
            .where(StressComparison.analysis_id == analysis.id)
            .order_by(StressComparison.created_at.desc(), StressComparison.id)
            .limit(limit)
            .offset(offset)
        ).all()
        return int(total or 0), [(row, int(horizon)) for row, horizon in rows]

    def runs(self, row: StressComparison) -> tuple[SimulationRun, SimulationRun]:
        baseline = self.session.get(SimulationRun, row.baseline_run_id)
        stressed = self.session.get(SimulationRun, row.stressed_run_id)
        if baseline is None or stressed is None:  # pragma: no cover - FK NO ACTION
            raise AppError(ErrorCode.INTERNAL_ERROR, "stress test runs are missing")
        return baseline, stressed

    # create ---------------------------------------------------------------------------------

    def create(
        self,
        analysis: Analysis,
        scenario_id: str,
        breach_policy_id: str | None,
        user_id: UUID,
    ) -> StressComparison:
        if analysis.status not in ("completed", "needs_review"):
            raise AppError(
                ErrorCode.RUN_STATE_INVALID,
                "stress tests run only against a completed or needs_review analysis",
                {"status": analysis.status},
            )
        scenario = self._scenario(analysis, scenario_id)
        policy_row = (
            BreachPolicyService(self.session).usable(breach_policy_id, user_id)
            if breach_policy_id is not None
            else None
        )
        dataset = load_company(self.session, analysis.company_id)
        expected = (analysis.input_snapshot or {}).get("dataset_sha256")
        if dataset is None or expected is None or dataset_sha256(dataset) != expected:
            raise AppError(
                ErrorCode.RUN_STATE_INVALID,
                "the company's financial data changed after this analysis; start a new "
                "analysis to stress-test the current data",
            )
        gap = missing_twin_inputs(dataset)
        if gap is not None:
            raise AppError(ErrorCode.VALIDATION_ERROR, gap)
        result = run_stress(
            dataset,
            _engine_scenario(scenario),
            policy=engine_policy(policy_row) if policy_row is not None else None,
        )
        thresholds = resolved_thresholds(policy_row)
        baseline = _run_row(
            result.baseline,
            analysis_id=analysis.id,
            scenario_id=None,
            horizon_months=result.horizon_months,
            applied={"dataset_sha256": expected, "horizon_months": result.horizon_months},
        )
        stressed = _run_row(
            result.stressed,
            analysis_id=analysis.id,
            scenario_id=scenario.id,
            horizon_months=result.horizon_months,
            applied={
                "dataset_sha256": expected,
                "horizon_months": result.horizon_months,
                "scenario_params": dict(scenario.params),
                "thresholds": thresholds,
            },
        )
        self.session.add_all([baseline, stressed])
        self.session.flush()
        dumped = result.model_dump(mode="json")
        row = StressComparison(
            analysis_id=analysis.id,
            scenario_id=scenario.id,
            baseline_run_id=baseline.id,
            stressed_run_id=stressed.id,
            kpi_deltas=dumped["kpi_impacts"],
            breaches=dumped["breaches"],
            waterfall=dumped["waterfall"],
            dimension_deltas=dumped["dimension_deltas"],
            breach_policy_id=policy_row.id if policy_row is not None else None,
            policy_snapshot={
                "breach_policy_id": str(policy_row.id) if policy_row is not None else None,
                "thresholds": thresholds,
            },
            below_bridge=dumped["below_bridge"],
            interaction_residual=result.interaction_residual,
            dimension_deltas_note=dumped["dimension_deltas_note"],
            scenario_name=result.scenario_name,
            dataset_sha256=expected,
            versions={
                "stress_version": result.stress_version,
                "scenario_version": result.scenario_version,
                "twin_version": result.twin_version,
                "registry_version": result.registry_version,
                "validated_params_hash": result.validated_params_hash,
                "causality_note": result.causality_note,
                "advice_note": result.advice_note,
            },
            result_hash=result.result_hash,
            created_by=user_id,
        )
        self.session.add(row)
        self.session.flush()
        record_audit(
            self.session,
            actor=str(user_id),
            action="stress_test.create",
            object_type="stress_test",
            object_id=str(row.id),
            payload={
                "analysis_id": str(analysis.id),
                "scenario_id": str(scenario.id),
                "breach_policy_id": breach_policy_id,
            },
        )
        self.session.commit()
        return row

    def _scenario(self, analysis: Analysis, scenario_id: str) -> Scenario:
        try:
            scenario = self.session.get(Scenario, UUID(scenario_id))
        except (ValueError, AttributeError):
            scenario = None
        if scenario is None or scenario.analysis_id != analysis.id:
            raise AppError(ErrorCode.NOT_FOUND, "scenario not found for this analysis")
        if scenario.status == "awaiting_confirmation":
            raise AppError(
                ErrorCode.SCENARIO_PENDING_CONFIRM,
                "confirm this AI-translated scenario before stress-testing it",
            )
        if scenario.status != "validated":
            raise AppError(
                ErrorCode.RUN_STATE_INVALID,
                "this scenario was cancelled",
                {"status": scenario.status},
            )
        return scenario


# --- reconstruction ---------------------------------------------------------------------------


def _run_result(run: SimulationRun) -> SimulationRunResult:
    meta = dict(run.params_snapshot.get("run_meta") or {})
    return SimulationRunResult.model_validate(
        {**meta, "months": run.trajectories["months"], "summary": run.kpis}
    )


def rebuild_engine_result(
    row: StressComparison, baseline: SimulationRun, stressed: SimulationRun
) -> StressTestResult:
    """The engine's ``StressTestResult``, rebuilt only from the three stored rows."""
    versions = dict(row.versions)
    return StressTestResult(
        scenario_name=row.scenario_name,
        horizon_months=stressed.horizon_months,
        baseline=_run_result(baseline),
        stressed=_run_result(stressed),
        kpi_impacts=row.kpi_deltas,
        breaches=row.breaches,
        waterfall=row.waterfall,
        below_bridge=row.below_bridge,
        interaction_residual=row.interaction_residual,
        dimension_deltas=row.dimension_deltas,
        dimension_deltas_note=row.dimension_deltas_note or {},
        stress_version=versions["stress_version"],
        scenario_version=versions["scenario_version"],
        twin_version=versions["twin_version"],
        registry_version=versions["registry_version"],
        validated_params_hash=versions["validated_params_hash"],
        result_hash=row.result_hash,
        causality_note=versions.get("causality_note", ""),
        advice_note=versions.get("advice_note", ""),
    )


def recomputed_hash(result: StressTestResult) -> str:
    """The engine's hash over a (rebuilt) result, for integrity checks."""
    return _hash_result(result.model_dump(mode="json", exclude={"result_hash"}))


def _trajectory(run: SimulationRun) -> list[dict[str, Any]]:
    points = []
    for month in run.trajectories["months"]:
        point: dict[str, Any] = {
            "period_index": month["period_index"],
            "period_end": month["period_end"],
        }
        point.update({api: month[src] for api, src in TRAJECTORY_FIELDS.items()})
        point.update(
            {api: (month.get(src) or {}).get("value") for api, src in RATIO_FIELDS.items()}
        )
        point["funding_gap"] = bool(month.get("funding_gap", False))
        points.append(point)
    return points


def build_response(
    row: StressComparison, baseline: SimulationRun, stressed: SimulationRun
) -> dict[str, Any]:
    """The API payload, built from the comparison row and its two runs only."""
    versions = dict(row.versions)
    return {
        "id": str(row.id),
        "analysis_id": str(row.analysis_id),
        "scenario_id": str(row.scenario_id),
        "scenario_name": row.scenario_name,
        "horizon_months": stressed.horizon_months,
        "policy": {
            "breach_policy_id": (row.policy_snapshot or {}).get("breach_policy_id"),
            "thresholds": (row.policy_snapshot or {}).get("thresholds"),
        },
        "baseline": {"trajectory": _trajectory(baseline), "kpis": dict(baseline.kpis)},
        "stressed": {"trajectory": _trajectory(stressed), "kpis": dict(stressed.kpis)},
        "kpi_comparison": list(row.kpi_deltas),
        "breaches": list(row.breaches),
        "waterfall": list(row.waterfall),
        "below_bridge": list(row.below_bridge),
        "interaction_residual": row.interaction_residual,
        "dimension_deltas": row.dimension_deltas,
        "dimension_deltas_note": row.dimension_deltas_note,
        "versions": {
            key: versions[key]
            for key in ("stress_version", "scenario_version", "twin_version", "registry_version")
        },
        "notes": {
            "causality": versions.get("causality_note", ""),
            "advice": versions.get("advice_note", ""),
        },
        "dataset_sha256": row.dataset_sha256,
        "result_hash": row.result_hash,
        "created_at": row.created_at,
    }
