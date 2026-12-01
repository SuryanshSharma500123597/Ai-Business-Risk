"""Run instrumentation (agent_steps, llm_calls) and the explanations table (M8 P1 step 6)

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-01

New tables only; existing tables and rows are untouched, so the downgrade (drop the
three tables) loses only data written by instrumented runs.

- ``agent_steps``  - database.md §4 columns + ``created_at``. Extension:
  ``(agent_run_id, seq)`` is a UNIQUE index (database.md asks for an index); ``status``
  is limited to ``ok``/``error``/``interrupted``.
- ``llm_calls``    - database.md §4 columns + ``created_at``. Extensions: ``status``
  (``ok``/``error``) and ``error_type`` (exception class name only);
  ``(agent_run_id, seq)`` UNIQUE. Prompts/responses are stored only as SHA-256 hashes.
- ``explanations`` - database.md §3 columns + ``created_at``; persistence foundation
  for the explanations API (step 7).

All three FKs cascade on delete, like ``guardrail_events`` (0003) and the 0004 tables.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONType = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
BigIntPK = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
NOW = sa.text("CURRENT_TIMESTAMP")


def _created_at() -> sa.Column[sa.DateTime]:
    return sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW)


def _run_fk(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["agent_run_id"],
        ["agent_runs.id"],
        name=f"fk_{table}_agent_run_id_agent_runs",
        ondelete="CASCADE",
    )


def upgrade() -> None:
    op.create_table(
        "agent_steps",
        sa.Column("id", BigIntPK, nullable=False),
        sa.Column("agent_run_id", sa.Uuid(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("node", sa.Text(), nullable=False),
        sa.Column("agent", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("input_summary", JSONType, nullable=True),
        sa.Column("output_summary", JSONType, nullable=True),
        sa.Column("tool_calls", JSONType, nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("error", JSONType, nullable=True),
        _created_at(),
        sa.CheckConstraint(
            "status IN ('ok', 'error', 'interrupted')", name="ck_agent_steps_status"
        ),
        _run_fk("agent_steps"),
        sa.PrimaryKeyConstraint("id", name="pk_agent_steps"),
    )
    op.create_index(
        "ix_agent_steps_agent_run_id_seq", "agent_steps", ["agent_run_id", "seq"], unique=True
    )

    op.create_table(
        "llm_calls",
        sa.Column("id", BigIntPK, nullable=False),
        sa.Column("agent_run_id", sa.Uuid(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=True),
        sa.Column("model", sa.Text(), nullable=True),
        sa.Column("purpose", sa.Text(), nullable=True),
        sa.Column("prompt_sha", sa.Text(), nullable=False),
        sa.Column("response_sha", sa.Text(), nullable=True),
        sa.Column("tokens_in", sa.Integer(), nullable=True),
        sa.Column("tokens_out", sa.Integer(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("cost_estimate", sa.Numeric(10, 6), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("error_type", sa.Text(), nullable=True),
        _created_at(),
        sa.CheckConstraint("status IN ('ok', 'error')", name="ck_llm_calls_status"),
        _run_fk("llm_calls"),
        sa.PrimaryKeyConstraint("id", name="pk_llm_calls"),
    )
    op.create_index(
        "ix_llm_calls_agent_run_id_seq", "llm_calls", ["agent_run_id", "seq"], unique=True
    )

    op.create_table(
        "explanations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("analysis_id", sa.Uuid(), nullable=False),
        sa.Column("layer", sa.Text(), nullable=False),
        sa.Column("payload", JSONType, nullable=False),
        sa.Column("caveats", JSONType, nullable=False),
        _created_at(),
        sa.CheckConstraint(
            "layer IN ('deterministic', 'shap', 'counterfactual', 'narrative')",
            name="ck_explanations_layer",
        ),
        sa.ForeignKeyConstraint(
            ["analysis_id"],
            ["analyses.id"],
            name="fk_explanations_analysis_id_analyses",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_explanations"),
    )
    op.create_index(
        "ix_explanations_analysis_id_layer", "explanations", ["analysis_id", "layer"]
    )


def downgrade() -> None:
    op.drop_index("ix_explanations_analysis_id_layer", table_name="explanations")
    op.drop_table("explanations")
    op.drop_index("ix_llm_calls_agent_run_id_seq", table_name="llm_calls")
    op.drop_table("llm_calls")
    op.drop_index("ix_agent_steps_agent_run_id_seq", table_name="agent_steps")
    op.drop_table("agent_steps")
