"""Run progress journal: ``run_events`` (Stage 4C-1)

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-02

A new table only; existing tables and rows are untouched, so the downgrade (drop the table and
its two indexes) loses only progress history. Results, traces and analyses are unaffected.

- ``seq`` is per analysis (starts at 0); ``(analysis_id, seq)`` is UNIQUE.
- ``source_key`` is nullable and makes an emission idempotent; ``(analysis_id, source_key)`` is
  UNIQUE (NULLs are distinct on both PostgreSQL and SQLite, so unkeyed rows never collide).
  The terminal event always uses the key ``terminal``.
- ``type`` has no CHECK constraint on purpose: event types are validated in code so a new type
  never needs a migration.
- The FK cascades on delete, like the other analysis-owned tables.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONType = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
BigIntPK = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
NOW = sa.text("CURRENT_TIMESTAMP")


def upgrade() -> None:
    op.create_table(
        "run_events",
        sa.Column("id", BigIntPK, nullable=False),
        sa.Column("analysis_id", sa.Uuid(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("payload", JSONType, nullable=False),
        sa.Column("source_key", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["analysis_id"],
            ["analyses.id"],
            name="fk_run_events_analysis_id_analyses",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_run_events"),
    )
    op.create_index(
        "ix_run_events_analysis_id_seq", "run_events", ["analysis_id", "seq"], unique=True
    )
    op.create_index(
        "ix_run_events_analysis_id_source_key",
        "run_events",
        ["analysis_id", "source_key"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_run_events_analysis_id_source_key", table_name="run_events")
    op.drop_index("ix_run_events_analysis_id_seq", table_name="run_events")
    op.drop_table("run_events")
