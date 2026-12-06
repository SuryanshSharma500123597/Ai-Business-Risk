# Windows startup guide and faculty demo checklist

*Written 2026-12-03 for Windows PowerShell 5.1. Every command, port and URL below was run against this
repository on that day unless it is marked "not run". The demo uses the **disposable SQLite database**
`.tmp\demo\abr_demo.db`; the PostgreSQL database `abr` is **not used and was not migrated** (it is still at
revision 0002 while the code expects 0006).*

## Contents

1. [Quick start (one command)](#1-quick-start-one-command)
2. [What you need](#2-what-you-need)
3. [Ports and URLs](#3-ports-and-urls)
4. [Manual start, in two windows](#4-manual-start-in-two-windows)
5. [Configuration](#5-configuration)
6. [Database](#6-database)
7. [LLM (optional)](#7-llm-optional)
8. [Health checks](#8-health-checks)
9. [Shutdown](#9-shutdown)
10. [Common errors](#10-common-errors)
11. [Faculty demo checklist](#11-faculty-demo-checklist)
12. [What is and is not working today](#12-what-is-and-is-not-working-today)

## 1. Quick start (one command)

```powershell
cd "<project folder>"
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start_demo.ps1
```

Success looks like this (the script stops at the first problem and starts nothing further):

```text
Database: SQLite <project folder>\.tmp\demo\abr_demo.db (revision 0006)
Backend  : http://127.0.0.1:8000  health={"status":"ok","db":true,"llm":"not_configured","version":"0.1.0"}
Frontend : http://localhost:4173  (proxy to backend OK)
Running. Stop with: .\scripts\start_demo.ps1 -Stop
```

Then open **http://localhost:4173** in a browser. Both servers run hidden in the background; their logs are
`.tmp\demo\backend.out.log`, `backend.err.log`, `frontend.out.log` and `frontend.err.log`.

What `scripts\start_demo.ps1` does: checks the virtual environment, the built frontend and the database file; points
`DATABASE_URL` at the SQLite file **for that run only** (your `.env` is not edited); refuses to start unless the
database is at revision 0006 (it only reads it); refuses to start if port 8000 or 4173 is taken; starts the
backend and the frontend; checks `/api/v1/health` directly and through the frontend's proxy. It never runs a
migration and never touches PostgreSQL.

## 2. What you need

| Item | This machine | Check |
|---|---|---|
| Windows PowerShell 5.1 | yes | `$PSVersionTable.PSVersion` |
| Python 3.12 virtual environment | `.venv` (Python 3.12.10) | `.\.venv\Scripts\python.exe --version` |
| Backend packages | installed in `.venv` | `.\.venv\Scripts\python.exe -m pip check` should say "No broken requirements found." |
| Node.js 24 and npm | Node v24.20.0, npm 12.0.2 | `node --version` |
| Frontend packages | `frontend\node_modules` present | `Test-Path frontend\node_modules` |
| Built frontend | `frontend\dist` (current) | `Test-Path frontend\dist\index.html` |
| `.env` with `JWT_SECRET_KEY` | present | the backend refuses to start without a secret of at least 32 characters |

If you need to rebuild from scratch: `py -3.12 -m venv .venv`, `.\.venv\Scripts\Activate.ps1`,
`python -m pip install -e ".[dev]"` (or `python -m pip install -r requirements-lock.txt`), then
`cd frontend; npm install; npm run build`. These were **not** re-run on 2026-12-03; the existing environment
was used and left unchanged.

## 3. Ports and URLs

| What | URL | Notes |
|---|---|---|
| Application (use this) | http://localhost:4173 | `vite preview`, serves the built app and proxies `/api` to the backend |
| Backend API | http://127.0.0.1:8000/api/v1 | bound to the local machine only |
| Health | http://127.0.0.1:8000/api/v1/health | also http://localhost:4173/api/v1/health through the proxy |
| API documentation | http://127.0.0.1:8000/docs | Swagger UI |
| Frontend dev server (optional) | http://localhost:5173 | `npm run dev`; not needed for the demo and not run on 2026-12-03 |
| PostgreSQL | localhost:5432 | not used by the demo |

## 4. Manual start, in two windows

These are the commands the script runs. Window 1, backend:

```powershell
cd "<project folder>"
.\.venv\Scripts\Activate.ps1
$env:DATABASE_URL = "sqlite:///.tmp/demo/abr_demo.db"
python -c "from backend.core.config import get_settings; print(get_settings().database_url.split(':')[0])"
uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

The `python -c` line must print `sqlite`. If it prints anything else, **stop**: the backend would use PostgreSQL.
Success line: `Uvicorn running on http://127.0.0.1:8000`.

Window 2, frontend:

```powershell
cd "<project folder>\frontend"
npm run preview -- --host 127.0.0.1 --configLoader runner
```

Success line: `Local: http://127.0.0.1:4173/`. Vite prints a notice that the `runner` config loader is deprecated;
it is harmless and keeps Vite from writing a temporary file into `frontend\`. (If port 8000 is not the backend, set
`$env:ABR_BACKEND_URL = "http://127.0.0.1:<port>"` first.)

## 5. Configuration

Settings come from environment variables, then from `.env` in the project root. Names only (never paste values into
chats or commits):

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Database. The demo script sets it to the SQLite file for its own run |
| `JWT_SECRET_KEY` | Signing key, required, at least 32 characters. Generate one with `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | Login lifetime, default 60 |
| `LLM_PROVIDER`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_BASE_URL` | Optional LLM, see section 7 |
| `RUN_BUDGET_TOKENS`, `RUN_TIMEOUT_SECONDS` | Per-analysis limits (200000 tokens, 600 s) |
| `LLM_TIMEOUT_SECONDS`, `LLM_MAX_RETRIES`, `LLM_RETRY_BACKOFF_SECONDS` | Optional LLM request limits (30 s, 2 retries, 2 s) |
| `LLM_AGENT_COMMENTARY` | `true` to also ask the model for supervisor and specialist commentary; default off |
| `LOG_LEVEL` | Logging level |
| `ABR_BACKEND_URL` | Frontend only: where `/api` is proxied, default `http://127.0.0.1:8000` |

## 6. Database

**Demo database (used today).** `.tmp\demo\abr_demo.db`, SQLite, revision 0006 (22 tables plus `alembic_version`).
It already holds the test data created while verifying the application (see section 12). To check it without
changing anything:

```powershell
.\.venv\Scripts\python.exe -c "import sqlite3,pathlib; c=sqlite3.connect(pathlib.Path('.tmp/demo/abr_demo.db').resolve().as_uri()+'?mode=ro', uri=True); print(c.execute('select version_num from alembic_version').fetchone()[0])"
```

It must print `0006`. To start from an empty demo database instead, move or delete the file yourself, then (with
`DATABASE_URL` set to a new SQLite path as in section 4) run `alembic upgrade head`. That is a
database-creating step, so it was not done.

**PostgreSQL `abr` (not used today).** The service is `postgresql-x64-18` (`Get-Service postgresql-x64-18`; starting
it needs an elevated PowerShell: `Start-Service postgresql-x64-18`). The database is at revision `0002`; the code
needs `0006`. Until it is migrated, registration, company creation and analyses fail against it. The migration was
previewed offline: it only creates 13 tables, adds columns to tables created in the same run, and changes none of
your existing rows. A backup exists at `.tmp\db-backup\abr_before_migration.backup`. Upgrading needs your explicit
decision: `alembic upgrade head` with `DATABASE_URL` pointing at `abr` (not run).

## 7. LLM (optional)

The LLM is not needed for any score, scenario preset, stress test or report. With no provider the dashboard says
so, specialist steps are marked degraded, and typing a plain-English scenario returns `409` (unavailable) rather
than inventing a scenario. This was verified on 2026-12-03.

Gemini is the primary provider. Put these in `.env` yourself (never in the frontend, never in Git):

```text
LLM_PROVIDER=gemini
GEMINI_API_KEY=<your Google AI Studio key>
GEMINI_MODEL=<model id, for example the one you tested in AI Studio>
```

Then check them against the real API (the key is never printed), and restart the demo:

```powershell
python -m scripts.check_gemini
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start_demo.ps1 -Stop
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start_demo.ps1
```

The check asks Google which models your key can use and stops if `GEMINI_MODEL` is not one of them; it never
substitutes another model. There is **no default model id**.

**Tested live on 2026-12-03 with `gemini-4-hydrogen`:** the model is listed for the key; chat requests, scenario
translation, confirmation, a stress test on the translated scenario and a paused run all worked. Google was
often busy, though: many requests returned HTTP 503 ("high demand") or took longer than the application's
30-second limit (in one sample of six, one succeeded). The app then says translation is unavailable and invents
nothing. **For the demo, treat the plain-English box as optional** and be ready to use the form or a preset.

Retries were added after that test: a busy or timed-out request is now tried again after 2 s and 8 s before
the app reports it as unavailable, so a failing request can take about 100 s with the default settings. This
has been tested with mocked responses only, not against Google.

With Gemini configured, the LLM is called for **scenario translation** (plain English to bounded parameters, which
you confirm before anything runs) and for the **plain-language explanation** when you press *Explain these
results*. The explanation has been tested with mocks only, not against Google. Supervisor and specialist
commentary is off unless `LLM_AGENT_COMMENTARY=true`. Gemini never computes or changes a score.

## 8. Health checks

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health    # {"status":"ok","db":true,"llm":"not_configured","version":"0.1.0"}
Invoke-RestMethod http://localhost:4173/api/v1/health    # same answer through the frontend proxy
(Invoke-WebRequest http://localhost:4173/ -UseBasicParsing).StatusCode   # 200
```

## 9. Shutdown

```powershell
cd "<project folder>"
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start_demo.ps1 -Stop
```

It stops only the two processes it started (and their children) and reports each. Checked: afterwards nothing
listens on 8000 or 4173. If you started the servers by hand, close those two PowerShell windows (Ctrl+C).

## 10. Common errors

| Message or symptom | Cause and fix |
|---|---|
| `ERROR: demo database is at revision ..., expected 0006` | Wrong or old database file; the script starts nothing. Use the file in section 6 |
| `ERROR: port 8000 is already in use` | Something else (or a manually started backend) holds it. `Get-NetTCPConnection -State Listen -LocalPort 8000` shows the process id. Stop that, or `-Stop` if it is this demo |
| `ERROR: ... PID file exists` | The demo may already be running. Run `-Stop` first |
| `JWT_SECRET_KEY must be set to a random value of at least 32 characters` | `.env` is missing the secret. Generate one (section 5) and put it in `.env` |
| `ImportError: email-validator is not installed` | An environment built before 2026-12-03. Re-run `python -m pip install -r requirements-lock.txt` |
| Browser shows "Cannot reach the backend" | Backend not running or on another port. Check section 8 |
| Frontend page loads but every call fails with 401 | Signed out or the signing key changed. Sign in again |
| `429 RATE_LIMITED` on login | 5 failed logins in 15 minutes. Wait, or restart the backend (the counters are in memory) |
| Registration or company creation fails with HTTP 500 | The backend is pointed at PostgreSQL `abr` (revision 0002). Use the SQLite demo database |
| Vite exits immediately when started hidden | It needs `CI=true` when it has no console; the script sets it |

More: [TROUBLESHOOTING.md](TROUBLESHOOTING.md).

## 11. Faculty demo checklist

**Before (5 minutes).**
- [ ] After any code change: rebuild (`npm --prefix frontend run build`), then stop and start the demo. A backend
      that is already running keeps the old code.
- [ ] `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start_demo.ps1` ends with `Running.`
- [ ] http://localhost:4173 shows the sign-in page.
- [ ] Sign in. A verification account exists in the demo database; its email and generated password are in
      `.tmp\demo\demo_credentials.txt` (git-ignored). Registering a new account on the page also works and shows
      that step: passwords need 8 to 128 characters with an uppercase letter, a lowercase letter and a digit.

**Sequence (about 10 minutes).**
1. **Dashboard.** Counts, latest score per company. Say that every score comes from the deterministic engine, not from an LLM.
2. **Companies > Generate synthetic company.** Example that was run: name `Sunrise Retail Pvt Ltd (stressed)`,
   Retail, INR, Medium, Stressed, Monthly, 24 periods, seed 1001. The page shows 24 stored periods and data coverage
   (100% required, 95.8% optional).
3. **Start an analysis** with *Run a preset scenario* > Combined Stress, and **click** the Isolation Forest
   checkbox. Watch the live progress. Result observed: composite **47.3, Moderate**; Financial Strength **81.5,
   Critical**; every number is traceable to a metric.
4. **Results page.** Dimension profile, top risk factors, weight sensitivity, three mitigation candidates marked
   "Numbers verified", and the report with its numeric-verification result ("Verified").
5. **Anomalies (Isolation Forest, experimental).** Observed for this company: 3 flagged months (2023-11-30,
   2024-03-31, 2024-07-31) with their top drivers. Say clearly that it is experimental and never changes the score.
6. **Explanations tab.** Specialist findings with evidence and missing data; press **Explain these results** (without an LLM
   it is labelled as written by the application). Layer 1 is exact; two further layers say they are not built.
7. **Stress testing tab > Run stress test.** Baseline vs stressed, KPI table, EBITDA bridge, threshold breaches
   (observed: 3 breaches for combined_stress). Below it, run one **what-if** (for example operating
   expenses -6) and one **smallest change**; say both are simulations.
   Optional extra: **Companies > Enter company data manually** to show hand entry and review.
8. **Scenario Lab.** Build a custom scenario with the form. Optionally try *Describe in words* (Gemini); if it says
   translation is unavailable, Google is busy: use the form and move on.
9. **Trace tab** (16 steps, 0 LLM calls today), **company page** (analysis history) and **Audit** (who did what).

**Known limitations to say out loud.**
- Gemini only translates plain-English scenarios and explains computed figures, and it may be busy.
- A new analysis of monthly or quarterly data uses the latest twelve months; with less history those indicators
  are left out and marked as limited data. Analyses made earlier keep their old figures and notice.
- The risk page can show a critical DSCR while the stress test shows no baseline breach: the two use
  different definitions.
- Anomaly detection is experimental, off by default and tested on synthetic data only.
- The application is not deployed; PostgreSQL and the Postman collection were not verified for this version.
- HGB is research only (section 12). Isolation Forest is the only ML model in the live path.
- At least 8 of 40 metrics are unevaluable in live runs because the app fetches no market or macro data, so the
  Market, Credit and Macro scores are partial.
- Scores are engineering thresholds, not calibrated probabilities. Decision support, not financial advice.
- Single user, single backend process, SQLite demo database.

**After.** `.\scripts\start_demo.ps1 -Stop`.

**If something fails live.** Reload the page; check section 8; restart with `-Stop` then the start command. The
deterministic analysis, stress test and history do not depend on the LLM.

## 12. What is and is not working today

Tested on 2026-12-03 against the running application (real backend, real SQLite database, real browser).
Core rows were first checked with no LLM configured; Gemini rows were added later the same day:

| Feature | Status | Evidence |
|---|---|---|
| Backend, frontend, proxy, health | WORKING | health ok; page 200; proxy ok; stop and restart tested |
| Authentication (register, login, token, 401, wrong password) | WORKING | API script and the real sign-in form |
| Company creation (synthetic) | WORKING | through the real form and the API |
| Manual company and monthly data entry | WORKING | added later on 2026-12-03: 12 months entered in the browser, then analysis and stress test (temporary SQLite database, no LLM) |
| Risk analysis, composite, 7 dimensions, factors, sensitivity | WORKING | UI and API, same numbers |
| Isolation Forest (the live ML model) | WORKING | 3 flagged months with drivers; composite unchanged |
| Scenario preset run, mitigations, report, numeric verifier | WORKING | report "Verified" |
| Stress test (UI and API), persisted and re-readable | WORKING | 3 breaches for combined_stress |
| Progress journal, SSE replay | WORKING | 22 events persisted; replay returned 200 |
| Persistence and history across a restart | WORKING | data, analyses, stress test, anomalies read back |
| Plain-English scenarios (Gemini) | PARTIALLY WORKING | succeeded through the API; failed twice in the browser while Google answered "busy"; the app reports it and carries on |
| Supervisor and specialist commentary | OFF BY DESIGN | shown nowhere, so no LLM calls are made for it (`LLM_AGENT_COMMENTARY`) |
| Specialist findings with evidence | WORKING | final browser pass, no LLM |
| Plain-language explanation | FALLBACK ONLY VERIFIED | application text without an LLM; the Gemini path is tested with mocks only |
| What-if and minimum change | WORKING | final browser pass |
| HGB bankruptcy model in the analysis | NOT INTEGRATED | see below |
| PostgreSQL `abr` | NOT USABLE until migrated | revision 0002 of 0006 |

**HGB (HistGradientBoosting): research only, not integrated.** Integration remains an outstanding requirement. The
exact blockers, from `docs/ml-engine/feature-compatibility.md` and the model artifact metadata:
1. The saved artifact expects **94** UCI features (not 95); its decision threshold is 0.0415 (0.041514...).
2. The definitions and scaling of those 94 columns are undocumented and the data is visibly rescaled, so no valid
   mapping from the application's data exists. The application computes 27 different features.
3. The documented rules forbid synthetic features, zero-filling and arbitrary imputation. The documented behaviour
   when features are missing is `status: "insufficient_features"`, `unavailable: true`.
4. The frozen V4FinBench protocol (HGB-Distress) is a different, untrained model; execution (PF-8) and production
   integration are not authorised.
5. Integration also needs a graph node, a state field (the state contract is frozen), storage for the result
   (a migration) and an API field, each with tests. Nothing in the workflow calls the HGB loader today.
