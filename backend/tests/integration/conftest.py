"""Fixtures for API integration tests (Phase E).

``api_client`` runs the real ``create_app()`` against an isolated in-memory
SQLite database: request handlers get sessions through the ``get_db``
override, and background work (analysis runs) gets them from
``app.state.session_factory``, both bound to the same engine.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.main import create_app
from backend.core.config import get_settings
from backend.database.models import Base
from backend.database.session import get_db

PASSWORD = "Str0ngPassw0rd"


@pytest.fixture()
def api_engine() -> Iterator[Engine]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture()
def api_session_factory(api_engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=api_engine, expire_on_commit=False)


@pytest.fixture()
def api_client(api_session_factory: sessionmaker[Session]) -> Iterator[TestClient]:
    app = create_app()

    def _db() -> Iterator[Session]:
        with api_session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _db
    app.state.session_factory = api_session_factory
    with TestClient(app) as client:
        yield client


@pytest.fixture()
def make_user(api_client: TestClient) -> Callable[[str], dict[str, str]]:
    """Register a user and return its Authorization header."""

    def _make(email: str) -> dict[str, str]:
        response = api_client.post(
            "/api/v1/auth/register", json={"email": email, "password": PASSWORD}
        )
        assert response.status_code == 201, response.text
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    return _make


def synthetic_company_body(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "name": "Acme Manufacturing",
        "sector": "manufacturing",
        "currency": "INR",
        "data_origin": "synthetic",
        "generator_config": {"seed": 1001, "periods": 24},
    }
    body.update(overrides)
    return body


@pytest.fixture()
def agent_commentary_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """Turn the supervisor/specialist LLM commentary back on (it is off by default).

    The tests using this fixture exercise what is recorded when those calls happen: the trace,
    token usage, the budget and timeout guardrails and the progress journal.
    """
    monkeypatch.setenv("LLM_AGENT_COMMENTARY", "true")
    get_settings.cache_clear()
