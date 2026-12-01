"""Add user ownership to companies

Revision ID: 0002
Revises: 0001
Create Date: 2026-01-21

This migration adds the ``user_id`` foreign key to the ``companies`` table so
that users can own and manage their own companies. This is required for the
M8 authentication and authorization layer.

Populated databases are supported: existing companies are backfilled to a
non-login legacy owner user before NOT NULL is applied. The migration is
reversible, but the downgrade is LOSSY: it drops ``user_id``, so company ownership is
discarded, and re-upgrading assigns every company to the legacy owner. Back up the
database before downgrading. Batch mode is used so both PostgreSQL and SQLite test
databases support constraint and nullability changes cleanly.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from backend.database.models import NAMING_CONVENTION

# Revision identifiers
revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Pre-0002 companies had no owner. When such rows exist they are assigned to a
# dedicated, non-login placeholder user so the NOT NULL constraint can be applied
# without losing data. An admin can reassign them afterwards. The placeholder is
# created only when there is something to backfill, and is left in place on downgrade
# (it is just a user row; deleting it could cascade-delete re-owned companies later).
LEGACY_OWNER_EMAIL = "legacy-owner@abr.invalid"
UNUSABLE_PASSWORD_HASH = "!unusable"  # never matches verify_password's "sha256:salt:digest"


def _backfill_company_owner() -> None:
    """Assign owner-less companies to the legacy owner, using only conditional SQL.

    Nothing is read into Python, so the same statements run online on SQLite/PostgreSQL and
    render correctly in ``alembic upgrade --sql`` (offline) mode. The legacy owner row is
    inserted only if some company still has no owner and the row does not already exist.
    """
    companies = sa.table("companies", sa.column("user_id", sa.Uuid()))
    users = sa.table(
        "users",
        sa.column("id", sa.Uuid()),
        sa.column("email", sa.Text()),
        sa.column("password_hash", sa.Text()),
        sa.column("role", sa.Text()),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    has_orphans = sa.exists(sa.select(companies.c.user_id).where(companies.c.user_id.is_(None)))
    legacy_owner = sa.select(users.c.id).where(users.c.email == LEGACY_OWNER_EMAIL)
    op.execute(
        sa.insert(users).from_select(
            ["id", "email", "password_hash", "role", "created_at", "updated_at"],
            sa.select(
                sa.cast(sa.literal(uuid.uuid4(), type_=sa.Uuid()), sa.Uuid()),
                sa.literal(LEGACY_OWNER_EMAIL),
                sa.literal(UNUSABLE_PASSWORD_HASH),
                sa.literal("analyst"),
                sa.func.current_timestamp(),
                sa.func.current_timestamp(),
            ).where(has_orphans, ~sa.exists(legacy_owner)),
        )
    )
    op.execute(
        sa.update(companies)
        .where(companies.c.user_id.is_(None))
        .values(user_id=legacy_owner.scalar_subquery())
    )


def upgrade() -> None:
    with op.batch_alter_table("companies", naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.add_column(sa.Column("user_id", sa.Uuid(), nullable=True))
        batch_op.create_foreign_key(
            "fk_companies_user_id_users",
            "users",
            ["user_id"],
            ["id"],
            ondelete="CASCADE",
        )
    _backfill_company_owner()
    with op.batch_alter_table("companies", naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.alter_column("user_id", existing_type=sa.Uuid(), nullable=False)


def downgrade() -> None:
    with op.batch_alter_table("companies", naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.drop_constraint("fk_companies_user_id_users", type_="foreignkey")
        batch_op.drop_column("user_id")
