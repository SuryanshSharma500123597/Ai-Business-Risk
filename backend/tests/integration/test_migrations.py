"""Migration tests: upgrade/downgrade roundtrip and schema/model agreement."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path

import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

from backend.app.security import verify_password
from backend.database.models import Base

REPO_ROOT = Path(__file__).resolve().parents[3]


def _alembic_config(db_url: str) -> Config:
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


def test_upgrade_downgrade_and_schema_match(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'migration_check.db'}"
    cfg = _alembic_config(db_url)

    # --- upgrade head ---
    command.upgrade(cfg, "head")
    engine = create_engine(db_url)
    try:
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        expected = set(Base.metadata.tables) | {"alembic_version"}
        assert tables == expected, f"missing={expected - tables}, extra={tables - expected}"

        for table_name, table in Base.metadata.tables.items():
            migrated = {col["name"] for col in inspector.get_columns(table_name)}
            modeled = set(table.columns.keys())
            assert migrated == modeled, (
                f"{table_name}: missing={modeled - migrated}, extra={migrated - modeled}"
            )
    finally:
        engine.dispose()

    # --- downgrade base empties the schema (alembic keeps its version table) ---
    command.downgrade(cfg, "base")
    engine = create_engine(db_url)
    try:
        assert set(inspect(engine).get_table_names()) == {"alembic_version"}
    finally:
        engine.dispose()

    # --- re-upgrade is idempotent from scratch ---
    command.upgrade(cfg, "head")


def _insert_pre_0002_companies(db_url: str, count: int) -> list[uuid.UUID]:
    """Insert owner-less companies into a database that is at revision 0001."""
    companies = sa.table(
        "companies",
        sa.column("id", sa.Uuid()),
        sa.column("name", sa.Text()),
        sa.column("sector", sa.Text()),
        sa.column("currency", sa.Text()),
        sa.column("data_origin", sa.Text()),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    ids = [uuid.uuid4() for _ in range(count)]
    now = datetime.now(UTC)
    engine = create_engine(db_url)
    try:
        with engine.begin() as conn:
            for i, company_id in enumerate(ids):
                conn.execute(
                    sa.insert(companies).values(
                        id=company_id,
                        name=f"Legacy Co {i}",
                        sector="manufacturing",
                        currency="INR",
                        data_origin="synthetic",
                        created_at=now,
                        updated_at=now,
                    )
                )
    finally:
        engine.dispose()
    return ids


def test_0002_backfills_populated_database(tmp_path: Path) -> None:
    """Existing companies survive 0002: they are assigned to a non-login legacy owner."""
    db_url = f"sqlite:///{tmp_path / 'populated.db'}"
    cfg = _alembic_config(db_url)
    command.upgrade(cfg, "0001")
    company_ids = _insert_pre_0002_companies(db_url, 2)

    command.upgrade(cfg, "head")

    engine = create_engine(db_url)
    try:
        with engine.connect() as conn:
            owners = conn.execute(sa.text("SELECT id FROM users WHERE email = :e"),
                                  {"e": "legacy-owner@abr.invalid"}).all()
            assert len(owners) == 1
            rows = conn.execute(sa.text("SELECT id, user_id FROM companies")).all()
            assert len(rows) == 2
            assert {r[1] for r in rows} == {owners[0][0]}
            hashed = conn.execute(
                sa.text("SELECT password_hash FROM users WHERE email = :e"),
                {"e": "legacy-owner@abr.invalid"},
            ).scalar_one()
            assert verify_password("anything", hashed) is False
        columns = {c["name"]: c for c in inspect(engine).get_columns("companies")}
        assert columns["user_id"]["nullable"] is False
        assert len(company_ids) == 2
    finally:
        engine.dispose()

    # Downgrade keeps the company rows; re-upgrade is clean and reuses the legacy owner.
    command.downgrade(cfg, "0001")
    engine = create_engine(db_url)
    try:
        with engine.connect() as conn:
            assert conn.execute(sa.text("SELECT COUNT(*) FROM companies")).scalar_one() == 2
        assert "user_id" not in {c["name"] for c in inspect(engine).get_columns("companies")}
    finally:
        engine.dispose()
    command.upgrade(cfg, "head")
    engine = create_engine(db_url)
    try:
        with engine.connect() as conn:
            assert conn.execute(sa.text("SELECT COUNT(*) FROM users")).scalar_one() == 1
            assert conn.execute(
                sa.text("SELECT COUNT(*) FROM companies WHERE user_id IS NULL")
            ).scalar_one() == 0
    finally:
        engine.dispose()


def test_0002_empty_database_creates_no_legacy_owner(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'empty.db'}"
    cfg = _alembic_config(db_url)
    command.upgrade(cfg, "head")
    engine = create_engine(db_url)
    try:
        with engine.connect() as conn:
            assert conn.execute(sa.text("SELECT COUNT(*) FROM users")).scalar_one() == 0
    finally:
        engine.dispose()
