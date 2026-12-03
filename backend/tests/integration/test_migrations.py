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


# --- 0004: created_at backfill, scenario origin, new tables ------------------------------------

_TS_ANALYSIS_CREATED = "2026-01-01 08:00:00.000000"
_TS_ANALYSIS_FINISHED = "2026-01-01 09:30:00.000000"
_TS_RUN_STARTED = "2026-01-01 09:00:00.000000"


def _populate_at_0003(db_url: str) -> dict[str, str]:
    """Rows written by the Phase E API before 0004 (raw SQL, timestamps as stored)."""
    ids = {k: uuid.uuid4().hex for k in ("user", "company", "analysis", "run", "run2", "scen")}
    created, finished, started = _TS_ANALYSIS_CREATED, _TS_ANALYSIS_FINISHED, _TS_RUN_STARTED
    statements = [
        "INSERT INTO users (id, email, password_hash, role, created_at, updated_at) VALUES "
        f"('{ids['user']}', 'm@example.com', '!unusable', 'analyst', '{created}', '{created}')",
        "INSERT INTO companies (id, name, sector, currency, data_origin, user_id, created_at, "
        f"updated_at) VALUES ('{ids['company']}', 'Co', 'retail', 'INR', 'manual', "
        f"'{ids['user']}', '{created}', '{created}')",
        "INSERT INTO analyses (id, company_id, status, config, created_at, updated_at, "
        f"finished_at) VALUES ('{ids['analysis']}', '{ids['company']}', 'completed', '{{}}', "
        f"'{created}', '{created}', '{finished}')",
        "INSERT INTO agent_runs (id, analysis_id, started_at, status) VALUES "
        f"('{ids['run']}', '{ids['analysis']}', '{started}', 'completed')",
        "INSERT INTO agent_runs (id, analysis_id, started_at, status) VALUES "
        f"('{ids['run2']}', '{ids['analysis']}', NULL, 'failed')",
        "INSERT INTO guardrail_events (agent_run_id, seq, rule, severity, action, detail) "
        f"VALUES ('{ids['run']}', 0, 'node_execution', 'info', 'executed', '\"x\"')",
        "INSERT INTO risk_assessments (id, analysis_id, dimension, score) VALUES "
        f"('{uuid.uuid4().hex}', '{ids['analysis']}', 'liquidity', 40.0)",
        "INSERT INTO risk_factors (analysis_id, dimension, factor, score) VALUES "
        f"('{ids['analysis']}', 'liquidity', 'Current ratio', 40.0)",
        "INSERT INTO scenarios (id, analysis_id, type, params, status, created_at, updated_at) "
        f"VALUES ('{ids['scen']}', '{ids['analysis']}', 'form', '{{}}', 'validated', "
        f"'{created}', '{created}')",
    ]
    engine = create_engine(db_url)
    try:
        with engine.begin() as conn:
            for statement in statements:
                conn.exec_driver_sql(statement)
    finally:
        engine.dispose()
    return ids


def _scalar(db_url: str, sql: str) -> object:
    engine = create_engine(db_url)
    try:
        with engine.connect() as conn:
            return conn.exec_driver_sql(sql).scalar()
    finally:
        engine.dispose()


