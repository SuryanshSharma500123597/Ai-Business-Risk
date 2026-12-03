# Security and Database Notes (Phase B)

Verified against the code in this working tree. Tests: `backend/tests/unit/test_security.py`,
`backend/tests/integration/test_auth_api.py`, `backend/tests/integration/test_migrations.py`.

## Required configuration

| Variable | Required | Notes |
|---|---|---|
| `JWT_SECRET_KEY` | **Yes** | At least 32 random characters. There is no default: the app refuses to start without it (`backend/app/main.py` lifespan -> `require_jwt_secret`). Generate with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Read through `Settings`, so a `.env` file works. Never commit it. |
| `DATABASE_URL` | Yes (prod) | PostgreSQL in deployment, SQLite for tests. |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | No | Default 60. `expires_in` in login responses follows it. |
| `PASSWORD_SCRYPT_LOG_N` | No | scrypt cost, default 16 (64 MiB per hash). Only lower it in test suites. |
| `LOGIN_MAX_ATTEMPTS`, `LOGIN_IP_MAX_ATTEMPTS`, `REGISTER_IP_MAX_ATTEMPTS`, `LOGIN_WINDOW_SECONDS` | No | Defaults 5 / 100 / 20 / 900. `0` disables a per-IP limit (see throttling caveats). |
| `ABR_ADMIN_PASSWORD` | No | Only read by `scripts/create_admin.py`; otherwise it prompts. |

`.env.example` lists these names with no secret values.

## Roles and administrators

- Public `POST /api/v1/auth/register` accepts only `email` and `password`. Any extra field (including `role`)
  is rejected with 422, and the created user is always `analyst`.
- The only way to get the `admin` role is the operator script, run on the server:

  ```bash
  python -m scripts.create_admin admin@example.com
  ```

  The password comes from `ABR_ADMIN_PASSWORD` or a no-echo prompt, never from the command line.
  If the email already belongs to a user the script **refuses**, because anyone can pre-register an address.
  Pass `--promote` only after verifying the account is the intended administrator's; it then grants the role and
  resets the password. Existing tokens are not revoked by either action.
- Admin-specific behaviour is small and deliberate *(corrected 2026-12-02; this section used to say there was
  none)*: an admin can read **every** audit entry (analysts see only the entries they caused) and may create
  a new version of a weight set they did not create. Company, analysis, scenario, stress-test, trace and
  progress access is strictly owner-scoped, admins included.

## Password storage

- New hashes: salted scrypt, `scrypt$logN$r$p$salt$hash` (N=2^16, r=8, p=2 by default).
- Standard library only (`hashlib.scrypt`), so no dependency was added. bcrypt is installed in the
  virtualenv but is not declared in `pyproject.toml` or the lock file, so it would not exist in the Docker
  image; Argon2id is not installed. Switching later is a small change because the stored format is versioned.
- Deviation from the specification (`docs/master-project-specification.md`, section 28, which says
  "bcrypt/argon2 via passlib"; the deviation is noted there). It is deliberate and was checked:
  - `passlib` 1.7.4 with the installed `bcrypt` 5.0.0 fails even for a short password. It first logs an
    `AttributeError` on `bcrypt.__about__`, then raises `ValueError: password cannot be longer than 72 bytes`
    from its own backend self-test.
  - `bcrypt` 5 rejects passwords longer than 72 bytes, while the API schema allows up to 128 characters.
  - `bcrypt`, `passlib` and `python-jose` are present in the virtualenv but are not declared in
    `pyproject.toml`, not imported anywhere in the project and not required by any installed package. They are
    leftovers, not dependencies.
- Existing legacy `sha256:salt:digest` hashes still verify and are replaced by scrypt on the user's next
  successful login (`needs_rehash`). No bulk migration is needed, and nothing is rehashed on a failed login.
  Users who never log in keep a legacy hash until they do.
- Placeholder users created by migration 0002 / the seed script use the unusable hash `!unusable`, which
  never verifies. Their `.invalid` email addresses also fail the API's email validation.

## Tokens

