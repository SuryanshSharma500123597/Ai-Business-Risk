"""Run snapshot, results, scenarios, guardrail events and audit log (Phase E)

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-01

Adds the tables the analysis API needs, with the frozen names and columns of
docs/01_architecture/database.md §3-§4:

- ``scenarios``        - a run's scenario (validated, or AI-translated awaiting confirmation);
- ``agent_runs``       - one graph execution, with the validated final ``RiskState`` snapshot;
- ``guardrail_events`` - the run's audit records (append-only);
- ``audit_log``        - API-level audit trail (append-only);
- ``risk_assessments`` - per-dimension scores of an analysis (with metric details);
- ``risk_factors``     - one row per scored metric of an analysis.

New tables only; existing tables and data are untouched, so the downgrade (drop
the six tables) loses only data written through the Phase E API.

Deviation: ``guardrail_events.action`` has no CHECK constraint (the graph's audit
vocabulary is wider than the frozen allow|clamp|degrade|block|human_review list).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONType = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
BigIntPK = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "scenarios",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("analysis_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("source_text", sa.Text(), nullable=True),
        sa.Column("params", JSONType, nullable=False),
        sa.Column("translation", JSONType, nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("clamped", JSONType, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("type IN ('preset', 'form', 'ai')", name="ck_scenarios_type"),
        sa.CheckConstraint(
            "status IN ('validated', 'awaiting_confirmation', 'cancelled')",
            name="ck_scenarios_status",
        ),
        sa.ForeignKeyConstraint(
            ["analysis_id"],
            ["analyses.id"],
            name="fk_scenarios_analysis_id_analyses",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_scenarios"),
    )
    op.create_index("ix_scenarios_analysis_id", "scenarios", ["analysis_id"], unique=False)

    op.create_table(
        "agent_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("analysis_id", sa.Uuid(), nullable=False),
        sa.Column("graph_version", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("final_state", JSONType, nullable=True),
        sa.Column("status", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["analysis_id"],
            ["analyses.id"],
            name="fk_agent_runs_analysis_id_analyses",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_agent_runs"),
    )
    op.create_index("ix_agent_runs_analysis_id", "agent_runs", ["analysis_id"], unique=False)

    op.create_table(
        "guardrail_events",
        sa.Column("id", BigIntPK, nullable=False),
        sa.Column("agent_run_id", sa.Uuid(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("rule", sa.Text(), nullable=False),
        sa.Column("severity", sa.Text(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("detail", JSONType, nullable=True),
        sa.CheckConstraint(
            "severity IN ('info', 'degrade', 'block')", name="ck_guardrail_events_severity"
        ),
        sa.ForeignKeyConstraint(
            ["agent_run_id"],
            ["agent_runs.id"],
            name="fk_guardrail_events_agent_run_id_agent_runs",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_guardrail_events"),
    )
    op.create_index(
        "ix_guardrail_events_agent_run_id_seq",
        "guardrail_events",
        ["agent_run_id", "seq"],
        unique=False,
    )

    op.create_table(
        "audit_log",
        sa.Column("id", BigIntPK, nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor", sa.Text(), nullable=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("object_type", sa.Text(), nullable=True),
        sa.Column("object_id", sa.Text(), nullable=True),
        sa.Column("payload", JSONType, nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_audit_log"),
    )
    op.create_index("ix_audit_log_ts", "audit_log", ["ts"], unique=False)

    op.create_table(
        "risk_assessments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("analysis_id", sa.Uuid(), nullable=False),
        sa.Column("dimension", sa.Text(), nullable=False),
        sa.Column("score", sa.Double(), nullable=False),
        sa.Column("metric_scores", JSONType, nullable=True),
        sa.Column("method_version", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["analysis_id"],
            ["analyses.id"],
            name="fk_risk_assessments_analysis_id_analyses",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_risk_assessments"),
        sa.UniqueConstraint(
            "analysis_id", "dimension", name="uq_risk_assessments_analysis_id"
        ),
    )

    op.create_table(
        "risk_factors",
        sa.Column("id", BigIntPK, nullable=False),
        sa.Column("analysis_id", sa.Uuid(), nullable=False),
        sa.Column("dimension", sa.Text(), nullable=False),
        sa.Column("factor", sa.Text(), nullable=False),
        sa.Column("value", sa.Double(), nullable=True),
        sa.Column("score", sa.Double(), nullable=True),
        sa.Column("severity", sa.Text(), nullable=True),
        sa.Column("explanation", sa.Text(), nullable=True),
        sa.Column("formula_id", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["analysis_id"],
            ["analyses.id"],
            name="fk_risk_factors_analysis_id_analyses",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_risk_factors"),
    )
    op.create_index("ix_risk_factors_analysis_id", "risk_factors", ["analysis_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_risk_factors_analysis_id", table_name="risk_factors")
    op.drop_table("risk_factors")
    op.drop_table("risk_assessments")
    op.drop_index("ix_audit_log_ts", table_name="audit_log")
    op.drop_table("audit_log")
    op.drop_index("ix_guardrail_events_agent_run_id_seq", table_name="guardrail_events")
    op.drop_table("guardrail_events")
    op.drop_index("ix_agent_runs_analysis_id", table_name="agent_runs")
    op.drop_table("agent_runs")
    op.drop_index("ix_scenarios_analysis_id", table_name="scenarios")
    op.drop_table("scenarios")
