"""Breach policies, simulation runs, stress comparisons; scenario origin; created_at (M8 P1)

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-01

New tables:

- ``breach_policies``    - user-owned, versioned stress thresholds (**extension**: not in
  database.md). ``previous_id`` is a plain version chain (no FK); deletes are soft
  (``deleted_at``).
- ``simulation_runs``    - database.md §3 columns (+ ``created_at``).
- ``stress_comparisons`` - database.md §3 columns plus documented extensions (policy link
  and threshold snapshot, below-EBITDA bridge, interaction residual, dimension-delta
  note, scenario name, dataset hash, versions, result hash, creator). The two run FKs
  use NO ACTION (checked at statement end), so an analysis cascade can remove the
  comparison and both runs in one statement.

Changes to existing tables:

- ``scenarios.origin`` (**extension**): ``'run'`` or ``'standalone'``, NOT NULL, default
  ``'run'``. Every existing row was written by the run path, so all get ``'run'``.
- ``created_at`` added to ``agent_runs``, ``guardrail_events``, ``risk_assessments`` and
  ``risk_factors`` (database.md §1 requires it on every table; migration 0003 omitted it).
  Existing rows are backfilled from the closest real timestamp, then the column is made
  NOT NULL with ``DEFAULT CURRENT_TIMESTAMP``:
  ``agent_runs`` <- ``started_at``; ``guardrail_events`` <- parent ``agent_runs.started_at``;
  ``risk_assessments``/``risk_factors`` <- parent ``analyses.finished_at``, else
  ``analyses.created_at``; ``CURRENT_TIMESTAMP`` only when no source exists.

SQLite cannot add a NOT NULL column with a non-constant default, so each column is added
nullable, backfilled with plain SQL (offline-renderable), then altered in batch mode
(SQLite copies the table; PostgreSQL issues ALTER COLUMN). Downgrade removes the new
tables and columns; it loses only data written through the M8 P1 API.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from backend.database.models import NAMING_CONVENTION

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONType = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
NOW = sa.text("CURRENT_TIMESTAMP")

#: (table, backfill expression for existing rows)
CREATED_AT_BACKFILL: tuple[tuple[str, str], ...] = (
    ("agent_runs", "COALESCE(started_at, CURRENT_TIMESTAMP)"),
    (
        "guardrail_events",
        "COALESCE((SELECT agent_runs.started_at FROM agent_runs "
        "WHERE agent_runs.id = guardrail_events.agent_run_id), CURRENT_TIMESTAMP)",
    ),
    (
        "risk_assessments",
        "COALESCE((SELECT COALESCE(analyses.finished_at, analyses.created_at) FROM analyses "
        "WHERE analyses.id = risk_assessments.analysis_id), CURRENT_TIMESTAMP)",
    ),
    (
        "risk_factors",
        "COALESCE((SELECT COALESCE(analyses.finished_at, analyses.created_at) FROM analyses "
        "WHERE analyses.id = risk_factors.analysis_id), CURRENT_TIMESTAMP)",
    ),
)


def _created_at() -> sa.Column[sa.DateTime]:
    return sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW)


def upgrade() -> None:
    # --- created_at on the four Phase E tables: add nullable, backfill, enforce ---------
    for table, expression in CREATED_AT_BACKFILL:
        with op.batch_alter_table(table, naming_convention=NAMING_CONVENTION) as batch_op:
            batch_op.add_column(
                sa.Column("created_at", sa.DateTime(timezone=True), nullable=True)
            )
        op.execute(f"UPDATE {table} SET created_at = {expression} WHERE created_at IS NULL")
        with op.batch_alter_table(table, naming_convention=NAMING_CONVENTION) as batch_op:
            batch_op.alter_column(
                "created_at",
                existing_type=sa.DateTime(timezone=True),
                nullable=False,
                server_default=NOW,
            )

    # --- scenarios.origin ----------------------------------------------------------------
    with op.batch_alter_table("scenarios", naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.add_column(
            sa.Column("origin", sa.Text(), nullable=False, server_default=sa.text("'run'"))
        )
        batch_op.create_check_constraint("origin", "origin IN ('run', 'standalone')")

    # --- new tables ------------------------------------------------------------------------
    op.create_table(
        "breach_policies",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("runway_months", sa.Double(), nullable=True),
        sa.Column("dscr", sa.Double(), nullable=True),
        sa.Column("interest_coverage", sa.Double(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("previous_id", sa.Uuid(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        _created_at(),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name="fk_breach_policies_created_by_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_breach_policies"),
    )
    op.create_index("ix_breach_policies_created_by", "breach_policies", ["created_by"])

    op.create_table(
        "simulation_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("analysis_id", sa.Uuid(), nullable=True),
        sa.Column("scenario_id", sa.Uuid(), nullable=True),
        sa.Column("is_baseline", sa.Boolean(), nullable=False),
        sa.Column("horizon_months", sa.Integer(), nullable=False),
        sa.Column("trajectories", JSONType, nullable=False),
        sa.Column("kpis", JSONType, nullable=False),
        sa.Column("params_snapshot", JSONType, nullable=False),
        _created_at(),
        sa.ForeignKeyConstraint(
            ["analysis_id"],
            ["analyses.id"],
            name="fk_simulation_runs_analysis_id_analyses",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["scenario_id"],
            ["scenarios.id"],
            name="fk_simulation_runs_scenario_id_scenarios",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_simulation_runs"),
    )
    op.create_index("ix_simulation_runs_analysis_id", "simulation_runs", ["analysis_id"])
    op.create_index("ix_simulation_runs_scenario_id", "simulation_runs", ["scenario_id"])

    op.create_table(
        "stress_comparisons",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("analysis_id", sa.Uuid(), nullable=False),
        sa.Column("scenario_id", sa.Uuid(), nullable=False),
        sa.Column("baseline_run_id", sa.Uuid(), nullable=False),
        sa.Column("stressed_run_id", sa.Uuid(), nullable=False),
        sa.Column("kpi_deltas", JSONType, nullable=False),
        sa.Column("breaches", JSONType, nullable=False),
        sa.Column("waterfall", JSONType, nullable=False),
        sa.Column("dimension_deltas", JSONType, nullable=True),
        sa.Column("breach_policy_id", sa.Uuid(), nullable=True),
        sa.Column("policy_snapshot", JSONType, nullable=False),
        sa.Column("below_bridge", JSONType, nullable=False),
        sa.Column("interaction_residual", sa.Double(), nullable=False),
        sa.Column("dimension_deltas_note", JSONType, nullable=True),
        sa.Column("scenario_name", sa.Text(), nullable=False),
        sa.Column("dataset_sha256", sa.Text(), nullable=False),
        sa.Column("versions", JSONType, nullable=False),
        sa.Column("result_hash", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        _created_at(),
        sa.ForeignKeyConstraint(
            ["analysis_id"],
            ["analyses.id"],
            name="fk_stress_comparisons_analysis_id_analyses",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["scenario_id"],
            ["scenarios.id"],
            name="fk_stress_comparisons_scenario_id_scenarios",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["baseline_run_id"],
            ["simulation_runs.id"],
            name="fk_stress_comparisons_baseline_run_id_simulation_runs",
            ondelete="NO ACTION",
        ),
        sa.ForeignKeyConstraint(
            ["stressed_run_id"],
            ["simulation_runs.id"],
            name="fk_stress_comparisons_stressed_run_id_simulation_runs",
            ondelete="NO ACTION",
        ),
        sa.ForeignKeyConstraint(
            ["breach_policy_id"],
            ["breach_policies.id"],
            name="fk_stress_comparisons_breach_policy_id_breach_policies",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name="fk_stress_comparisons_created_by_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_stress_comparisons"),
    )
    for column in (
        "analysis_id",
        "scenario_id",
        "baseline_run_id",
        "stressed_run_id",
        "breach_policy_id",
        "created_by",
    ):
        op.create_index(f"ix_stress_comparisons_{column}", "stress_comparisons", [column])


def downgrade() -> None:
    for column in (
        "created_by",
        "breach_policy_id",
        "stressed_run_id",
        "baseline_run_id",
        "scenario_id",
        "analysis_id",
    ):
        op.drop_index(f"ix_stress_comparisons_{column}", table_name="stress_comparisons")
    op.drop_table("stress_comparisons")
    op.drop_index("ix_simulation_runs_scenario_id", table_name="simulation_runs")
    op.drop_index("ix_simulation_runs_analysis_id", table_name="simulation_runs")
    op.drop_table("simulation_runs")
    op.drop_index("ix_breach_policies_created_by", table_name="breach_policies")
    op.drop_table("breach_policies")

    with op.batch_alter_table("scenarios", naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.drop_constraint("origin", type_="check")
        batch_op.drop_column("origin")

    for table, _ in reversed(CREATED_AT_BACKFILL):
        with op.batch_alter_table(table, naming_convention=NAMING_CONVENTION) as batch_op:
            batch_op.drop_column("created_at")
