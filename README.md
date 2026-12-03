# AI Business Risk

**An explainable business-risk and stress-testing platform: a deterministic financial risk engine,
a guarded multi-agent workflow, and a live web app, built so every number can be traced and audited.**

> **Decision-support tool, not investment or financial advice.** Scores are engineering thresholds,
> not statistically calibrated probabilities. Everything in this README was checked against the
> source code and test runs on **2026-12-02 and 2026-12-03**; see [Verification](#testing-and-verification) for what
> was and was not verified.

## Contents

1. [What it is and why it exists](#what-it-is-and-why-it-exists)
2. [Features](#features)
3. [Architecture](#architecture)
4. [Technology stack](#technology-stack)
5. [Repository layout](#repository-layout)
6. [Machine learning](#machine-learning)
7. [Backend and API](#backend-and-api)
8. [Frontend](#frontend)
9. [Testing and verification](#testing-and-verification)
10. [Installation and setup (Windows PowerShell)](#installation-and-setup-windows-powershell)
11. [Deployment](#deployment)
12. [Limitations and roadmap](#limitations-and-roadmap)
13. [Documentation index](#documentation-index)

## What it is and why it exists

Small and mid-sized businesses (and students studying finance) rarely get a transparent answer to
*"how risky is this company, why, and what happens if things go wrong?"* Black-box scores are hard
to trust; spreadsheets are slow and error-prone; and language models alone can invent numbers.

AI Business Risk answers three questions for a company's financial statements:

1. **How risky is the company today?** A deterministic engine scores 40 financial metrics grouped
   into 7 risk dimensions and combines them into a 0-100 composite score.
2. **Why?** Every score links to the metrics and contributions behind it, and every run records a trace.
3. **What if?** Scenario analysis and stress testing run the same company through a monthly
   "digital twin" under a shock (for example revenue -12%) and compare it with the baseline.

**Design principle:** *code decides, language models explain.* The risk score, scenarios and stress
results come from deterministic, tested Python. Language models are used only for planning,
specialist commentary and translating a plain-English scenario into bounded parameters, and every
number they touch is bounds-checked or verified. The **deterministic engine is always authoritative**.

**Objectives:** accurate, reproducible scoring; transparent explanations; safe use of AI through
guardrails and human confirmation; a complete audit trail; a usable web interface.

## Features

Only features verified in the running system are listed. Status vocabulary is defined in
[docs/DEVELOPMENT_STATUS.md](docs/DEVELOPMENT_STATUS.md).

| Feature | What you get | Status |
|---|---|---|
| Business risk assessment | 40 metrics, 7 dimensions, composite 0-100 score, severity band (Low / Moderate / High / Critical), weight sensitivity. Eight of the 40 metrics need market or macro series that no run supplies (see [Limitations](#limitations-and-roadmap)) | Implemented and tested, with data limits |
| Deterministic scoring | Same input always gives the same score (golden tests pin results) | Implemented and tested |
| Data validation | Required-data coverage gate (70%) blocks analysis of incomplete data | Implemented and tested |
| Anomaly detection | Isolation Forest per run with SHAP drivers, **off by default**, experimental | Implemented, experimental |
| Specialist agents | Supervisor + financial, market, operational and macro specialists produce commentary | Implemented with limits (no tools wired) |
| Scenario analysis | 8 presets, custom parameters, or plain-English text translated by an LLM and **confirmed by you** | Implemented and tested |
| Stress testing | Baseline vs stressed digital-twin run: trajectories, KPIs, EBITDA bridge, threshold breaches | Implemented and tested |
| Mitigations and report | Library-grounded mitigation candidates and a report built from templates and verified numbers | Implemented (deterministic, not LLM-written) |
| Guardrails | Bounds, coverage gate, numeric verification, human-review triggers, token and time budgets | Mostly implemented, see [status](docs/DEVELOPMENT_STATUS.md#guardrails) |
| Human confirmation | A text scenario pauses the run until you confirm or cancel | Implemented and tested |
| Audit trail | Who did what (audit log) plus per-run trace of steps, LLM calls and guardrail events | Implemented and tested |
| Live progress | Persistent event journal, Server-Sent Events stream with replay, and a polling fallback | Implemented and tested |
| Explanations | Layer 1 (deterministic contributions) and layer 2 (SHAP, only when ML ran) | Implemented. Counterfactual (L3) and narrative (L4) layers are **deferred** |
| Web app | Login/registration, dashboard, companies, analysis workflow, scenario lab, stress history, explanations, trace, audit | Implemented and tested |

## Architecture

```mermaid
flowchart LR
    U[User in browser] --> FE[React + Vite frontend]
    FE -- "REST /api/v1 + JWT" --> API[FastAPI backend]
    FE -. "SSE /events or polling /progress" .-> API
    API --> AUTH[Auth, ownership, rate limits]
    API --> SVC[Services: companies, analyses, stress]
    SVC --> RUN[Analysis runner<br/>background thread]
    RUN --> GRAPH[LangGraph workflow]
    GRAPH --> ENG[Deterministic engines<br/>risk, scenario, digital twin]
    GRAPH --> LLM[(LLM provider<br/>optional)]
    GRAPH --> ML[Isolation Forest<br/>optional]
    SVC --> DB[(PostgreSQL or SQLite<br/>22 tables, 6 migrations)]
    RUN --> DB
```

**Request flow.** The browser calls `/api/v1/...` with a bearer token. FastAPI checks the token and
that the record belongs to the user, then a service reads or writes the database.

**Analysis flow.** `POST /companies/{id}/analyses` stores a `pending` analysis and returns `202`
immediately. A background thread runs the workflow, writing progress events as it goes; the page
streams them. Details: [docs/ARCHITECTURE_WALKTHROUGH.md](docs/ARCHITECTURE_WALKTHROUGH.md).

```mermaid
flowchart TD
    A[validate_data<br/>coverage gate] --> B[supervisor<br/>plans, LLM]
    B --> C[financial → market → operational → macro<br/>specialists, LLM]
    C --> D[ml_anomaly<br/>optional]
    D --> E[aggregator<br/>deterministic risk engine]
    E --> F{supervisor_gate<br/>one bounded replan}
    F -- no scenario --> Z[finalize<br/>human-review triggers]
    F -- scenario --> G[scenario_translator<br/>pauses for your confirmation]
    G --> H[guardrail_scenario_bounds]
    H --> I[stress_engine → mitigation → report]
    I --> J[numeric_verifier]
    J --> Z
```

## Technology stack

| Layer | Technologies |
|---|---|
| Frontend | React 19, TypeScript, Vite, React Router, TanStack Query, ECharts |
| Backend | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, structlog, httpx |
| Database | PostgreSQL (target) and SQLite (tests and light local use) |
| AI / LLM | LangGraph orchestration; providers selected by configuration: Gemini (default, through Google's OpenAI-compatible endpoint; you set `GEMINI_MODEL`), OpenAI, Ollama and legacy GLM. Anthropic is accepted as a setting but has no client |
| ML | scikit-learn (Isolation Forest, HistGradientBoosting research), SHAP, pandas, numpy |
| Testing and quality | pytest, Vitest, Testing Library, Ruff, mypy, ESLint, TypeScript, Postman collection |
| Deployment | Dockerfile and docker-compose exist but have **not been run** (see [Deployment](#deployment)) |

## Repository layout

| Path | Contents |
|---|---|
| `backend/app/` | FastAPI application: `api/` routers, `schemas/`, `services/` (companies, analyses, stress tests, breach policies, explanations, auth, audit), security, rate limits, SSE stream |
| `backend/agents/` | LangGraph workflow (`graph.py`), `nodes/`, LLM providers (`llm.py`), prompts, the background runner, and the `tools/` layer that is **not connected** to the workflow |
| `backend/risk_engine/` | Deterministic metric registry, scoring, composite and weight sensitivity |
| `backend/simulation/` | Digital twin, scenario validation and presets, stress tests, sensitivity sweeps |
| `backend/data_engine/` | Canonical schema, synthetic generator, validation, cache and source adapters (the adapters are not called by the app) |
| `backend/ml_engine/` | Isolation Forest, features, SHAP explanations; HGB inference code (research only) |
| `backend/external_data/` | Research pipelines on external datasets (not used by the app) |
| `backend/database/` | SQLAlchemy models, session handling, Alembic migrations (`migrations/versions/`) |
| `backend/observability/` | Run trace and the progress-journal sink |
| `backend/tests/` | Backend tests: `unit`, `integration`, `agents`, `golden`, `property` |
| `frontend/src/` | React app: `pages/`, `components/`, `api/` (REST client, progress stream), `auth/` |
| `scripts/` | Admin creation, synthetic-company generation, database seeding, a fake LLM server, and the Postman collection builder and runner |
| `docs/`, `data/`, `notebooks/` | Documentation; research data and model artifacts (raw data is git-ignored); research notebooks |

## Machine learning

| Model | Role | Where it is used |
|---|---|---|
| **Deterministic risk engine** | Computes every score and the composite | **Production, authoritative** |
| **Isolation Forest** | Unsupervised anomaly detector, fitted per run on the company's own history (27 features, 200 trees) | **Production-integrated but optional** (`include_ml`, default `false`) and **experimental** |
| **HistGradientBoosting (HGB)** | Supervised bankruptcy-probability model on the UCI Taiwanese benchmark | **Research only.** Standalone inference code exists and is **never called by the app or the workflow** (the workflow imports only the Isolation Forest functions from `backend/ml_engine/models.py`, a module that also defines the HGB inference function) |
| **XGBoost** | Mentioned in research text only | **Not a dependency and not used** |

Why the deterministic score stays in charge: it is reproducible, explainable and unit-tested, while ML
output can drift and is hard to justify. ML never changes the composite score. The Isolation Forest
flags a fixed share of periods by construction and, on the recorded synthetic fixture, did **not**
beat a simple rule baseline, so it is presented as an optional extra and the interface says so.
No model-accuracy claim is made here: HGB results belong to the research documents
([docs/ml-engine/](docs/ml-engine/model-comparison.md)), and the frozen HGB-Distress protocol has not
been executed.

## Backend and API

39 operations under `/api/v1` (generated from the live OpenAPI document). Main groups:

| Group | Endpoints (summary) |
|---|---|
| Auth | `POST /auth/register`, `POST /auth/login`, `GET /auth/me` |
| Companies | list, create (synthetic or manual), read, update, delete, `POST /companies/{id}/financials` |
| Analyses | `POST /companies/{id}/analyses` (202), list, `GET /analyses/{id}`, `/risks`, `/anomalies`, `/mitigations`, `/report`, `/explanations`, `/trace`, `POST /cancel` |
| Progress | `GET /analyses/{id}/progress?after=&limit=` (polling) and `GET /analyses/{id}/events` (SSE with `Last-Event-ID`) |
| Scenarios | `GET /scenarios/presets`, `GET/POST /analyses/{id}/scenarios`, `POST /scenarios/{id}/confirm`, `POST /scenarios/{id}/cancel` |
| Stress | `POST/GET /analyses/{id}/stress-tests`, `GET /stress-tests/{id}`, breach policies (`/breach-policies`) |
| Weights, audit, health | `/weights`, `/audit`, `GET /health` (public) |

- **Authentication:** salted scrypt passwords, HS256 JWT (60 minutes), per-user ownership on every record,
  in-process login and registration throttling.
- **Errors:** one envelope, `{"error": {"code", "message", "details"}}`, with stable codes.
- **Database and migrations:** 22 tables, Alembic revisions `0001` to `0006`.
- **Progress and SSE:** every event has a per-analysis sequence number; a reconnect resumes after the
  last event. Full contract: [docs/01_architecture/api.md](docs/01_architecture/api.md).

## Frontend

| Page | Responsibility |
|---|---|
| Login / register | Create an account or sign in (token kept in `sessionStorage`) |
| Dashboard | Counts, latest composite risk per company, recent analyses |
| Companies / Company | Create synthetic companies (manual data is API-only), start an analysis, see stored periods |
| Analysis | Live progress, then results: composite, dimensions, metrics, mitigations, report, anomalies |
| Explanations | Deterministic contributions and SHAP; deferred layers are labelled as such |
| Scenario Lab | Presets, custom parameters, plain-English scenarios, scenario history, confirmation |
| Stress testing | Run a stress test with a breach policy and browse past results |
| Trace / Audit | Agent steps, LLM calls, guardrail events; the audit log |

The frontend talks to the backend only through `/api/v1` (a dev proxy in Vite). On a 401 it signs the user out.
While an analysis runs it streams events with `fetch` (it cannot use `EventSource`, which cannot send an
Authorization header) and falls back to polling. See [docs/PROJECT_GUIDE.md](docs/PROJECT_GUIDE.md).

## Testing and verification

Each result carries the date it was measured; nothing is copied from older reports.

| Check | Result |
|---|---|
| Backend tests, SQLite (2026-12-03) | **1741 passed, 2 skipped** |
| Backend integration tests, PostgreSQL 18.3 (disposable scratch cluster; 2026-12-02, not re-run since later changes) | **433 passed** (integration suite) |
| Migration chain 0001 to 0006 on PostgreSQL (upgrade, downgrade, re-upgrade; 2026-12-02) | 17 of 17 checks passed |
| Frontend tests (Vitest, 2026-12-03) | 94 passed |
| TypeScript, ESLint (2026-12-03); production build (2026-12-02) | clean, clean; builds |
| Ruff and mypy (2026-12-03) | clean (247 source files) |
| Backend line coverage (app, agents, observability, database, core) | 96% (measured earlier on 2026-12-02, before the final recovery fix) |
| Browser check (real browser, disposable database) | Registration, dashboard, companies, analysis results, explanations, scenario lab, stress history, trace, audit, paused-run view and live progress verified; responsive layouts checked at 375 and 768 px |

**Not verified:** the *current* Postman collection (the runner fetches Newman on demand with `npx`, which
was not done here; an earlier version of the collection ran clean on 2026-12-01 against SQLite and PostgreSQL with
281 assertions and 0 failures, but the Stage 4A and progress requests added since have never been run, and all
152 scripts only passed a syntax check), the Docker image and compose stack (Docker is not available on the development machine),
PostgreSQL 16 (tests ran on 18.3), installation from scratch, load and performance, and dependency vulnerability
scans. Tests use a fake LLM provider; Gemini was tried live by hand on 2026-12-03 and was often unavailable (see the
[startup guide](docs/STARTUP_GUIDE_WINDOWS.md)).

## Installation and setup (Windows PowerShell)

**Prerequisites:** Python 3.12, Node.js 24 with npm (what was used), Git. PostgreSQL is optional for local
use (SQLite works).

```powershell
# 1. Get the code and open the project folder
cd path\to\AI-Business-Risk

# 2. Backend: virtual environment and dependencies
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"

# 3. Environment file (never commit it)
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Open `.env` and set at least:

```text
JWT_SECRET_KEY=<paste the generated value>
DATABASE_URL=sqlite:///./abr_dev.db
LLM_PROVIDER=gemini
GEMINI_API_KEY=<your key, or leave empty to run without an LLM>
GEMINI_MODEL=<a model id your key can use; there is no default; check with: python -m scripts.check_gemini>
```

Without an LLM key everything deterministic still works; agent commentary and plain-English scenarios
report that they are unavailable. For PostgreSQL use a URL such as
`postgresql+psycopg://USER:PASSWORD@localhost:5432/DBNAME`.

```powershell
# 4. Create the database tables
alembic upgrade head

# 5. Run the backend (http://127.0.0.1:8000, API docs at /docs)
uvicorn backend.app.main:app --reload

# 6. In a second PowerShell window: frontend (http://localhost:5173)
cd frontend
npm install
npm run dev
```

The Vite dev server proxies `/api` to `http://127.0.0.1:8000` (override with the `ABR_BACKEND_URL`
environment variable). Register an account in the browser, create a synthetic company, and start an analysis.

```powershell
# Tests and checks
python -m pytest backend -q                 # backend (SQLite, in-memory)
ruff check backend scripts; mypy            # lint and types
cd frontend; npm test; npx tsc --noEmit; npx eslint .; npm run build
```

If something fails, see [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md).

## Deployment

There is **no verified production deployment**. What exists: a `Dockerfile` (backend) and a
`docker-compose.yml` (PostgreSQL 16 plus the backend with a health check); neither has been run.
Known limits for any deployment: run **one backend process** (paused analyses live in process memory),
no reverse proxy, HTTPS or static hosting configuration is provided, rate limits are in-process,
and there is no CI, monitoring or backup procedure. The readiness audit is summarised in
[docs/DEVELOPMENT_STATUS.md](docs/DEVELOPMENT_STATUS.md#deployment-and-operations).

## Limitations and roadmap

| Category | Items |
|---|---|
| **Implemented** | Risk engine, scenarios, stress testing, guardrails (bounds, coverage gate, numeric verification, human review, token/time budgets), audit trail, progress journal and SSE, web app |
| **Partially implemented** | Specialist agents (commentary only; the tool registry is not wired in), agent permissions/timeouts (tool-level, so not active) |
| **Experimental** | Isolation Forest anomaly detection (`include_ml`) |
| **Research only** | HGB bankruptcy model, UCI benchmark, HGB-Distress protocol (frozen, not executed) |
| **Deferred** | Counterfactual and narrative explanation layers, standalone simulations, `/metrics`, EDGAR import, running-analysis cancellation |
| **Data limits** | The app never fetches market or macro data: adapters for FRED, Stooq, Yahoo, the World Bank and EDGAR exist in `backend/data_engine/ingest/`, but no application or workflow code calls them (companies come from the synthetic generator or from periods posted to the API). Every run therefore leaves at least 8 of the 40 metrics unevaluable (equity volatility, beta, VaR, expected shortfall, Merton distance to default, inflation pass-through, rate environment, FX volatility). On the canonical synthetic fixture the Market score rests on 4 of 8 metrics, Credit on 4 of 5 and Macro on 1 of 4, while each dimension keeps its 1/7 weight. The digital twin uses a fixed 6% base rate |
| **Future improvements** | Production packaging and hosting, CI, backups and monitoring, multi-worker execution, wiring specialist tools |

## Documentation index

Start with [docs/DOCUMENTATION_INDEX.md](docs/DOCUMENTATION_INDEX.md), which classifies every document.

| Document | Purpose |
|---|---|
| [docs/STARTUP_GUIDE_WINDOWS.md](docs/STARTUP_GUIDE_WINDOWS.md) | Verified Windows start-up commands, ports, health checks and the faculty demo checklist |
| [docs/PROJECT_GUIDE.md](docs/PROJECT_GUIDE.md) | Plain-language guide to how the whole system works |
| [docs/ARCHITECTURE_WALKTHROUGH.md](docs/ARCHITECTURE_WALKTHROUGH.md) | Diagrams and step-by-step flows |
| [docs/DEVELOPMENT_STATUS.md](docs/DEVELOPMENT_STATUS.md) | Factual status register (what is done, partial, deferred) |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Common problems and fixes |
| [docs/01_architecture/api.md](docs/01_architecture/api.md) | API contract and progress/SSE protocol |
| [docs/01_architecture/database.md](docs/01_architecture/database.md) | Database schema |
| [docs/DATASET_REGISTER.md](docs/DATASET_REGISTER.md) | Every dataset: source, licence status, hashes, permitted use and limitations |
| [docs/DATA_INGESTION_STATUS.md](docs/DATA_INGESTION_STATUS.md) | What data ingestion works today, what is unused, and the proposed next step |
| [docs/SECURITY_AND_DATABASE_NOTES.md](docs/SECURITY_AND_DATABASE_NOTES.md) | Security and database notes |
| [docs/postman/README.md](docs/postman/README.md) | Postman collection |
| [docs/PROJECT_DEVELOPMENT_PROGRESS.md](docs/PROJECT_DEVELOPMENT_PROGRESS.md) | Dated development log |
| [docs/master-project-specification.md](docs/master-project-specification.md) | Original specification (historical) |
| [docs/ml-engine/](docs/ml-engine/model-comparison.md) and [docs/external-evaluation/](docs/external-evaluation/external-financial-dataset-evaluation.md) | ML and research documents (frozen protocols) |
| [docs/development/README_archive_2026-12-02.md](docs/development/README_archive_2026-12-02.md) | The previous, phase-by-phase README (archived) |

## License

See [LICENSE](LICENSE).
