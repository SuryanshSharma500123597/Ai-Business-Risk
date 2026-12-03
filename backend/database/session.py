"""Database engine/session management.

PostgreSQL for dev/demo, SQLite for tests (F6). The engine is created
lazily and cached so tests can reset it (reset_engine_cache).
"""

from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache
from typing import Any

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool, StaticPool

from backend.core.config import get_settings

#: Seconds a file-backed SQLite connection waits for another writer's lock.
SQLITE_BUSY_TIMEOUT_SECONDS = 30


def is_memory_sqlite(url: str) -> bool:
    """True for the in-memory SQLite URL forms (they need one shared connection).

    Covers ``sqlite://``, ``sqlite:///:memory:`` (any driver suffix), the SQLite URI
    forms ``file::memory:`` and ``file:name?mode=memory`` (e.g. shared-cache memory).
    """
    parsed = make_url(url)
    database = parsed.database
    if not database or database == ":memory:" or database.startswith("file::memory:"):
        return True
    return str(parsed.query.get("mode", "")).lower() == "memory"


@lru_cache
def get_engine() -> Engine:
    url = get_settings().database_url
    if not url.startswith("sqlite"):
        return create_engine(url, pool_pre_ping=True)
    if is_memory_sqlite(url):
        # One shared connection: an in-memory database exists only inside its connection.
        # Sessions therefore share one transaction, so this is safe for tests and
        # single-threaded use only; never serve concurrent requests from it.
        return create_engine(
            url,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
    # File-backed SQLite: one connection per session (NullPool), so a session's commit,
    # rollback or close can never end another session's transaction (a shared connection
    # let a polling request discard a background run's pending status update).
    engine = create_engine(
        url,
        connect_args={"timeout": SQLITE_BUSY_TIMEOUT_SECONDS},
        poolclass=NullPool,
    )

    @event.listens_for(engine, "first_connect")
    def _enable_wal(dbapi_connection: Any, _record: Any) -> None:
        # Persistent in the database file, so once is enough. In WAL mode readers (such
        # as status polling) never block on, or are blocked by, the single writer.
        dbapi_connection.execute("PRAGMA journal_mode=WAL")

    return engine


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def reset_engine_cache() -> None:
    """Test helper: drop cached engine/session factory without creating new ones."""
    get_session_factory.cache_clear()
    if get_engine.cache_info().currsize:
        get_engine().dispose()
    get_engine.cache_clear()


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, commit on success."""
    session = get_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()



