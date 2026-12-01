"""API audit trail (``audit_log``, append-only; requirements.md FR9).

Every mutating API action records one row: who (``actor`` = user id), what
(``action``), on which object, plus a small, non-sensitive payload (never
passwords, tokens or financial values).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from backend.database.models import AuditLog


def record_audit(
    session: Session,
    *,
    actor: str | None,
    action: str,
    object_type: str,
    object_id: str,
    payload: dict[str, Any] | None = None,
) -> None:
    """Append one ``audit_log`` row (the caller commits)."""
    session.add(
        AuditLog(
            actor=actor,
            action=action,
            object_type=object_type,
            object_id=object_id,
            payload=payload,
        )
    )
