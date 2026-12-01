"""Run the migrations and auth/seed code against a throwaway PostgreSQL cluster.

Target: 127.0.0.1:55432 (a cluster created under <repo>\\.tmp; trust auth, loopback only).
Refuses to run against any other host/port.
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

import psycopg
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

HOST, PORT, USER = "127.0.0.1", 55432, "abr_test"
ROOT = Path(__file__).resolve().parents[1]
RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""), flush=True)


def url(db: str) -> str:
    return f"postgresql+psycopg://{USER}@{HOST}:{PORT}/{db}"


def create_db(db: str) -> None:
    with psycopg.connect(host=HOST, port=PORT, user=USER, dbname="postgres", autocommit=True) as c:
        c.execute(f'CREATE DATABASE "{db}"')


def cfg(db: str) -> Config:
    c = Config(str(ROOT / "alembic.ini"))
    c.set_main_option("sqlalchemy.url", url(db))
    return c


def insert_pre_0002_companies(db: str, n: int) -> list[uuid.UUID]:
    companies = sa.table(
        "companies",
        sa.column("id", sa.Uuid()), sa.column("name", sa.Text()), sa.column("sector", sa.Text()),
        sa.column("currency", sa.Text()), sa.column("data_origin", sa.Text()),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    ids = [uuid.uuid4() for _ in range(n)]
    now = datetime.now(UTC)
    eng = create_engine(url(db))
    with eng.begin() as conn:
        for i, cid in enumerate(ids):
            conn.execute(sa.insert(companies).values(
                id=cid, name=f"Legacy Co {i}", sector="manufacturing", currency="INR",
                data_origin="synthetic", created_at=now, updated_at=now))
    eng.dispose()
    return ids


def scalar(db: str, sql: str, **params: object) -> object:
    eng = create_engine(url(db))
    try:
        with eng.connect() as conn:
            return conn.execute(sa.text(sql), params).scalar_one()
    finally:
        eng.dispose()


def main() -> int:
    assert HOST == "127.0.0.1" and PORT == 55432
    with psycopg.connect(host=HOST, port=PORT, user=USER, dbname="postgres") as c:
        version = c.execute("select version()").fetchone()[0]
    print("server:", version[:48])

    from backend.database.models import Base

    # ---- A. empty database -------------------------------------------------------------
    create_db("abr_migtest_empty")
    command.upgrade(cfg("abr_migtest_empty"), "head")
    eng = create_engine(url("abr_migtest_empty"))
    insp = inspect(eng)
    tables = set(insp.get_table_names())
    expected = set(Base.metadata.tables) | {"alembic_version"}
    check("A1 empty upgrade creates exactly the model tables", tables == expected,
          f"missing={expected - tables} extra={tables - expected}")
    cols_ok = all(
        {c["name"] for c in insp.get_columns(t)} == set(tbl.columns.keys())
        for t, tbl in Base.metadata.tables.items()
    )
    check("A2 migrated columns match the ORM models", cols_ok)
    uid = {c["name"]: c for c in insp.get_columns("companies")}["user_id"]
    check("A3 companies.user_id is NOT NULL, type UUID", uid["nullable"] is False and "UUID" in str(uid["type"]).upper(),
          str(uid["type"]))
    fks = [fk for fk in insp.get_foreign_keys("companies") if fk["constrained_columns"] == ["user_id"]]
    check("A4 FK companies.user_id -> users.id ON DELETE CASCADE",
          len(fks) == 1 and fks[0]["referred_table"] == "users"
          and (fks[0].get("options") or {}).get("ondelete", "").upper() == "CASCADE", str(fks))
    check("A5 empty upgrade creates no legacy owner",
          scalar("abr_migtest_empty", "select count(*) from users") == 0)
    eng.dispose()
    command.downgrade(cfg("abr_migtest_empty"), "base")
    eng = create_engine(url("abr_migtest_empty"))
    check("A6 downgrade to base leaves only alembic_version",
          set(inspect(eng).get_table_names()) == {"alembic_version"})
    eng.dispose()
    command.upgrade(cfg("abr_migtest_empty"), "head")
    check("A7 re-upgrade from scratch succeeds", scalar("abr_migtest_empty", "select version_num from alembic_version") == "0002")

    # ---- B. populated database ---------------------------------------------------------
    create_db("abr_migtest_populated")
    command.upgrade(cfg("abr_migtest_populated"), "0001")
    ids = insert_pre_0002_companies("abr_migtest_populated", 3)
    command.upgrade(cfg("abr_migtest_populated"), "head")
    db = "abr_migtest_populated"
    check("B1 legacy owner created exactly once",
          scalar(db, "select count(*) from users where email = 'legacy-owner@abr.invalid'") == 1)
    check("B2 all 3 pre-existing companies kept and owned by the legacy owner",
          scalar(db, "select count(*) from companies c join users u on u.id = c.user_id "
                     "where u.email = 'legacy-owner@abr.invalid'") == 3
          and scalar(db, "select count(*) from companies") == 3)
    check("B3 no company has a NULL owner", scalar(db, "select count(*) from companies where user_id is null") == 0)
    check("B4 company ids and names preserved",
          scalar(db, "select count(*) from companies where id = any(:ids) and name like 'Legacy Co %'",
                 ids=[str(i) for i in ids]) == 3)
    stored_hash = scalar(db, "select password_hash from users where email = 'legacy-owner@abr.invalid'")
    from backend.app.security import verify_password
    check("B5 legacy owner password hash is unusable", stored_hash == "!unusable" and not verify_password("x", str(stored_hash)))
    command.downgrade(cfg(db), "0001")
    eng = create_engine(url(db))
    check("B6 downgrade keeps the companies, drops user_id",
          scalar(db, "select count(*) from companies") == 3
          and "user_id" not in {c["name"] for c in inspect(eng).get_columns("companies")})
    eng.dispose()
    command.upgrade(cfg(db), "head")
    check("B7 re-upgrade reuses the legacy owner (still exactly one) and re-owns all companies",
          scalar(db, "select count(*) from users") == 1
          and scalar(db, "select count(*) from companies where user_id is null") == 0)

    # ---- C. real app code on PostgreSQL ------------------------------------------------
    create_db("abr_migtest_app")
    app_url = url("abr_migtest_app")
    os.environ["DATABASE_URL"] = app_url
    os.environ.setdefault("JWT_SECRET_KEY", "pg-check-" + uuid.uuid4().hex + uuid.uuid4().hex)
    os.environ.setdefault("PASSWORD_SCRYPT_LOG_N", "10")
    from backend.core.config import get_settings
    from backend.database.session import get_session_factory, reset_engine_cache
    get_settings.cache_clear()
    reset_engine_cache()

    from scripts.generate_company import main as generate_main
    from scripts.seed_db import main as seed_main

    sample = ROOT / ".tmp" / "pg_check_company.json"
    check("C1 generate sample company", generate_main(["--seed", "7", "--periods", "12", "--output", str(sample)]) == 0)
    check("C2 seed CLI migrates a fresh PostgreSQL DB and persists a company (with owner)",
          seed_main([str(sample), "--database-url", app_url]) == 0)
    check("C3 seed created one non-login owner and one company with 12 periods",
          scalar("abr_migtest_app", "select count(*) from users where email = 'seed-owner@abr.invalid'") == 1
          and scalar("abr_migtest_app", "select count(*) from companies") == 1
          and scalar("abr_migtest_app", "select count(*) from financial_periods") == 12)

    from backend.app.services.auth import AuthService
    from backend.app.services.companies import CompanyService
    from backend.core.errors import AppError

    with get_session_factory()() as s:
        auth = AuthService(s)
        alice = auth.register("Alice@Example.com", "Str0ngPassw0rd")
        bob = auth.register("bob@example.com", "Str0ngPassw0rd")
        check("C4 register stores lower-cased email and scrypt hash on PostgreSQL",
              alice.email == "alice@example.com" and alice.password_hash.startswith("scrypt$") and alice.role == "analyst")
        try:
            auth.register("ALICE@example.com", "Str0ngPassw0rd")
            dup = False
        except AppError:
            dup = True
        check("C5 case-insensitive duplicate rejected (lower(email) lookup on PostgreSQL)", dup)
        user, token = auth.login("alice@EXAMPLE.com", "Str0ngPassw0rd")
        check("C6 login + token validation roundtrip", auth.get_current_user(token).id == alice.id and user.id == alice.id)

        # legacy sha256 hash is upgraded on login (real UPDATE on PostgreSQL)
        import hashlib
        salt = "legacy"
        legacy = f"sha256:{salt}:{hashlib.sha256((salt + 'Str0ngPassw0rd').encode()).hexdigest()}"
        carol = auth.register("carol@example.com", "Str0ngPassw0rd")
        carol.password_hash = legacy
        s.commit()
        auth.login("carol@example.com", "Str0ngPassw0rd")
        s.refresh(carol)
        check("C7 legacy hash upgraded to scrypt on login", carol.password_hash.startswith("scrypt$"))

        svc = CompanyService(s)
        company = svc.create_company("Alice Co", "manufacturing", owner_id=alice.id)
        check("C8 owner can read; other user gets None",
              svc.get_company(str(company.id), alice.id) is not None and svc.get_company(str(company.id), bob.id) is None)
        check("C9 other user cannot delete", svc.delete_company(str(company.id), bob.id) is False
              and svc.get_company(str(company.id), alice.id) is not None)

        admin = auth.create_admin("admin@example.com", "Str0ngPassw0rd")
        check("C10 create_admin works on PostgreSQL", admin.role == "admin")
        try:
            auth.create_admin("alice@example.com", "Str0ngPassw0rd")
            refused = False
        except AppError:
            refused = True
        check("C11 create_admin refuses to take over an existing account", refused and auth.get_by_email("alice@example.com").role == "analyst")

        # role CHECK constraint enforced by PostgreSQL
        from sqlalchemy.exc import IntegrityError
        from backend.database.models import User
        s.add(User(email="bad-role@example.com", password_hash="x", role="superuser"))
        try:
            s.commit()
            role_ck = False
        except IntegrityError:
            s.rollback()
            role_ck = True
        check("C12 role CHECK constraint rejects unknown roles", role_ck)

        # ON DELETE CASCADE really cascades: deleting a user deletes their companies
        s.delete(alice)
        s.commit()
        check("C13 deleting a user cascades to their companies",
              scalar("abr_migtest_app", "select count(*) from companies where name = 'Alice Co'") == 0)
    reset_engine_cache()

    failed = [r for r in RESULTS if not r[1]]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