def test_0004_backfills_created_at_and_origin_on_populated_database(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'm0004.db'}"
    cfg = _alembic_config(db_url)
    command.upgrade(cfg, "0003")
    ids = _populate_at_0003(db_url)
    command.upgrade(cfg, "head")

    run = _scalar(db_url, f"SELECT created_at FROM agent_runs WHERE id = '{ids['run']}'")
    assert run == _TS_RUN_STARTED  # from started_at
    run2 = _scalar(db_url, f"SELECT created_at FROM agent_runs WHERE id = '{ids['run2']}'")
    assert run2 is not None  # no started_at: CURRENT_TIMESTAMP
    assert _scalar(db_url, "SELECT created_at FROM guardrail_events") == _TS_RUN_STARTED
    assert _scalar(db_url, "SELECT created_at FROM risk_assessments") == _TS_ANALYSIS_FINISHED
    assert _scalar(db_url, "SELECT created_at FROM risk_factors") == _TS_ANALYSIS_FINISHED
    assert _scalar(db_url, "SELECT origin FROM scenarios") == "run"

    engine = create_engine(db_url)
    try:
        inspector = inspect(engine)
        for table in ("agent_runs", "guardrail_events", "risk_assessments", "risk_factors"):
            column = next(c for c in inspector.get_columns(table) if c["name"] == "created_at")
            assert column["nullable"] is False, table
            assert column["default"] is not None, table  # server default for raw inserts
        with engine.begin() as conn:
            conn.exec_driver_sql(
                "INSERT INTO guardrail_events (agent_run_id, seq, rule, severity, action) "
                f"VALUES ('{ids['run']}', 1, 'r', 'info', 'executed')"
            )
            new_row = conn.exec_driver_sql(
                "SELECT created_at FROM guardrail_events WHERE seq = 1"
            ).scalar()
            assert new_row is not None
        bad_origin = f"UPDATE scenarios SET origin = 'bogus' WHERE id = '{ids['scen']}'"
        with engine.begin() as conn:
            try:
                conn.exec_driver_sql(bad_origin)
            except sa.exc.IntegrityError:
                pass
            else:  # pragma: no cover - the CHECK constraint must reject it
                raise AssertionError("origin CHECK constraint not enforced")
    finally:
        engine.dispose()


def test_0004_downgrade_keeps_phase_e_data(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'm0004_down.db'}"
    cfg = _alembic_config(db_url)
    command.upgrade(cfg, "0003")
    _populate_at_0003(db_url)
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "0003")
    engine = create_engine(db_url)
    try:
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        assert not {"breach_policies", "simulation_runs", "stress_comparisons"} & tables
        for table in ("agent_runs", "guardrail_events", "risk_assessments", "risk_factors"):
            assert "created_at" not in {c["name"] for c in inspector.get_columns(table)}
        assert "origin" not in {c["name"] for c in inspector.get_columns("scenarios")}
    finally:
        engine.dispose()
    assert _scalar(db_url, "SELECT COUNT(*) FROM agent_runs") == 2
    assert _scalar(db_url, "SELECT COUNT(*) FROM scenarios") == 1
    command.upgrade(cfg, "head")  # re-upgrade over the same data
    assert _scalar(db_url, "SELECT COUNT(*) FROM agent_runs WHERE created_at IS NULL") == 0


def test_every_foreign_key_of_the_new_tables_is_indexed(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'm0004_idx.db'}"
    command.upgrade(_alembic_config(db_url), "head")
    expected_ondelete = {
        ("breach_policies", "created_by"): "CASCADE",
        ("simulation_runs", "analysis_id"): "CASCADE",
        ("simulation_runs", "scenario_id"): "CASCADE",
        ("stress_comparisons", "analysis_id"): "CASCADE",
        ("stress_comparisons", "scenario_id"): "CASCADE",
        ("stress_comparisons", "baseline_run_id"): "NO ACTION",
        ("stress_comparisons", "stressed_run_id"): "NO ACTION",
        ("stress_comparisons", "breach_policy_id"): "SET NULL",
        ("stress_comparisons", "created_by"): "CASCADE",
    }
    engine = create_engine(db_url)
    try:
        inspector = inspect(engine)
        found = {}
        for table in ("breach_policies", "simulation_runs", "stress_comparisons"):
            leading = {ix["column_names"][0] for ix in inspector.get_indexes(table)}
            for fk in inspector.get_foreign_keys(table):
                column = fk["constrained_columns"][0]
                assert column in leading, f"{table}.{column} has no index"
                found[(table, column)] = (fk["options"] or {}).get("ondelete", "NO ACTION")
    finally:
        engine.dispose()
    assert found == expected_ondelete


