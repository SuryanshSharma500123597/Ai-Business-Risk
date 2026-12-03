"""SQLite engine selection and concurrency (regression: a polling request discarded a
background analysis run's pending status update).

Root cause: ``get_engine()`` gave every SQLite database, including file-backed ones, one
shared connection (``StaticPool``). SQLite transactions belong to the connection, so any
session that rolled back or closed ended every other session's open transaction.

File-backed SQLite now uses one connection per session (``NullPool``) with WAL and a busy
timeout; in-memory SQLite keeps the single shared connection it needs; PostgreSQL is
unchanged. These tests use real files (``tmp_path``) and real threads.
"""

from __future__ import annotations

import sqlite3
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.pool import NullPool, QueuePool, StaticPool

from backend.app.main import create_app
from backend.core.config import get_settings
from backend.database import session as session_module
from backend.database.models import Base
from backend.database.session import (
    SQLITE_BUSY_TIMEOUT_SECONDS,
    get_engine,
    get_session_factory,
    is_memory_sqlite,
    reset_engine_cache,
)

PASSWORD = "Str0ngPassw0rd"


def _use_database(monkeypatch: pytest.MonkeyPatch, url: str) -> Engine:
    monkeypatch.setenv("DATABASE_URL", url)
    get_settings.cache_clear()
    reset_engine_cache()
    return get_engine()


@pytest.fixture()
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "concurrency.db"


@pytest.fixture()
def file_engine(monkeypatch: pytest.MonkeyPatch, db_path: Path) -> Iterator[Engine]:
    engine = _use_database(monkeypatch, f"sqlite:///{db_path}")
    with engine.begin() as conn:
        conn.execute(text("create table items(id integer primary key, label text)"))
        conn.execute(text("create table jobs(id integer primary key, status text, finished text)"))
        conn.execute(text("insert into jobs values (1, 'running', null)"))
    yield engine
    reset_engine_cache()


def _stored_job(db_path: Path) -> tuple[Any, ...] | None:
    """What is really stored, read through a connection the application never touches."""
    conn = sqlite3.connect(db_path)
    try:
        row: tuple[Any, ...] | None = conn.execute(
            "select status, finished from jobs where id = 1"
        ).fetchone()
        return row
    finally:
        conn.close()


def _in_thread(target: Callable[[], None]) -> threading.Thread:
    errors: list[BaseException] = []

    def run() -> None:
        try:
            target()
        except BaseException as exc:  # noqa: BLE001 - re-raised in the test thread
            errors.append(exc)

    thread = threading.Thread(target=run)
    thread.errors = errors  # type: ignore[attr-defined]
    thread.start()
    return thread


def _join(thread: threading.Thread, timeout: float = 30.0) -> None:
    thread.join(timeout)
    assert not thread.is_alive(), "thread did not finish"
    errors: list[BaseException] = thread.errors  # type: ignore[attr-defined]
    if errors:
        raise errors[0]


