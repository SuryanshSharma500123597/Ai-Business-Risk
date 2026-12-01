"""Breach-policy routes (M8 P1; extension: api.md has no breach-policy contract).

- GET    /api/v1/breach-policies          the user's current policies ({total, items})
- POST   /api/v1/breach-policies          create (201)
- GET    /api/v1/breach-policies/{id}     any non-deleted version the user owns
- PUT    /api/v1/breach-policies/{id}     new version of the latest version (201)
- DELETE /api/v1/breach-policies/{id}     soft-delete the latest version (204)

Another user's policy, or a deleted one, is reported as 404. Versioning or deleting
an older (superseded) version is 409 ``RUN_STATE_INVALID``. Past stress tests keep
their own copy of the thresholds they applied, so neither action changes history.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend.app.api.deps import get_current_user
from backend.app.schemas.breach_policies import (
    BreachPolicyIn,
    BreachPolicyList,
    BreachPolicyOut,
    ResolvedThresholds,
)
from backend.app.services.breach_policies import BreachPolicyService, resolved_thresholds
from backend.app.timestamps import iso_utc
from backend.database.models import BreachPolicy as BreachPolicyRow
from backend.database.models import User
from backend.database.session import get_db

router = APIRouter(tags=["breach-policies"])


def get_service(session: Session = Depends(get_db)) -> BreachPolicyService:
    return BreachPolicyService(session)


def _out(service: BreachPolicyService, row: BreachPolicyRow) -> BreachPolicyOut:
    return BreachPolicyOut(
        id=str(row.id),
        name=row.name,
        runway_months=row.runway_months,
        dscr=row.dscr,
        interest_coverage=row.interest_coverage,
        resolved=ResolvedThresholds(**resolved_thresholds(row)),
        previous_id=str(row.previous_id) if row.previous_id is not None else None,
        is_latest=service.is_latest(row),
        created_at=iso_utc(row.created_at),
    )


@router.get("", response_model=BreachPolicyList)
def list_policies(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    service: BreachPolicyService = Depends(get_service),
) -> BreachPolicyList:
    total, rows = service.list_latest(current_user.id, limit=limit, offset=offset)
    return BreachPolicyList(total=total, items=[_out(service, r) for r in rows])


@router.post("", response_model=BreachPolicyOut, status_code=status.HTTP_201_CREATED)
def create_policy(
    payload: BreachPolicyIn,
    current_user: User = Depends(get_current_user),
    service: BreachPolicyService = Depends(get_service),
) -> BreachPolicyOut:
    return _out(service, service.create(payload, current_user.id))


@router.get("/{policy_id}", response_model=BreachPolicyOut)
def get_policy(
    policy_id: str,
    current_user: User = Depends(get_current_user),
    service: BreachPolicyService = Depends(get_service),
) -> BreachPolicyOut:
    return _out(service, service.owned(policy_id, current_user.id))


@router.put("/{policy_id}", response_model=BreachPolicyOut, status_code=status.HTTP_201_CREATED)
def version_policy(
    policy_id: str,
    payload: BreachPolicyIn,
    current_user: User = Depends(get_current_user),
    service: BreachPolicyService = Depends(get_service),
) -> BreachPolicyOut:
    return _out(service, service.version(policy_id, payload, current_user.id))


@router.delete("/{policy_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_policy(
    policy_id: str,
    current_user: User = Depends(get_current_user),
    service: BreachPolicyService = Depends(get_service),
) -> None:
    service.delete(policy_id, current_user.id)