# --- 0005: agent_steps, llm_calls, explanations ---------------------------------------------

_0005_TABLES = ("agent_steps", "llm_calls", "explanations")
_EXISTING = (
    "users",
    "companies",
    "analyses",
    "agent_runs",
    "guardrail_events",
    "risk_assessments",
    "risk_factors",
    "scenarios",
)


def _counts(db_url: str) -> dict[str, object]:
    return {table: _scalar(db_url, f"SELECT COUNT(*) FROM {table}") for table in _EXISTING}


def _insert_0005_rows(db_url: str, ids: dict[str, str]) -> None:
    statements = [
        "INSERT INTO agent_steps (agent_run_id, seq, node, status, tool_calls) VALUES "
        f"('{ids['run']}', 0, 'validate_data', 'ok', '[]')",
        "INSERT INTO llm_calls (agent_run_id, seq, prompt_sha, status) VALUES "
        f"('{ids['run']}', 0, '{'a' * 64}', 'ok')",
        "INSERT INTO explanations (id, analysis_id, layer, payload, caveats) VALUES "
        f"('{uuid.uuid4().hex}', '{ids['analysis']}', 'deterministic', '{{}}', '[]')",
    ]
    engine = create_engine(db_url)
    try:
        with engine.begin() as conn:
            for statement in statements:
                conn.exec_driver_sql(statement)
    finally:
        engine.dispose()


def test_0005_adds_three_empty_tables_and_keeps_existing_data(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'm0005.db'}"
    cfg = _alembic_config(db_url)
    command.upgrade(cfg, "0003")
    ids = _populate_at_0003(db_url)
    command.upgrade(cfg, "0004")
    before = _counts(db_url)
    command.upgrade(cfg, "head")
    assert _counts(db_url) == before
    for table in _0005_TABLES:
        assert _scalar(db_url, f"SELECT COUNT(*) FROM {table}") == 0
    _insert_0005_rows(db_url, ids)  # created_at comes from the server default
    for table in _0005_TABLES:
        assert _scalar(db_url, f"SELECT COUNT(*) FROM {table} WHERE created_at IS NULL") == 0

    command.downgrade(cfg, "0004")
    engine = create_engine(db_url)
    try:
        assert not set(_0005_TABLES) & set(inspect(engine).get_table_names())
    finally:
        engine.dispose()
    assert _counts(db_url) == before  # the downgrade drops only the new tables
    command.upgrade(cfg, "head")  # re-upgrade over the same data
    assert _counts(db_url) == before


def test_0005_constraints_reject_bad_rows(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'm0005_ck.db'}"
    cfg = _alembic_config(db_url)
    command.upgrade(cfg, "0003")
    ids = _populate_at_0003(db_url)
    command.upgrade(cfg, "head")
    _insert_0005_rows(db_url, ids)
    rejected = [
        # (agent_run_id, seq) is unique: a step or call is written once
        "INSERT INTO agent_steps (agent_run_id, seq, node, status) VALUES "
        f"('{ids['run']}', 0, 'again', 'ok')",
        "INSERT INTO llm_calls (agent_run_id, seq, prompt_sha, status) VALUES "
        f"('{ids['run']}', 0, 'b', 'ok')",
        "INSERT INTO agent_steps (agent_run_id, seq, node, status) VALUES "
        f"('{ids['run']}', 1, 'n', 'skipped')",
        "INSERT INTO llm_calls (agent_run_id, seq, prompt_sha, status) VALUES "
        f"('{ids['run']}', 1, 'b', 'timeout')",
        "INSERT INTO llm_calls (agent_run_id, seq, status) VALUES "
        f"('{ids['run']}', 2, 'ok')",  # prompt_sha is required
        "INSERT INTO explanations (id, analysis_id, layer, payload, caveats) VALUES "
        f"('{uuid.uuid4().hex}', '{ids['analysis']}', 'vibes', '{{}}', '[]')",
    ]
    engine = create_engine(db_url)
    try:
        for statement in rejected:
            with engine.begin() as conn:
                try:
                    conn.exec_driver_sql(statement)
                except sa.exc.IntegrityError:
                    continue
                raise AssertionError(f"not rejected: {statement}")  # pragma: no cover
        with engine.begin() as conn:  # the run's next step is accepted
            conn.exec_driver_sql(
                "INSERT INTO agent_steps (agent_run_id, seq, node, status) VALUES "
                f"('{ids['run']}', 1, 'supervisor', 'interrupted')"
            )
    finally:
        engine.dispose()


