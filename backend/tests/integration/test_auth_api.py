"""Authentication, authorization and ownership tests through the real FastAPI app (Phase B).

The app is built with ``create_app()`` and its ``get_db`` dependency is pointed at the isolated
in-memory SQLite session from ``conftest.py``; nothing touches a real database.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app import security as sec
from backend.app.main import create_app
from backend.app.rate_limit import login_throttle
from backend.app.services import auth as auth_service
from backend.app.services.auth import AuthService
from backend.core.config import get_settings
from backend.core.errors import AppError
from backend.database.models import Company, User
from backend.database.session import get_db, reset_engine_cache
from scripts.create_admin import main as create_admin_main

PASSWORD = "Str0ngPassw0rd"
OTHER_PASSWORD = "An0therStr0ngOne"
REPO_ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture()
def client(db_session: Session) -> Iterator[TestClient]:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(app) as test_client:
        yield test_client


def _register(client: TestClient, email: str, password: str = PASSWORD) -> Any:
    return client.post("/api/v1/auth/register", json={"email": email, "password": password})


def _login(client: TestClient, email: str, password: str = PASSWORD) -> Any:
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _signed_token(payload: dict[str, Any], header: dict[str, Any] | None = None) -> str:
    h = sec._b64url(json.dumps(header or {"alg": "HS256", "typ": "JWT"}).encode())
    p = sec._b64url(json.dumps(payload).encode())
    sig = hmac.new(sec.get_jwt_secret().encode(), f"{h}.{p}".encode("ascii"), hashlib.sha256)
    return f"{h}.{p}.{sec._b64url(sig.digest())}"


def _user_count(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(User)) or 0


# --- Registration: no privilege escalation -------------------------------------------


def test_register_creates_analyst_and_hides_password(
    client: TestClient, db_session: Session
) -> None:
    response = _register(client, "New.User@Example.com")
    assert response.status_code == 201
    body = response.json()
    assert body["user"]["role"] == "analyst"
    assert body["user"]["email"] == "new.user@example.com"
    assert PASSWORD not in response.text
    assert "password_hash" not in response.text
    stored = db_session.scalar(select(User))
    assert stored is not None
    assert stored.role == "analyst"
    assert stored.password_hash.startswith("scrypt$")


@pytest.mark.parametrize("field", ["role", "roles", "is_admin"])
def test_register_rejects_privilege_fields(
    client: TestClient, db_session: Session, field: str
) -> None:
    value: Any = True if field == "is_admin" else "admin"
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "evil@example.com", "password": PASSWORD, field: value},
    )
    assert response.status_code == 422
    assert _user_count(db_session) == 0


def test_register_rejects_weak_password(client: TestClient, db_session: Session) -> None:
    assert _register(client, "weak@example.com", "alllowercase1").status_code == 422
    assert _user_count(db_session) == 0


def test_duplicate_email_rejected_case_insensitively_without_echo(
    client: TestClient, db_session: Session
) -> None:
    assert _register(client, "dup@example.com").status_code == 201
    for attempt in ("dup@example.com", "DUP@Example.com"):
        response = _register(client, attempt)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"
        assert "dup@example.com" not in response.text.lower()
        # The response does not say the address is taken or point at the email field.
        error = response.json()["error"]
        assert "already registered" not in error["message"]
        assert "field" not in error["details"]
    assert _user_count(db_session) == 1


# --- Login -----------------------------------------------------------------------------


def test_login_and_me_roundtrip(client: TestClient) -> None:
    _register(client, "me@example.com")
    response = _login(client, "ME@example.com")
    assert response.status_code == 200
    token = response.json()["access_token"]
    me = client.get("/api/v1/auth/me", headers=_auth(token))
    assert me.status_code == 200
    assert me.json()["email"] == "me@example.com"
    assert me.json()["role"] == "analyst"


def test_expires_in_follows_configuration(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _register(client, "ttl@example.com")
    monkeypatch.setenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "5")
    get_settings.cache_clear()
    assert _login(client, "ttl@example.com").json()["expires_in"] == 300


def test_wrong_password_and_unknown_email_are_indistinguishable(client: TestClient) -> None:
    _register(client, "known@example.com")
    wrong = _login(client, "known@example.com", OTHER_PASSWORD)
    unknown = _login(client, "nobody@example.com", PASSWORD)
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_unknown_email_login_still_spends_hash_time(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(auth_service, "spend_dummy_verify", lambda pw: calls.append(pw))
    assert _login(client, "ghost@example.com").status_code == 401
    assert calls == [PASSWORD]


def test_unusable_password_hash_cannot_log_in(client: TestClient, db_session: Session) -> None:
    db_session.add(User(email="unusable@example.com", password_hash="!unusable", role="analyst"))
    db_session.commit()
    assert _login(client, "unusable@example.com", "!unusable").status_code == 401
    assert _login(client, "unusable@example.com", PASSWORD).status_code == 401


def test_legacy_sha256_hash_is_upgraded_on_login(client: TestClient, db_session: Session) -> None:
    salt = "legacysalt"
    digest = hashlib.sha256((salt + PASSWORD).encode()).hexdigest()
    user = User(email="old@example.com", password_hash=f"sha256:{salt}:{digest}", role="analyst")
    db_session.add(user)
    db_session.commit()

    assert _login(client, "old@example.com", OTHER_PASSWORD).status_code == 401
    db_session.refresh(user)
    assert user.password_hash.startswith("sha256:")  # failed login does not rehash

    assert _login(client, "old@example.com").status_code == 200
    db_session.refresh(user)
    assert user.password_hash.startswith("scrypt$")
    assert _login(client, "old@example.com").status_code == 200  # still works after upgrade


def test_mixed_case_stored_email_can_still_log_in(client: TestClient, db_session: Session) -> None:
    db_session.add(
        User(email="Mixed@Example.com", password_hash=sec.hash_password(PASSWORD), role="analyst")
    )
    db_session.commit()
    assert _login(client, "mixed@example.com").status_code == 200


# --- Login throttling --------------------------------------------------------------------


def test_repeated_failures_trigger_429_with_retry_after(client: TestClient) -> None:
    _register(client, "target@example.com")
    limit = get_settings().login_max_attempts
    for _ in range(limit):
        assert _login(client, "target@example.com", OTHER_PASSWORD).status_code == 401
    blocked = _login(client, "target@example.com")  # correct password, but blocked
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "RATE_LIMITED"
    assert int(blocked.headers["Retry-After"]) >= 1


def test_throttle_is_per_email_for_a_given_client(client: TestClient) -> None:
    _register(client, "a@example.com")
    _register(client, "b@example.com")
    for _ in range(get_settings().login_max_attempts):
        _login(client, "a@example.com", OTHER_PASSWORD)
    assert _login(client, "a@example.com").status_code == 429
    assert _login(client, "b@example.com").status_code == 200


def test_successful_login_resets_the_failure_counter(client: TestClient) -> None:
    _register(client, "reset@example.com")
    limit = get_settings().login_max_attempts
    for _ in range(limit - 1):
        _login(client, "reset@example.com", OTHER_PASSWORD)
    assert _login(client, "reset@example.com").status_code == 200
    for _ in range(limit - 1):
        assert _login(client, "reset@example.com", OTHER_PASSWORD).status_code == 401


def test_throttle_expires_after_the_window(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = [1000.0]
    monkeypatch.setattr(login_throttle._counter, "_clock", lambda: now[0])
    _register(client, "later@example.com")
    for _ in range(get_settings().login_max_attempts):
        _login(client, "later@example.com", OTHER_PASSWORD)
    assert _login(client, "later@example.com").status_code == 429
    now[0] += get_settings().login_window_seconds + 1
    assert _login(client, "later@example.com").status_code == 200


def test_per_ip_limit_blocks_password_spraying(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LOGIN_IP_MAX_ATTEMPTS", "3")
    get_settings.cache_clear()
    for i in range(3):
        assert _login(client, f"spray{i}@example.com").status_code == 401
    assert _login(client, "spray-new@example.com").status_code == 429


# --- Token handling ----------------------------------------------------------------------


def test_protected_routes_require_a_token(client: TestClient) -> None:
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/companies").status_code == 401
    assert client.post("/api/v1/companies", json={"name": "X", "sector": "y"}).status_code == 401


@pytest.mark.parametrize("token", ["garbage", "a.b.c", "", "Bearer"])
def test_garbage_tokens_are_401(client: TestClient, token: str) -> None:
    assert client.get("/api/v1/auth/me", headers=_auth(token)).status_code == 401


def test_expired_token_is_401(client: TestClient, db_session: Session) -> None:
    from datetime import timedelta

    _register(client, "expiry@example.com")
    user = db_session.scalar(select(User))
    assert user is not None
    fresh = sec.create_access_token(user.id)
    expired = sec.create_access_token(user.id, expires_delta=timedelta(seconds=-1))
    # Same real user: only the expiry differs, so this really tests the expiry check.
    assert client.get("/api/v1/auth/me", headers=_auth(fresh)).status_code == 200
    assert client.get("/api/v1/auth/me", headers=_auth(expired)).status_code == 401


def test_signed_token_with_non_uuid_subject_is_401_not_500(client: TestClient) -> None:
    token = _signed_token({"sub": "not-a-uuid", "exp": 4_102_444_800, "type": "access"})
    assert client.get("/api/v1/auth/me", headers=_auth(token)).status_code == 401


def test_token_for_nonexistent_user_is_401(client: TestClient) -> None:
    token = sec.create_access_token("11111111-1111-4111-8111-111111111111")
    assert client.get("/api/v1/auth/me", headers=_auth(token)).status_code == 401


def test_alg_none_token_is_401(client: TestClient) -> None:
    token = _signed_token(
        {"sub": "11111111-1111-4111-8111-111111111111", "exp": 4_102_444_800, "type": "access"},
        header={"alg": "none"},
    )
    assert client.get("/api/v1/auth/me", headers=_auth(token)).status_code == 401


def test_app_refuses_to_start_without_jwt_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "")
    get_settings.cache_clear()
    with pytest.raises(sec.SecurityConfigError), TestClient(create_app()):
        pass


# --- Authorization: company ownership -----------------------------------------------------


def _token_for(client: TestClient, email: str) -> str:
    _register(client, email)
    return str(_login(client, email).json()["access_token"])


def test_users_cannot_read_modify_or_delete_each_others_companies(client: TestClient) -> None:
    alice = _auth(_token_for(client, "alice@example.com"))
    bob = _auth(_token_for(client, "bob@example.com"))

    created = client.post(
        "/api/v1/companies", json={"name": "Alice Co", "sector": "manufacturing"}, headers=alice
    )
    assert created.status_code == 201
    company_id = created.json()["id"]

    assert client.get(f"/api/v1/companies/{company_id}", headers=bob).status_code == 404
    assert (
        client.put(
            f"/api/v1/companies/{company_id}", json={"name": "Hijacked"}, headers=bob
        ).status_code
        == 404
    )
    assert client.delete(f"/api/v1/companies/{company_id}", headers=bob).status_code == 404
    assert client.get("/api/v1/companies", headers=bob).json() == {"total": 0, "items": []}

    # Alice's company is untouched and still hers.
    own = client.get(f"/api/v1/companies/{company_id}", headers=alice)
    assert own.status_code == 200
    assert own.json()["name"] == "Alice Co"
    listed = client.get("/api/v1/companies", headers=alice).json()["items"]
    assert [c["id"] for c in listed] == [company_id]


def test_owner_can_update_and_delete_own_company(client: TestClient, db_session: Session) -> None:
    owner = _auth(_token_for(client, "owner@example.com"))
    company_id = client.post(
        "/api/v1/companies", json={"name": "Mine", "sector": "retail"}, headers=owner
    ).json()["id"]
    updated = client.put(f"/api/v1/companies/{company_id}", json={"name": "Renamed"}, headers=owner)
    assert updated.status_code == 200
    assert updated.json()["name"] == "Renamed"
    assert client.delete(f"/api/v1/companies/{company_id}", headers=owner).status_code == 204
    assert db_session.scalar(select(func.count()).select_from(Company)) == 0


def test_company_cannot_be_reassigned_to_another_owner_via_update(client: TestClient) -> None:
    owner = _auth(_token_for(client, "keeper@example.com"))
    company_id = client.post(
        "/api/v1/companies", json={"name": "Keep", "sector": "retail"}, headers=owner
    ).json()["id"]
    response = client.put(
        f"/api/v1/companies/{company_id}",
        json={"user_id": "11111111-1111-4111-8111-111111111111"},
        headers=owner,
    )
    assert response.status_code == 422


# --- Administrator provisioning ------------------------------------------------------------


def test_create_admin_creates_a_user_who_can_log_in(
    client: TestClient, db_session: Session
) -> None:
    admin = AuthService(db_session).create_admin("Admin@Example.com", PASSWORD)
    assert admin.role == "admin"
    assert admin.email == "admin@example.com"
    response = _login(client, "admin@example.com")
    assert response.status_code == 200
    assert response.json()["user"]["role"] == "admin"


def test_create_admin_refuses_to_take_over_an_existing_account(
    client: TestClient, db_session: Session
) -> None:
    # Anyone can pre-register the address an operator later intends to make admin.
    _register(client, "preregistered@example.com")
    with pytest.raises(AppError, match="already exists"):
        AuthService(db_session).create_admin("preregistered@example.com", OTHER_PASSWORD)
    user = db_session.scalar(select(User))
    assert user is not None
    assert user.role == "analyst"
    assert _login(client, "preregistered@example.com", PASSWORD).status_code == 200


def test_create_admin_promotes_existing_user_only_when_asked(
    client: TestClient, db_session: Session
) -> None:
    _register(client, "promote@example.com")
    AuthService(db_session).create_admin(
        "promote@example.com", OTHER_PASSWORD, promote_existing=True
    )
    assert _user_count(db_session) == 1
    assert _login(client, "promote@example.com", PASSWORD).status_code == 401
    promoted = _login(client, "promote@example.com", OTHER_PASSWORD)
    assert promoted.status_code == 200
    assert promoted.json()["user"]["role"] == "admin"


def test_create_admin_enforces_password_policy(db_session: Session) -> None:
    with pytest.raises(AppError):
        AuthService(db_session).create_admin("weak-admin@example.com", "weak")
    assert _user_count(db_session) == 0


def test_create_admin_cli_provisions_admin_in_an_isolated_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    db_url = f"sqlite:///{tmp_path / 'admin.db'}"
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")

    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("ABR_ADMIN_PASSWORD", PASSWORD)
    get_settings.cache_clear()
    reset_engine_cache()

    assert create_admin_main(["cli-admin@example.com"]) == 0
    output = capsys.readouterr().out
    assert "admin created: cli-admin@example.com" in output
    assert PASSWORD not in output

    # Re-running for an existing account refuses unless --promote is given.
    assert create_admin_main(["cli-admin@example.com"]) == 2
    assert "already exists" in capsys.readouterr().err
    assert create_admin_main(["cli-admin@example.com", "--promote"]) == 0
    assert "admin promoted: cli-admin@example.com" in capsys.readouterr().out

    monkeypatch.setenv("ABR_ADMIN_PASSWORD", "weak")
    assert create_admin_main(["other-admin@example.com"]) == 2
    err = capsys.readouterr().err
    assert "create_admin failed" in err
    assert "weak" not in err.replace("password must", "")


# --- Reviewer-driven hardening: throttle, timing, registration ----------------------------


def test_login_rejects_oversized_password_before_hashing(client: TestClient) -> None:
    response = _login(client, "big@example.com", "A1" + "a" * 5000)
    assert response.status_code == 422


def test_registration_is_throttled_per_client(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("REGISTER_IP_MAX_ATTEMPTS", "3")
    get_settings.cache_clear()
    for i in range(3):
        assert _register(client, f"reg{i}@example.com").status_code == 201
    blocked = _register(client, "reg-extra@example.com")
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "RATE_LIMITED"
    assert int(blocked.headers["Retry-After"]) >= 1


def test_registration_throttle_counts_duplicate_probes_too(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _register(client, "probe@example.com")
    monkeypatch.setenv("REGISTER_IP_MAX_ATTEMPTS", "2")
    get_settings.cache_clear()
    login_throttle.reset()
    from backend.app.rate_limit import register_throttle

    register_throttle.reset()
    assert _register(client, "probe@example.com").status_code == 422
    assert _register(client, "probe@example.com").status_code == 422
    assert _register(client, "probe@example.com").status_code == 429


def test_registration_hashes_before_checking_for_duplicates(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _register(client, "timing@example.com")
    calls: list[str] = []
    real_hash = auth_service.hash_password

    def counting_hash(password: str) -> str:
        calls.append(password)
        return real_hash(password)

    monkeypatch.setattr(auth_service, "hash_password", counting_hash)
    assert _register(client, "timing@example.com").status_code == 422  # duplicate
    assert _register(client, "timing-new@example.com").status_code == 201  # new
    assert calls == [PASSWORD, PASSWORD]  # same work for both outcomes


def test_ip_limit_can_be_disabled_for_deployments_that_hide_client_addresses(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LOGIN_IP_MAX_ATTEMPTS", "0")
    get_settings.cache_clear()
    for i in range(12):
        assert _login(client, f"nobody{i}@example.com").status_code == 401
