# Troubleshooting

*Problems you are likely to meet, with fixes that match how this project is actually set up (verified
against the source on 2026-12-02). Commands are for Windows PowerShell from the project root with the
virtual environment active (`.\.venv\Scripts\Activate.ps1`). Never paste real keys, passwords or tokens
into issues or chats.*

## Contents

1. [Backend will not start](#1-backend-will-not-start)
2. [Frontend problems](#2-frontend-problems)
3. [Database connection](#3-database-connection)
4. [SQLite](#4-sqlite)
5. [PostgreSQL](#5-postgresql)
6. [Migrations](#6-migrations)
7. [Authentication](#7-authentication)
8. [API errors](#8-api-errors)
9. [Analyses that look stuck or fail](#9-analyses-that-look-stuck-or-fail)
10. [LLM provider configuration](#10-llm-provider-configuration)
11. [Missing model artifacts](#11-missing-model-artifacts)
12. [Port conflicts](#12-port-conflicts)
13. [Build and test failures](#13-build-and-test-failures)

## 1. Backend will not start

| Symptom | Cause | Fix |
|---|---|---|
| `JWT_SECRET_KEY must be set to a random value of at least 32 characters` | The app refuses to start without a signing key (there is no default) | Generate one: `python -c "import secrets; print(secrets.token_urlsafe(48))"`, put it in `.env` as `JWT_SECRET_KEY=...`, restart |
| `ModuleNotFoundError: No module named 'backend'` | Wrong folder or environment | `cd` to the project root, activate `.venv`, run `python -m pip install -e ".[dev]"`, then `uvicorn backend.app.main:app --reload` |
| `ImportError: email-validator is not installed` | The environment was built before 2026-12-03, when `email-validator` was added to `pyproject.toml` and `requirements-lock.txt` | Re-run `python -m pip install -e ".[dev]"` (or `python -m pip install -r requirements-lock.txt`), then start the backend again |
| `ImportError` for a package | Dependencies not installed in this environment | Activate `.venv` and re-run `python -m pip install -e ".[dev]"` |
| Connection error at start or on first request | The default `DATABASE_URL` points to a PostgreSQL server on `localhost:5432` | See [Database connection](#3-database-connection) |
| Log line `could not check for orphaned analyses (schema not migrated?)` | The tables do not exist yet | Run `alembic upgrade head` |

The settings file is `.env` in the project root (copy `.env.example`); environment variables override it.

## 2. Frontend problems

| Symptom | Fix |
|---|---|
| "Cannot reach the backend. Is the API running?" | Start the backend (`uvicorn backend.app.main:app --reload`). The Vite dev server proxies `/api` to `http://127.0.0.1:8000`; if the backend uses another port set `$env:ABR_BACKEND_URL = "http://127.0.0.1:8001"` before `npm run dev` |
| You are signed out unexpectedly | Tokens last 60 minutes, and restarting the backend with a different `JWT_SECRET_KEY` invalidates all tokens. Sign in again |
| `npm install` or build errors | The project was built with Node 24 and npm. Check `node --version`; delete `frontend\node_modules` and run `npm install` again |
| A page shows "analysis not found" for an id you copied | The record belongs to another account (the API deliberately answers 404) or was deleted |
| Live progress shows "Live streaming is unavailable..." | The stream failed three times, so the page switched to polling every 2 seconds. It still works. Causes: a proxy that buffers streaming responses, or a backend restart. Reload the page |
| Production build warns about chunks over 500 kB | Harmless: it is the charting library |

## 3. Database connection

The default `DATABASE_URL` is a PostgreSQL URL for a local database named `abr`. For quick local use
choose SQLite instead, in `.env`:

```text
DATABASE_URL=sqlite:///./abr_dev.db
```

then run `alembic upgrade head`. For PostgreSQL, create an empty database and a user first, then use
`postgresql+psycopg://USER:PASSWORD@localhost:5432/DBNAME`.
`docker compose up db` starts the PostgreSQL service defined in `docker-compose.yml`, but that stack has never
been run on the development machine, so check its logs yourself. The health endpoint
`GET /api/v1/health` returns an error when the database cannot be reached.

## 4. SQLite

- **`database is locked`**: SQLite allows one writer at a time. The app waits up to 30 seconds and uses
  write-ahead logging. Make sure only one backend process uses the file, and close tools (such as a database
  browser) that hold it open. Never delete the `-wal` or `-shm` files while the backend runs.
- **Use a file, not memory.** An in-memory URL (`sqlite://`) shares a single connection and is meant for tests
  only; never serve the API from it.
- Foreign keys are not enforced on SQLite, so the app deletes dependent rows explicitly. Do not delete rows
  by hand; use the API.
- SQLite is fine for one local user. For more users or real data use PostgreSQL.

## 5. PostgreSQL

| Symptom | Fix |
|---|---|
| `connection refused` | The server is not running or the port differs. Check the host and port in `DATABASE_URL` |
| `password authentication failed` | Wrong user or password in `DATABASE_URL`; the URL must not contain unescaped special characters |
| `relation "..." does not exist` | Migrations were not applied: `alembic upgrade head` |
| `FATAL: sorry, too many clients` / pool timeouts | Too many concurrent connections; the backend uses default pool sizes (5 plus 10 overflow). Lower concurrency or raise the server limit |
| Version questions | Tests ran on PostgreSQL 18.3; compose pins 16, which was not tested |

## 6. Migrations

- Apply: `alembic upgrade head`. Check: `alembic current` (the latest revision is `0006`).
- Roll back one step: `alembic downgrade -1`. **Back up first.** Downgrading `0002` is lossy (it drops company
  ownership), and downgrading `0006` deletes the progress journal. Never run migrations against a database
  you cannot restore.
- Alembic uses `DATABASE_URL` unless a URL is set in `alembic.ini`; make sure it points where you intend.
- "Can't locate revision": the database was created by a different version of the project. Use a fresh
  database or restore a matching code version.

## 7. Authentication

| Symptom | Fix |
|---|---|
| `422` on register: password rules | 8 to 128 characters with at least one uppercase letter, one lowercase letter and one digit |
| `429 RATE_LIMITED` on login or register | Five failed logins per address and email, or 20 registrations per address, within 15 minutes. Wait for the `Retry-After` seconds. Counters live in memory, so a backend restart clears them. Behind a proxy that hides client addresses these limits can become global |
| `401` on every request | Missing, malformed or expired token, or the signing key changed. Sign in again |
| Need an administrator | Run `python -m scripts.create_admin you@example.com` on the server (see `docs/SECURITY_AND_DATABASE_NOTES.md`) |

## 8. API errors

Every error has the shape `{"error": {"code", "message", "details"}}`.

| Code (HTTP) | Usual cause |
|---|---|
| `VALIDATION_ERROR` (422) | A field is missing, out of range or malformed; `details.errors` names the field |
| `NOT_FOUND` (404) | The id does not exist or belongs to another user |
| `DATA_COVERAGE_LOW` (409) | The company has no periods, or less than 70% of required data |
| `RUN_STATE_INVALID` (409) | The action does not fit the state: results requested before the run finished, confirming a scenario twice, cancelling an analysis that is running (only pending or paused ones can be cancelled) |
| `SCENARIO_OUT_OF_BOUNDS` (422) | A scenario value is more than 1.25 times beyond its allowed range |
| `GUARDRAIL_BLOCKED` (422) | A guardrail stopped the run, for example the token budget or time limit (see `details.rule`) |
| `RATE_LIMITED` (429) | Throttling, or more than 5 open progress streams for your account |
| `INTERNAL_ERROR` (500) | Unexpected failure; `details.correlation_id` is also in the server log |

## 9. Analyses that look stuck or fail

- **Stays `running` with a "paused" message:** a text scenario is waiting for you. Open the analysis's
  Scenario lab tab and confirm or cancel it, or cancel the analysis.
- **Failed with "the server restarted while this analysis was in progress":** the backend restarted mid-run.
  Runs do not survive restarts; start a new one.
- **Failed with `token budget exhausted` or `run time limit`:** guardrail 13. The limits are
  `RUN_BUDGET_TOKENS` (default 200000) and `RUN_TIMEOUT_SECONDS` (default 600) in `.env`.
- **`needs_review`:** not an error. A guardrail or human-review trigger fired; open the Trace tab to see which.
- **No report, mitigations or stress data:** these exist only for runs that include a scenario.
- **Specialist commentary missing:** the LLM was unavailable (see below); scores are unaffected.

## 10. LLM provider configuration

The LLM is optional. `GET /api/v1/health` shows `"llm": "configured"` or `"not_configured"`.

| Setting | Notes |
|---|---|
| `LLM_PROVIDER` | `gemini` (default), `openai`, `ollama`, `glm` (legacy) or `anthropic` (accepted, but no client exists, so it behaves as not configured) |
| `GEMINI_API_KEY` and `GEMINI_MODEL` | Both are required for Gemini; the model id has **no default** and must be an id your key can use. Keep the key in `.env` or your shell only |
| `OPENAI_API_KEY` / `GLM_API_KEY` | The key for the chosen provider |
| `GEMINI_BASE_URL` | Optional. Defaults to `https://generativelanguage.googleapis.com/v1beta/openai` |
| `LLM_AGENT_COMMENTARY` | Default `false`: only scenario translation calls the LLM, because supervisor and specialist commentary is displayed nowhere. `python -m scripts.check_gemini` verifies the key, model id and one request |
| `GLM_BASE_URL`, `GLM_MODEL` | Legacy GLM endpoint and model name |
| `OLLAMA_BASE_URL` | Required when the provider is `ollama` |

If the provider is unreachable or returns an error (requests time out after 30 seconds), the affected step is
recorded as degraded and the run continues. Plain-English scenarios need an LLM; presets and custom parameters do
not. Provider error text is never returned in API responses.

## 11. Missing model artifacts

The web app needs **no** model files: the Isolation Forest is fitted for each run. The HGB research model
(`data/models/hgb_uci/hist_gradient_boosting_model.joblib`) is git-ignored and used only by research code;
the app does not load it. Regenerating it requires the research dataset and the research pipeline
(`python -m backend.external_data.hgb_uci_pipeline`); do that only for research work, and never edit the frozen protocol documents.

## 12. Port conflicts

```powershell
Get-NetTCPConnection -LocalPort 8000 -State Listen | Select-Object OwningProcess
Get-Process -Id <OwningProcess>
```

Start the backend elsewhere with `uvicorn backend.app.main:app --port 8001` and tell Vite where to find it
(`$env:ABR_BACKEND_URL = "http://127.0.0.1:8001"`). Run the frontend on another port with
`npm run dev -- --port 5174`. Port 5432 belongs to PostgreSQL.

## 13. Build and test failures

| Command | Notes |
|---|---|
| `python -m pytest backend -q` | Runs on in-memory or temporary SQLite databases. Takes a few minutes. Failures that mention a missing `.env` or secret are not expected: tests set what they need |
| PostgreSQL integration tests | Not part of the default run. They need a disposable PostgreSQL database and a test plugin that is not in the repository |
| `ruff check backend scripts` and `mypy` | Both should report no problems |
| `cd frontend; npm test` | Vitest, 94 tests |
| `npx tsc --noEmit` and `npx eslint .` | Type and lint checks |
| `npm run build` | Writes `frontend\dist`; type-checks first |
| Postman collection | `scripts\run_postman.ps1` starts an isolated test server and fetches Newman 6.2.1 on demand with `npx` (needs network access); see `docs/postman/README.md` |

If a test fails only on your machine, run it alone with `python -m pytest path\to\test_file.py::test_name -q`
and read the first error, not the last.
