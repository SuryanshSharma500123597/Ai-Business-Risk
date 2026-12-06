"""Shared pytest fixtures.

DATABASE_URL is set at module import time (before any backend import) so
module-level singletons like backend.app.main.app see the test database.
"""

from __future__ import annotations

import os
import secrets
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
# Per-session random signing key (never a committed value) and a cheap scrypt cost so the
# auth tests run fast. Production defaults live in backend/core/config.py.
os.environ.setdefault("JWT_SECRET_KEY", secrets.token_urlsafe(48))
os.environ.setdefault("PASSWORD_SCRYPT_LOG_N", "10")

from collections.abc import Iterator  # noqa: E402

import pytest  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from backend.app.rate_limit import login_throttle, register_throttle  # noqa: E402
from backend.core.config import get_settings  # noqa: E402
from backend.database.models import Base, User  # noqa: E402
from backend.database.session import reset_engine_cache  # noqa: E402

GOLDEN_UPDATE_OPTION = "--regen-golden"

#: Provider settings a developer may have in ``.env``. Tests must not read them: the suite would
#: depend on the machine and could send real requests. A test that needs a value sets its own.
PROVIDER_ENV: dict[str, str] = {
    "LLM_PROVIDER": "gemini",
    "GEMINI_API_KEY": "",
    "OPENROUTER_API_KEY": "",
    "GLM_API_KEY": "",
    "OPENAI_API_KEY": "",
    "ANTHROPIC_API_KEY": "",
    "FRED_API_KEY": "",
}


def pytest_addoption(parser: pytest.Parser) -> None:
    """Register ``--regen-golden`` (testing.md §4).

    Golden files are committed JSON and are regenerated *only* through this flag,
    with the regeneration diff reviewed and noted in the development log.
    """
    parser.addoption(
        GOLDEN_UPDATE_OPTION,
        action="store_true",
        default=False,
        help="Regenerate the committed golden baselines in backend/tests/golden/.",
    )


@pytest.fixture()
def regen_golden(request: pytest.FixtureRequest) -> bool:
    """True when the run was invoked with ``--regen-golden``."""
    return bool(request.config.getoption(GOLDEN_UPDATE_OPTION))


@pytest.fixture(autouse=True)
def _isolated_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Each test gets a fresh Settings/engine cache bound to an in-memory DB."""
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    for name, value in PROVIDER_ENV.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    reset_engine_cache()
    login_throttle.reset()
    register_throttle.reset()
    yield
    get_settings.cache_clear()
    reset_engine_cache()


@pytest.fixture()
def db_session() -> Iterator[Session]:
    """Isolated SQLite session with all tables created via ORM metadata."""
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        yield session
    engine.dispose()


@pytest.fixture()
def owner_id(db_session: Session) -> uuid.UUID:
    """A persisted user that can own companies (``companies.user_id`` is NOT NULL)."""
    user = User(email="owner@example.com", password_hash="!unusable", role="analyst")
    db_session.add(user)
    db_session.flush()
    return user.id