HS256 JWT, 60 minute default lifetime. Decoding rejects: wrong structure, bad signature, non-HS256 `alg`,
non-object payload, `type != access`, missing/non-string `sub`, non-numeric or boolean `exp`, expired tokens.
Padded base64url parts, non-finite `exp` and pathological nesting are rejected too. Malformed tokens and
non-UUID subjects return 401. A missing secret (or a whitespace-only one) is a server error, not a 401.
**Not implemented:** token revocation / logout, refresh tokens (a stolen token is valid until it expires).

## Login throttling and enumeration

- Login attempts are reserved atomically **before** the password is checked, per (client address, email) and per
  client address, in a sliding window (`backend/app/rate_limit.py`); a successful login refunds its slot. Parallel
  guesses therefore cannot exceed the limit. Registration is limited per client address (every attempt counts).
  Over the limit: HTTP 429 with `Retry-After` and error code `RATE_LIMITED`.
- The tracker is bounded (10,000 keys): expired keys are dropped first, then the least recently active one.
- **Client address caveat:** the limits use `request.client.host`. Behind Docker NAT on Docker Desktop, or behind
  a reverse proxy, that can be the gateway/proxy address for *every* client, which turns the per-IP limits into
  global ones (one attacker could lock everyone out for the window). Either let uvicorn see the real address
  (`--proxy-headers` with a specific `--forwarded-allow-ips`; never `*` unless the proxy overwrites client-supplied
  `X-Forwarded-For`), or set `LOGIN_IP_MAX_ATTEMPTS=0` and `REGISTER_IP_MAX_ATTEMPTS=0`. The per-(address,email)
  login limit still means an attacker sharing the visible address can lock a specific account for the window; that
  is inherent to account lockout.
- **Other limitations:** state is in process memory (resets on restart, not shared between workers/containers); a
  multi-instance deployment needs a shared store or a gateway-level limit.
- Login returns one generic error for unknown email and wrong password. Every failing password check costs about
  one scrypt hash, including unknown emails and legacy/unusable/corrupt hashes (`verify_password` spends a dummy
  hash when no real one ran), so response time does not reveal the account state. Emails are matched
  case-insensitively and stored lower-cased.
- Registration hashes the password before checking for a duplicate, so a duplicate costs the same time as a new
  account.
- **Known residual risk:** registration still returns a distinct "email already registered" error (422 vs 201), so
  account existence can be probed there within the throttle. Closing that needs a product decision (e.g. email
  verification). It does not echo the address.

## Database migrations

- Run before starting the API on every deploy: `alembic upgrade head`. `docker-compose.yml` now does this
  before `uvicorn`. Never run it against a production database without a backup.
- Migration 0002 adds `companies.user_id` (NOT NULL, FK to `users`, ON DELETE CASCADE). Existing companies are
  given to a placeholder owner `legacy-owner@abr.invalid`, created only if some company has no owner. An admin
  should reassign them afterwards. The downgrade drops the column and keeps the placeholder user.
- **The downgrade is lossy:** it drops `companies.user_id`, so ownership is discarded, and re-upgrading assigns every
  company to the legacy owner. Back up before downgrading.
- The backfill is plain conditional SQL, so it works on SQLite, and `alembic upgrade --sql` renders valid
  PostgreSQL (CAST to UUID, `ALTER COLUMN ... SET NOT NULL`). **Verified on a real PostgreSQL 18.3 server**
  (a throwaway cluster, see "PostgreSQL verification" below): empty and populated upgrade, downgrade and
  re-upgrade, plus the seed CLI and the auth/company code.

## PostgreSQL verification (27 checks, all passed)

Run once against a throwaway PostgreSQL 18.3 cluster created inside the project's `.tmp` folder (loopback
only, port 55432, no password, separate from any other server), using `.tmp/pg_migration_check.py`
(output in `.tmp/pg_migration_check.out`). Checked:

- Empty database: upgrade to head creates exactly the ORM tables with matching columns; `companies.user_id` is
  UUID NOT NULL with a `ON DELETE CASCADE` foreign key; no legacy owner is created; downgrade to base and
  re-upgrade work.
- Populated database (3 owner-less companies at revision 0001): upgrade creates exactly one legacy owner
  with an unusable hash, assigns all companies to it, keeps their ids and names; downgrade keeps the companies;
  re-upgrade reuses the single legacy owner.