def test_0005_foreign_keys_are_indexed_and_cascade(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'm0005_fk.db'}"
    command.upgrade(_alembic_config(db_url), "head")
    engine = create_engine(db_url)
    try:
        inspector = inspect(engine)
        found = {}
        for table in _0005_TABLES:
            leading = {ix["column_names"][0] for ix in inspector.get_indexes(table)}
            for fk in inspector.get_foreign_keys(table):
                column = fk["constrained_columns"][0]
                assert column in leading, f"{table}.{column} has no index"
                found[(table, column, fk["referred_table"])] = (fk["options"] or {}).get(
                    "ondelete"
                )
        unique = {
            table: [ix["column_names"] for ix in inspector.get_indexes(table) if ix["unique"]]
            for table in ("agent_steps", "llm_calls")
        }
    finally:
        engine.dispose()
    assert found == {
        ("agent_steps", "agent_run_id", "agent_runs"): "CASCADE",
        ("llm_calls", "agent_run_id", "agent_runs"): "CASCADE",
        ("explanations", "analysis_id", "analyses"): "CASCADE",
    }
    assert unique == {
        "agent_steps": [["agent_run_id", "seq"]],
        "llm_calls": [["agent_run_id", "seq"]],
    }


# --- 0006: run_events (Stage 4C-1) -------------------------------------------------------------


def _insert_0006_rows(db_url: str, analysis_id: str) -> None:
    statements = [
        "INSERT INTO run_events (analysis_id, seq, type, payload, source_key) VALUES "
        f"('{analysis_id}', 0, 'run_started', '{{}}', 'run_started')",
        "INSERT INTO run_events (analysis_id, seq, type, payload, source_key) VALUES "
        f"('{analysis_id}', 1, 'node_started', '{{\"node\": \"x\"}}', NULL)",
        "INSERT INTO run_events (analysis_id, seq, type, payload, source_key) VALUES "
        f"('{analysis_id}', 2, 'node_started', '{{\"node\": \"y\"}}', NULL)",
    ]
    engine = create_engine(db_url)
    try:
        with engine.begin() as conn:
            for statement in statements:
                conn.exec_driver_sql(statement)
    finally:
        engine.dispose()


def test_0006_adds_an_empty_table_and_keeps_existing_data(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'm0006.db'}"
    cfg = _alembic_config(db_url)
    command.upgrade(cfg, "0003")
    ids = _populate_at_0003(db_url)
    command.upgrade(cfg, "0005")
    before = _counts(db_url)
    command.upgrade(cfg, "head")
    assert _counts(db_url) == before  # existing rows untouched
    assert _scalar(db_url, "SELECT COUNT(*) FROM run_events") == 0
    _insert_0006_rows(db_url, ids["analysis"])  # ts comes from the server default
    assert _scalar(db_url, "SELECT COUNT(*) FROM run_events WHERE ts IS NULL") == 0
    assert _scalar(db_url, "SELECT COUNT(*) FROM run_events") == 3

    command.downgrade(cfg, "0005")
    engine = create_engine(db_url)
    try:
        assert "run_events" not in set(inspect(engine).get_table_names())
    finally:
        engine.dispose()
    assert _counts(db_url) == before  # the downgrade drops only the new table
    command.upgrade(cfg, "head")  # re-upgrade over the same data
    assert _counts(db_url) == before
    assert _scalar(db_url, "SELECT COUNT(*) FROM run_events") == 0  # progress history is gone


