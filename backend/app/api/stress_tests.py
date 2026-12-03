"""Stress-test routes (M8 P1).

- POST /api/v1/analyses/{analysis_id}/stress-tests   run one stress test (200, synchronous)
- GET  /api/v1/analyses/{analysis_id}/stress-tests   the analysis's stored stress tests (summaries)
- GET  /api/v1/stress-tests/{stress_test_id}         read it back (rebuilt from stored rows)

The frozen api.md answers ``202 {stress_test_id}``; the run completes within the
request, so it returns 200 with the full result (approved deviation).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.app.api.deps import get_current_user
from backend.app.schemas.stress_tests import (
    StressTestCreate,
    StressTestList,
    StressTestOut,
    StressTestSummary,
)
from backend.app.services.analyses import AnalysisService
from backend.app.services.stress_tests import StressTestService, build_response
from backend.app.timestamps import iso_utc
from backend.database.models import StressComparison, User
from backend.database.session import get_db

analysis_stress_router = APIRouter(tags=["stress-tests"])
stress_router = APIRouter(tags=["stress-tests"])


def get_service(session: Session = Depends(get_db)) -> StressTestService:
    return StressTestService(session)


def _out(service: StressTestService, row: StressComparison) -> StressTestOut:
    baseline, stressed = service.runs(row)
    payload: dict[str, Any] = build_response(row, baseline, stressed)
    payload["created_at"] = iso_utc(payload["created_at"])
    return StressTestOut.model_validate(payload)


@analysis_stress_router.post("/{analysis_id}/stress-tests", response_model=StressTestOut)
def create_stress_test(
    analysis_id: str,
    payload: StressTestCreate,
    current_user: User = Depends(get_current_user),
    service: StressTestService = Depends(get_service),
) -> StressTestOut:
    analysis = AnalysisService(service.session).owned_analysis(analysis_id, current_user.id)
    row = service.create(analysis, payload.scenario_id, payload.breach_policy_id, current_user.id)
    return _out(service, row)


def _summary(row: StressComparison, horizon_months: int) -> StressTestSummary:
    breaches = [b for b in (row.breaches or []) if isinstance(b, dict)]
    return StressTestSummary(
        id=str(row.id),
        analysis_id=str(row.analysis_id),
        scenario_id=str(row.scenario_id),
        scenario_name=row.scenario_name,
        horizon_months=horizon_months,
        breach_policy_id=str(row.breach_policy_id) if row.breach_policy_id else None,
        breached_rules=[str(b.get("rule")) for b in breaches if b.get("status") == "breached"],
        rules_evaluated=len(breaches),
        result_hash=row.result_hash,
        created_at=iso_utc(row.created_at),
    )


@analysis_stress_router.get("/{analysis_id}/stress-tests", response_model=StressTestList)
def list_stress_tests(
    analysis_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    service: StressTestService = Depends(get_service),
) -> StressTestList:
    """The analysis's stored stress tests, newest first, without trajectories (read-only).

    The full result of one test is ``GET /stress-tests/{id}``.
    """
    analysis = AnalysisService(service.session).owned_analysis(analysis_id, current_user.id)
    total, rows = service.list_for_analysis(analysis, limit=limit, offset=offset)
    return StressTestList(total=total, items=[_summary(row, h) for row, h in rows])


@stress_router.get("/{stress_test_id}", response_model=StressTestOut)
def get_stress_test(
    stress_test_id: str,
    current_user: User = Depends(get_current_user),
    service: StressTestService = Depends(get_service),
) -> StressTestOut:
    return _out(service, service.owned(stress_test_id, current_user.id))
