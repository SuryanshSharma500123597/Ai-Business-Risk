"""Breach-policy service (M8 P1; user-owned, versioned, soft-deleted).

- A policy is owned by its creator; any other user's policy is reported as 404.
- ``PUT`` never edits a row: it writes a new version whose ``previous_id`` is the
  old row. Only the **latest** version (not superseded, not deleted) can be
  versioned or deleted; doing either to an older version is a 409.
- ``DELETE`` sets ``deleted_at`` on the latest version: the policy disappears
  from listings and can no longer be used, while every stress test keeps its own
  copy of the thresholds it applied (``stress_comparisons.policy_snapshot``).
- Listings show latest versions only; ``GET /{id}`` also returns older versions
  (``is_latest: false``) so history can be inspected.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session, aliased

from backend.app.services.audit import record_audit
from backend.core.errors import AppError, ErrorCode
from backend.database.models import BreachPolicy as BreachPolicyRow
from backend.simulation.stress import BreachPolicy

THRESHOLD_FIELDS = ("runway_months", "dscr", "interest_coverage")


def resolved_thresholds(row: BreachPolicyRow | None) -> dict[str, float]:
    """The thresholds the stress engine applies for ``row`` (``None``: frozen defaults)."""
    policy = (
        BreachPolicy(**{field: getattr(row, field) for field in THRESHOLD_FIELDS})
        if row is not None
        else BreachPolicy()
    )
    return policy.resolved()


def engine_policy(row: BreachPolicyRow) -> BreachPolicy:
    """The engine ``BreachPolicy`` for a stored policy row."""
    return BreachPolicy(**{field: getattr(row, field) for field in THRESHOLD_FIELDS})


class BreachPolicyService:
    def __init__(self, session: Session) -> None:
        self.session = session

    # lookups ------------------------------------------------------------------------------

    def _superseded(self, row: BreachPolicyRow) -> bool:
        # Any newer version supersedes this one, even a deleted one: deleting the
        # latest version deletes the policy; it must not resurrect an older version.
        newer = aliased(BreachPolicyRow)
        return bool(self.session.scalar(select(exists().where(newer.previous_id == row.id))))

    def is_latest(self, row: BreachPolicyRow) -> bool:
        return row.deleted_at is None and not self._superseded(row)

    def owned(self, policy_id: str, user_id: UUID) -> BreachPolicyRow:
        """A non-deleted version owned by ``user_id`` (any version), else 404."""
        try:
            row = self.session.get(BreachPolicyRow, UUID(policy_id))
        except (ValueError, AttributeError):
            row = None
        if row is None or row.created_by != user_id or row.deleted_at is not None:
            raise AppError(ErrorCode.NOT_FOUND, "breach policy not found")
        return row

    def usable(self, policy_id: str, user_id: UUID) -> BreachPolicyRow:
        """The latest version owned by ``user_id`` (for applying it), else 404/409."""
        row = self.owned(policy_id, user_id)
        if self._superseded(row):
            raise AppError(
                ErrorCode.RUN_STATE_INVALID,
                "this breach policy has a newer version; use the latest one",
                {"policy_id": policy_id},
            )
        return row

    def list_latest(
        self, user_id: UUID, *, limit: int, offset: int
    ) -> tuple[int, list[BreachPolicyRow]]:
        newer = aliased(BreachPolicyRow)
        superseded = exists().where(newer.previous_id == BreachPolicyRow.id)
        conditions = (
            BreachPolicyRow.created_by == user_id,
            BreachPolicyRow.deleted_at.is_(None),
            ~superseded,
        )
        total = self.session.scalar(
            select(func.count()).select_from(BreachPolicyRow).where(*conditions)
        )
        rows = self.session.scalars(
            select(BreachPolicyRow)
            .where(*conditions)
            .order_by(BreachPolicyRow.created_at.desc(), BreachPolicyRow.id)
            .limit(limit)
            .offset(offset)
        ).all()
        return int(total or 0), list(rows)

    # mutations ------------------------------------------------------------------------------

    def create(self, payload: Any, user_id: UUID) -> BreachPolicyRow:
        row = self._new_row(payload, user_id, previous_id=None)
        record_audit(
            self.session,
            actor=str(user_id),
            action="breach_policy.create",
            object_type="breach_policy",
            object_id=str(row.id),
            payload={"name": row.name},
        )
        self.session.commit()
        return row

    def version(self, policy_id: str, payload: Any, user_id: UUID) -> BreachPolicyRow:
        current = self.usable(policy_id, user_id)
        row = self._new_row(payload, user_id, previous_id=current.id)
        record_audit(
            self.session,
            actor=str(user_id),
            action="breach_policy.version",
            object_type="breach_policy",
            object_id=str(row.id),
            payload={"previous_id": str(current.id), "name": row.name},
        )
        self.session.commit()
        return row

    def delete(self, policy_id: str, user_id: UUID) -> None:
        current = self.usable(policy_id, user_id)
        current.deleted_at = datetime.now(UTC)
        record_audit(
            self.session,
            actor=str(user_id),
            action="breach_policy.delete",
            object_type="breach_policy",
            object_id=str(current.id),
        )
        self.session.commit()

    def _new_row(self, payload: Any, user_id: UUID, previous_id: UUID | None) -> BreachPolicyRow:
        row = BreachPolicyRow(
            name=payload.name,
            runway_months=payload.runway_months,
            dscr=payload.dscr,
            interest_coverage=payload.interest_coverage,
            created_by=user_id,
            previous_id=previous_id,
        )
        resolved_thresholds(row)  # engine-side validation (finite numbers)
        self.session.add(row)
        self.session.flush()
        return row