def test_0006_empty_database_upgrade_downgrade_and_reupgrade(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'm0006_empty.db'}"
    cfg = _alembic_config(db_url)
    command.upgrade(cfg, "head")
    engine = create_engine(db_url)
    try:
        columns = {c["name"]: c for c in inspect(engine).get_columns("run_events")}
    finally:
        engine.dispose()
    assert set(columns) == {"id", "analysis_id", "seq", "type", "ts", "payload", "source_key"}
    assert columns["source_key"]["nullable"] is True
    assert all(not columns[name]["nullable"] for name in ("analysis_id", "seq", "type", "ts"))
    assert columns["payload"]["nullable"] is False

    command.downgrade(cfg, "0005")
    engine = create_engine(db_url)
    try:
        assert "run_events" not in set(inspect(engine).get_table_names())
        assert {"agent_steps", "llm_calls", "explanations"} <= set(
            inspect(engine).get_table_names()
        )
    finally:
        engine.dispose()
    command.upgrade(cfg, "head")
    engine = create_engine(db_url)
    try:
        assert "run_events" in set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_0006_constraints_indexes_and_cascade(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'm0006_ck.db'}"
    cfg = _alembic_config(db_url)
    command.upgrade(cfg, "0003")
    ids = _populate_at_0003(db_url)
    command.upgrade(cfg, "head")
    _insert_0006_rows(db_url, ids["analysis"])  # three rows, two with a NULL source_key
    rejected = [
        # (analysis_id, seq) is unique
        "INSERT INTO run_events (analysis_id, seq, type, payload) VALUES "
        f"('{ids['analysis']}', 1, 'node_started', '{{}}')",
        # (analysis_id, source_key) is unique when the key is set
        "INSERT INTO run_events (analysis_id, seq, type, payload, source_key) VALUES "
        f"('{ids['analysis']}', 9, 'run_started', '{{}}', 'run_started')",
        # required columns
        "INSERT INTO run_events (analysis_id, seq, payload) VALUES "
        f"('{ids['analysis']}', 10, '{{}}')",
        "INSERT INTO run_events (analysis_id, seq, type) VALUES "
        f"('{ids['analysis']}', 11, 'node_started')",
        "INSERT INTO run_events (analysis_id, type, payload) VALUES "
        f"('{ids['analysis']}', 'node_started', '{{}}')",
    ]
    engine = create_engine(db_url)
    try:
        for statement in rejected:
            with engine.begin() as conn:
                try:
                    conn.exec_driver_sql(statement)
                except sa.exc.IntegrityError:
                    continue
                raise AssertionError(f"not rejected: {statement}")  # pragma: no cover
        with engine.begin() as conn:  # the next seq and a second NULL key are accepted
            conn.exec_driver_sql(
                "INSERT INTO run_events (analysis_id, seq, type, payload) VALUES "
                f"('{ids['analysis']}', 3, 'llm_call', '{{}}')"
            )
        inspector = inspect(engine)
        leading = {ix["column_names"][0] for ix in inspector.get_indexes("run_events")}
        foreign_keys = inspector.get_foreign_keys("run_events")
        unique = sorted(
            ix["column_names"] for ix in inspector.get_indexes("run_events") if ix["unique"]
        )
    finally:
        engine.dispose()
    assert "analysis_id" in leading  # the foreign key is indexed
    assert [
        (fk["referred_table"], (fk["options"] or {}).get("ondelete")) for fk in foreign_keys
    ] == [("analyses", "CASCADE")]
    assert unique == [["analysis_id", "seq"], ["analysis_id", "source_key"]]