# --- engine selection ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "sqlite://",
        "sqlite:///:memory:",
        "sqlite+pysqlite:///:memory:",
        "sqlite:///file::memory:?cache=shared&uri=true",
        "sqlite:///file:memdb1?mode=memory&cache=shared&uri=true",
        "sqlite:///file:memdb2?mode=MEMORY&uri=true",
    ],
)
def test_memory_url_forms_are_detected_and_keep_static_pool(
    monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    assert is_memory_sqlite(url)
    engine = _use_database(monkeypatch, url)
    assert isinstance(engine.pool, StaticPool)
    reset_engine_cache()


@pytest.mark.parametrize(
    "url",
    [
        "sqlite:///relative.db",
        "sqlite:///C:/data/app.db",
        "sqlite:////var/lib/app.db",
        "sqlite+pysqlite:///file:app.db?uri=true",
        "sqlite:///file:app.db?mode=rwc&uri=true",
    ],
)
def test_file_url_forms_are_not_memory(url: str) -> None:
    assert not is_memory_sqlite(url)


def test_file_sqlite_uses_one_connection_per_session(file_engine: Engine) -> None:
    assert isinstance(file_engine.pool, NullPool)
    with file_engine.connect() as first, file_engine.connect() as second:
        assert first.connection.dbapi_connection is not second.connection.dbapi_connection


def test_postgresql_configuration_is_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = _use_database(monkeypatch, "postgresql+psycopg://abr:abr@127.0.0.1:1/abr")
    try:
        assert engine.dialect.name == "postgresql"
        assert isinstance(engine.pool, QueuePool)
        assert engine.pool._pre_ping is True  # noqa: SLF001 - the documented setting
        assert not isinstance(engine.pool, (NullPool, StaticPool))
    finally:
        reset_engine_cache()


def test_file_sqlite_uses_wal_and_the_configured_timeout(
    file_engine: Engine, db_path: Path
) -> None:
    assert SQLITE_BUSY_TIMEOUT_SECONDS == 30
    with file_engine.connect() as conn:
        assert conn.execute(text("pragma journal_mode")).scalar() == "wal"
        assert conn.execute(text("pragma busy_timeout")).scalar() == 30_000
    # WAL is stored in the database file, so it is visible to any other connection.
    other = sqlite3.connect(db_path)
    try:
        assert other.execute("pragma journal_mode").fetchone() == ("wal",)
    finally:
        other.close()


def test_wal_is_initialised_once_not_on_every_connection(
    file_engine: Engine, db_path: Path
) -> None:
    # Put the file back in rollback-journal mode behind the engine's back. A hook that ran
    # on every new connection would switch it to WAL again; a first_connect hook does not.
    switch = sqlite3.connect(db_path)
    switch.execute("pragma journal_mode=delete")
    switch.close()
    with file_engine.connect() as conn:
        assert conn.execute(text("pragma journal_mode")).scalar() == "delete"


# --- transaction isolation between sessions ------------------------------------------------


def test_uncommitted_writes_are_not_visible_to_another_session(file_engine: Engine) -> None:
    factory = get_session_factory()
    with factory() as writer, factory() as reader:
        writer.execute(text("insert into items(label) values ('pending')"))
        writer.flush()
        assert reader.execute(text("select count(*) from items")).scalar() == 0
        writer.commit()
        reader.rollback()  # end the reader's snapshot, as a new request would
        assert reader.execute(text("select count(*) from items")).scalar() == 1


@pytest.mark.parametrize("other_session_action", ["commit", "rollback", "close"])
def test_another_sessions_end_cannot_discard_the_writers_transaction(
    file_engine: Engine, db_path: Path, other_session_action: str
) -> None:
    factory = get_session_factory()
    writer = factory()
    writer.execute(text("update jobs set status = 'completed', finished = 'now' where id = 1"))
    writer.flush()  # pending in the writer's transaction

    def concurrent_request() -> None:  # what get_db does for a polling request
        session = factory()
        try:
            session.execute(text("select status from jobs where id = 1")).scalar()
            if other_session_action == "commit":
                session.commit()
            elif other_session_action == "rollback":
                session.rollback()
        finally:
            session.close()

    _join(_in_thread(concurrent_request))
    writer.commit()
    writer.close()
    assert _stored_job(db_path) == ("completed", "now")


def test_concurrent_writers_serialise_within_the_timeout(
    file_engine: Engine, db_path: Path
) -> None:
    factory = get_session_factory()
    order: list[str] = []
    first_holds_lock = threading.Event()
    release_first = threading.Event()

    def first_writer() -> None:
        with factory() as session:
            session.execute(text("update jobs set status = 'first' where id = 1"))
            first_holds_lock.set()
            assert release_first.wait(10)
            session.commit()
            order.append("first committed")

    def second_writer() -> None:
        assert first_holds_lock.wait(10)
        with factory() as session:
            session.execute(text("update jobs set finished = 'second' where id = 1"))  # waits
            session.commit()
            order.append("second committed")

    first = _in_thread(first_writer)
    second = _in_thread(second_writer)
    assert first_holds_lock.wait(10)
    time.sleep(0.3)  # the second writer is now blocked on the first one's lock
    assert order == []
    release_first.set()
    _join(first)
    _join(second)
    assert order == ["first committed", "second committed"]
    assert _stored_job(db_path) == ("first", "second")


def test_many_concurrent_writers_all_succeed(file_engine: Engine, db_path: Path) -> None:
    factory = get_session_factory()
    writers, rows_each = 6, 15

    def write(worker: int) -> None:
        for n in range(rows_each):
            with factory() as session:
                session.execute(
                    text("insert into items(label) values (:label)"), {"label": f"{worker}-{n}"}
                )
                session.commit()

    threads = [_in_thread(lambda w=w: write(w)) for w in range(writers)]  # type: ignore[misc]
    for thread in threads:
        _join(thread)
    conn = sqlite3.connect(db_path)
    try:
        assert conn.execute("select count(*) from items").fetchone() == (writers * rows_each,)
    finally:
        conn.close()


def test_in_memory_sqlite_keeps_its_shared_database(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = _use_database(monkeypatch, "sqlite+pysqlite:///:memory:")
    assert isinstance(engine.pool, StaticPool)
    with engine.begin() as conn:
        conn.execute(text("create table items(id integer primary key, label text)"))
    factory = get_session_factory()
    with factory() as first:
        first.execute(text("insert into items(label) values ('shared')"))
        first.commit()
    with factory() as second:  # a different session still sees the same in-memory database
        assert second.execute(text("select label from items")).scalar() == "shared"
    reset_engine_cache()


# --- the real application: an analysis run polled while it is being saved --------------------


@pytest.fixture()
def file_db_app(monkeypatch: pytest.MonkeyPatch, db_path: Path) -> Iterator[TestClient]:
    """The real app, real ``get_db`` and real session factory, on a file-backed database."""
    engine = _use_database(monkeypatch, f"sqlite:///{db_path}")
    Base.metadata.create_all(engine)
    with TestClient(create_app()) as client:
        yield client
    reset_engine_cache()


def _register(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": f"poll-{uuid.uuid4().hex[:8]}@example.com", "password": PASSWORD},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_polling_while_a_run_is_saved_cannot_lose_the_final_status(
    file_db_app: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Deterministic version of the production failure.

    While the background run's final transaction is open (status and results flushed,
    not yet committed), real HTTP requests hit the app: successful polls and requests that
    end in an error (which roll back their session). Before the fix these requests rolled
    back the run's pending writes through the shared connection, leaving the analysis
    ``running`` forever.
    """
    from backend.app.services import analyses as analyses_service

    headers = _register(file_db_app)
    company = file_db_app.post(
        "/api/v1/companies",
        json={
            "name": "Poll Test Works",
            "sector": "manufacturing",
            "currency": "INR",
            "data_origin": "synthetic",
            "generator_config": {"seed": 1001, "periods": 24},
        },
        headers=headers,
    )
    assert company.status_code == 201, company.text

    real_write_risk_results = analyses_service.write_risk_results
    observed: dict[str, Any] = {}

    def write_results_with_concurrent_requests(session: Any, analysis: Any, state: Any) -> bool:
        session.flush()  # the status/finished_at/final_state changes are now pending
        observed["analysis_id"] = str(analysis.id)

        def requests_arrive_meanwhile() -> None:
            # No ``with``: entering the client would run the app lifespan again, whose
            # orphan recovery is a write that (correctly) waits for the run's lock.
            other = TestClient(file_db_app.app)
            polls = [other.get(f"/api/v1/analyses/{analysis.id}", headers=headers)]
            missing = other.get(f"/api/v1/analyses/{uuid.uuid4()}", headers=headers)
            invalid = other.post("/api/v1/companies", json={"name": ""}, headers=headers)
            polls.append(other.get(f"/api/v1/analyses/{analysis.id}", headers=headers))
            observed["poll_statuses"] = [p.json()["status"] for p in polls]
            observed["error_codes"] = [missing.status_code, invalid.status_code]

        _join(_in_thread(requests_arrive_meanwhile))
        return real_write_risk_results(session, analysis, state)

    monkeypatch.setattr(
        analyses_service, "write_risk_results", write_results_with_concurrent_requests
    )

    accepted = file_db_app.post(
        f"/api/v1/companies/{company.json()['id']}/analyses",
        json={"include_ml": False, "scenario": {"mode": "none"}},
        headers=headers,
    )
    assert accepted.status_code == 202, accepted.text
    analysis_id = accepted.json()["analysis_id"]

    # The concurrent requests really ran, in the middle of the run's open transaction ...
    assert observed["analysis_id"] == analysis_id
    assert observed["error_codes"] == [404, 422]
    # ... a poll never saw the run's uncommitted "completed" status ...
    assert observed["poll_statuses"] == ["running", "running"]
    # ... and the run's final write survived them all.
    final = file_db_app.get(f"/api/v1/analyses/{analysis_id}", headers=headers).json()
    assert final["status"] == "completed", final
    assert final["finished_at"] is not None
    assert final["composite_score"] is not None
    risks = file_db_app.get(f"/api/v1/analyses/{analysis_id}/risks", headers=headers).json()
    assert risks["detail_available"] is True


def test_session_module_still_exposes_the_existing_api() -> None:
    # The session factory and dependency keep their names and behaviour.
    for name in ("get_engine", "get_session_factory", "reset_engine_cache", "get_db"):
        assert callable(getattr(session_module, name))
