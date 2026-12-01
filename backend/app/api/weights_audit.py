"""Aggregation weights and audit routes (Phase E3, api.md §2 "Weights, audit, health").

- GET  /api/v1/weights          weight sets visible to the user ({total, items})
- POST /api/v1/weights          create a weight set ({name, weights}; 7 dimensions, Σ=1)
- PUT  /api/v1/weights/{id}     new version row (the old row is kept for past analyses)
- GET  /api/v1/audit            audit entries (?object_type=&object_id=&limit=&offset=)

Visibility: a user sees and may use their own weight sets plus shared defaults
(``is_default`` or no creator); only the creator or an admin may version a set.
Audit: admins see every entry; analysts see only entries they caused.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from backend.app.api.deps import get_current_user
from backend.app.services.analyses import record_audit
from backend.app.timestamps import iso_utc
from backend.core.errors import AppError, ErrorCode
from backend.database.models import AggregationWeights, AuditLog, User
from backend.database.session import get_db
from backend.risk_engine.registry import DEFAULT_DIMENSION_WEIGHTS

weights_router = APIRouter(tags=["weights"])
audit_router = APIRouter(tags=["audit"])

DIMENSIONS = frozenset(DEFAULT_DIMENSION_WEIGHTS)
SUM_TOLERANCE = 1e-6


class WeightsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    weights: dict[str, float]

    @field_validator("weights")
    @classmethod
    def _seven_dimensions_summing_to_one(cls, value: dict[str, float]) -> dict[str, float]:
        if set(value) != DIMENSIONS:
            raise ValueError(f"weights must have exactly the 7 dimensions {sorted(DIMENSIONS)}")
        if any(not 0.0 <= w <= 1.0 for w in value.values()):
            raise ValueError("each weight must be between 0 and 1")
        if abs(sum(value.values()) - 1.0) > SUM_TOLERANCE:
            raise ValueError("weights must sum to 1")
        return value


class WeightsOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    weights: dict[str, float]
    is_default: bool
    created_by: str | None
    created_at: str


class WeightsList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total: int
    items: list[WeightsOut]


class AuditEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    ts: str
    actor: str | None
    action: str
    object_type: str | None
    object_id: str | None
    payload: dict[str, Any] | None


class AuditList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total: int
    items: list[AuditEntry]


def visible_weights_clause(user_id: UUID) -> Any:
    """Weight sets a user may see and use: their own, or shared defaults."""
    return or_(
        AggregationWeights.created_by == user_id,
        AggregationWeights.created_by.is_(None),
        AggregationWeights.is_default.is_(True),
    )


def _out(row: AggregationWeights) -> WeightsOut:
    return WeightsOut(
        id=str(row.id),
        name=row.name,
        weights={k: float(v) for k, v in row.weights.items()},
        is_default=row.is_default,
        created_by=str(row.created_by) if row.created_by is not None else None,
        created_at=iso_utc(row.created_at),
    )


@weights_router.get("", response_model=WeightsList)
def list_weights(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> WeightsList:
    clause = visible_weights_clause(current_user.id)
    total = session.scalar(select(func.count()).select_from(AggregationWeights).where(clause))
    rows = session.scalars(
        select(AggregationWeights)
        .where(clause)
        .order_by(AggregationWeights.created_at.desc(), AggregationWeights.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return WeightsList(total=int(total or 0), items=[_out(r) for r in rows])


@weights_router.post("", response_model=WeightsOut, status_code=status.HTTP_201_CREATED)
def create_weights(
    payload: WeightsIn,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> WeightsOut:
    row = AggregationWeights(
        name=payload.name, weights=payload.weights, is_default=False, created_by=current_user.id
    )
    session.add(row)
    session.flush()
    record_audit(
        session,
        actor=str(current_user.id),
        action="weights.create",
        object_type="weights",
        object_id=str(row.id),
        payload={"name": payload.name},
    )
    session.commit()
    return _out(row)


@weights_router.put("/{weights_id}", response_model=WeightsOut, status_code=status.HTTP_201_CREATED)
def version_weights(
    weights_id: str,
    payload: WeightsIn,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> WeightsOut:
    try:
        existing = session.get(AggregationWeights, UUID(weights_id))
    except ValueError:
        existing = None
    visible = existing is not None and (
        existing.created_by in (None, current_user.id) or existing.is_default
    )
    if existing is None or not visible:
        raise AppError(ErrorCode.NOT_FOUND, "weights not found")
    if existing.created_by != current_user.id and current_user.role != "admin":
        raise AppError(
            ErrorCode.FORBIDDEN, "only the creator or an admin can version these weights"
        )
    row = AggregationWeights(
        name=payload.name, weights=payload.weights, is_default=False, created_by=current_user.id
    )
    session.add(row)
    session.flush()
    record_audit(
        session,
        actor=str(current_user.id),
        action="weights.version",
        object_type="weights",
        object_id=str(row.id),
        payload={"previous_id": str(existing.id), "name": payload.name},
    )
    session.commit()
    return _out(row)


@audit_router.get("", response_model=AuditList)
def list_audit(
    object_type: str | None = Query(default=None, max_length=64),
    object_id: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> AuditList:
    conditions = []
    if current_user.role != "admin":
        conditions.append(AuditLog.actor == str(current_user.id))
    if object_type is not None:
        conditions.append(AuditLog.object_type == object_type)
    if object_id is not None:
        conditions.append(AuditLog.object_id == object_id)
    total = session.scalar(select(func.count()).select_from(AuditLog).where(*conditions))
    rows = session.scalars(
        select(AuditLog)
        .where(*conditions)
        .order_by(AuditLog.ts.desc(), AuditLog.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return AuditList(
        total=int(total or 0),
        items=[
            AuditEntry(
                id=r.id,
                ts=iso_utc(r.ts),
                actor=r.actor,
                action=r.action,
                object_type=r.object_type,
                object_id=r.object_id,
                payload=r.payload,
            )
            for r in rows
        ],
    )