- Application code on PostgreSQL: seed CLI migrates a fresh database and persists a company with its owner;
  registration (lower-cased email, scrypt hash, case-insensitive duplicate rejection), login, token
  validation, legacy-hash upgrade on login, owner-scoped company access, `create_admin` (including refusing an
  existing account), the `role` CHECK constraint, and `ON DELETE CASCADE` (deleting a user deletes their companies).

Not covered by this run: the pytest suite itself (its fixtures are SQLite), concurrent-write races such as two
simultaneous registrations of one address, and the `docker compose` command.

A role named `abr` exists on the machine's main server (port 5432) but lacks `CREATEDB`, so a database could not be
created there; nothing on that server was modified (only `pg_database`/`pg_roles` were read).
- Seeding (`scripts/seed_db.py`) now assigns a non-login owner (`seed-owner@abr.invalid`, or `--owner-email`).
  `save_company` requires an `owner_id`.
- All `CompanyService` methods now require `owner_id`; there is no unscoped access path in the API.
  **Caution for Phase E:** `data_engine.storage.load_company` / `save_company` are not owner-scoped (an idempotent
  save of an existing id ignores `owner_id`). Any future route or agent run that calls them must check ownership first.
- Not done: a unique index on `lower(email)` (would close the duplicate-case race at the database level and let
  lookups use an index; needs a migration that first resolves any mixed-case duplicates).

## Docker Compose

`docker-compose.yml` checks that `JWT_SECRET_KEY` is at least 32 characters, runs `alembic upgrade head`, then
starts uvicorn. The variable defaults to empty so `docker compose down`/`ps` still work when it is unset (the
container then exits with a clear message). The database port is published on `127.0.0.1` only. The compose
command was not executed here (no container run was performed).

## Additions since Phase B and the 2026-12-02 audit

Verified against the code and the test suite on 2026-12-02.

**Progress journal and SSE (Stage 4C).**
- `GET /analyses/{id}/progress` and `GET /analyses/{id}/events` use the same bearer token and owner check as every
  other analysis route; another user's id returns `404`, an unauthenticated call `401`. A token in the query
  string is not accepted.
- The SSE endpoint authenticates and checks ownership in one short database session, then holds no connection
  while streaming. It ends when the terminal event is delivered, when the client disconnects, or when the token
  expires (it first sends `auth_expired`). Each user may have 5 open streams **per process**.
- Event payloads hold names, counts and statuses only: no prompts, model output, scenario text or state values.

**Run limits (guardrail 13).** `RUN_BUDGET_TOKENS` (default 200000) and `RUN_TIMEOUT_SECONDS` (default 600) are
positive integers stored with each analysis. A stop is a structured `GUARDRAIL_BLOCKED` error and keeps the
partial trace. Providers that report no token usage are never limited by the token budget (usage is not
estimated). There is no cost ceiling.

**Startup recovery.** At startup every `pending` or `running` analysis is failed (`RUN_STATE_INVALID`) in one
transaction together with its `failed` journal event and the cancellation of its own run-origin scenarios
(corrected 2026-12-02: these were previously two transactions). Standalone scenarios are untouched and no
confirmation audit entry is written. Because it fails *all* unfinished analyses, it is unsafe with more than one
backend instance or with overlapping deployments.

**Known security gaps (audit 2026-12-02, none fixed by the documentation work).**

| Severity | Gap |
|---|---|
| Medium | No limit on concurrent analyses, or on standalone scenario translation and stress runs, per user or globally; registration is open and unverified |
| Medium | Throttling is in-process and keyed on the connecting address: behind a proxy that hides client addresses the per-IP limits become global (configure the proxy headers and trusted addresses, or disable the per-IP limits) |
| Medium | No security headers or Content-Security-Policy; the token lives in `sessionStorage` (no XSS sink was found in the frontend) |
| Medium | No server-side logout, token revocation or refresh tokens (tokens simply expire after 60 minutes) |
| Low | `/docs`, `/redoc` and `/openapi.json` are public; no request-body size limit in the application; default development database credentials appear in `backend/core/config.py` and `docker-compose.yml` |
| Info | `joblib.load` is used on local model artifacts by research code only (not on any request path) |

Not performed: dependency vulnerability scanning, penetration testing, HTTPS behaviour.
