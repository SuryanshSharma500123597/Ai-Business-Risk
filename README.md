# AI Business Risk

**An explainable business-risk and stress-testing platform: a deterministic financial risk engine,
a guarded multi-agent workflow, a web app and an Android app, built so every number can be traced and
audited.**

> **Decision-support tool, not investment or financial advice.** Scores are engineering thresholds,
> not statistically calibrated probabilities. Everything in this README was checked against the
> source code and test runs; test results are dated **2026-12-06** unless marked otherwise. See [Verification](#testing-and-verification) for what
> was and was not verified. The supervised bankruptcy models are **experimental and not production
> validated**: see [Responsible AI and limitations](#responsible-ai-and-limitations).

## Demo

All screenshots show **synthetic companies**.

| Dashboard | Analysis results |
|---|---|
| ![Dashboard](docs/assets/screenshots/web-dashboard.jpg) | ![Analysis results](docs/assets/screenshots/web-analysis.jpg) |
| **Experimental bankruptcy models** | **Anomaly detection and report** |
| ![Experimental bankruptcy models](docs/assets/screenshots/web-bankruptcy-models.jpg) | ![Isolation Forest anomalies](docs/assets/screenshots/web-anomalies.jpg) |

| Android dashboard | Android bankruptcy models |
|---|---|
| <img src="docs/assets/screenshots/android-dashboard.jpg" alt="Android dashboard" width="270"> | <img src="docs/assets/screenshots/android-bankruptcy-models.jpg" alt="Android bankruptcy models screen" width="270"> |

## Contents

0. [Demo](#demo)
1. [What it is and why it exists](#what-it-is-and-why-it-exists)
2. [Features](#features)
3. [Architecture](#architecture)
4. [Technology stack](#technology-stack)
5. [Repository layout](#repository-layout)
6. [Machine learning](#machine-learning)
7. [Backend and API](#backend-and-api)
8. [Frontend](#frontend) and [Android app](#android-app)
9. [Testing and verification](#testing-and-verification)
10. [Installation and setup (Windows PowerShell)](#installation-and-setup-windows-powershell)
11. [Deployment](#deployment)
12. [Responsible AI and limitations](#responsible-ai-and-limitations), [Limitations and roadmap](#limitations-and-roadmap)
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
| File upload | Create a manual company from, or add figures to one with, a CSV or Excel (.xlsx) file: months across the top, one line item per row. The figures are read, you check and correct them, and nothing is stored until you confirm. Blank cells stay missing; amounts are never rescaled. Sample files are in `sample_data/` | Implemented and tested (CSV, .xlsx); .xls and PDF not supported |
| Anomaly detection | Isolation Forest per run with SHAP drivers, **off by default**, experimental | Implemented, experimental |
| Specialist agents | Supervisor + financial, market, operational and macro specialists report engine values, weaknesses and missing data; optional AI commentary | Implemented with limits (no live market or macro data; tool registry not connected) |
| Grounded AI explanation | On request, the language model explains verified figures; unusable output is replaced by application-written text | Implemented; tested with a mocked model only |
| What-if and minimum change | Baseline vs hypothetical digital-twin run, and a search for the smallest permitted change that meets a goal | Implemented; simulated, not a forecast or an optimum |
| Scenario analysis | 8 presets, custom parameters, or plain-English text translated by an LLM and **confirmed by you** | Implemented and tested |
| Stress testing | Baseline vs stressed digital-twin run: trajectories, KPIs, EBITDA bridge, threshold breaches | Implemented and tested |
| Mitigations and report | Library-grounded mitigation candidates and a report built from templates and verified numbers | Implemented (deterministic, not LLM-written) |
| Guardrails | Bounds, coverage gate, numeric verification, human-review triggers, token and time budgets | Mostly implemented, see [status](docs/DEVELOPMENT_STATUS.md#guardrails) |
| Human confirmation | A text scenario pauses the run until you confirm or cancel | Implemented and tested |
| Audit trail | Who did what (audit log) plus per-run trace of steps, LLM calls and guardrail events | Implemented and tested |
| Live progress | Persistent event journal, Server-Sent Events stream with replay, and a polling fallback | Implemented and tested |
| Explanations | Layer 1 (deterministic contributions) and layer 2 (SHAP, only when ML ran) | Implemented. Layers L3 and L4 of this endpoint stay deferred; see the two rows below |
| Web app | Login/registration, dashboard, companies, analysis workflow, scenario lab, stress history, explanations, trace, audit | Implemented and tested |
| Android app | Flutter client of the same API: companies, monthly data entry, assessments, results, anomaly and bankruptcy-model screens, digital twin, stress tests, history | Implemented and tested on an emulator; not on a physical phone |
| Bankruptcy filing models | CatBoost, Random Forest, Histogram Gradient Boosting and Logistic Regression, each shown apart from the score | **Experimental**, not validated; model files not distributed |

## Architecture

```mermaid
flowchart LR
    U[User in browser] --> FE[React + Vite frontend]
    P[User on Android] --> APP[Flutter app]
    APP -- "REST /api/v1 + JWT" --> API
    FE -- "REST /api/v1 + JWT" --> API[FastAPI backend]
    FE -. "SSE /events or polling /progress" .-> API
    API --> AUTH[Auth, ownership, rate limits]
    API --> SVC[Services: companies, analyses, stress]
    API -. on request .-> BK[Bankruptcy models<br/>experimental, optional]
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
| Android | Flutter, Dart; `http`, `flutter_secure_storage`, `intl` |
| Backend | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, structlog, httpx |
| Database | PostgreSQL (target) and SQLite (tests and light local use) |
| AI / LLM | LangGraph orchestration; providers selected by configuration: Gemini (default, through Google's OpenAI-compatible endpoint; you set `GEMINI_MODEL`), OpenAI, Ollama and legacy GLM. Anthropic is accepted as a setting but has no client |
| ML | scikit-learn (Isolation Forest, bankruptcy models), CatBoost (optional), SHAP, pandas, numpy |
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
| `backend/ml_engine/` | Isolation Forest, features, SHAP explanations; `supervised/` guarded inference of the experimental bankruptcy models; UCI HGB inference code (research only) |
| `backend/external_data/` | Research pipelines on external datasets (not used by the app) |
| `backend/database/` | SQLAlchemy models, session handling, Alembic migrations (`migrations/versions/`) |
| `backend/observability/` | Run trace and the progress-journal sink |
| `backend/tests/` | Backend tests: `unit`, `integration`, `agents`, `golden`, `property` |
| `frontend/src/` | React app: `pages/`, `components/`, `api/` (REST client, progress stream), `auth/` |
| `mobile/` | Flutter Android app ([guide](mobile/README.md)) |
| `scripts/` | Admin creation, synthetic-company generation, database seeding, a fake LLM server, and the Postman collection builder and runner |
| `docs/`, `data/`, `notebooks/` | Documentation; research data and model artifacts (raw data is git-ignored); research notebooks |

## Machine learning

| Model | Role | Where it is used |
|---|---|---|
| **Deterministic risk engine** | Computes every score and the composite | **Production, authoritative** |
| **Isolation Forest** | Unsupervised anomaly detector, fitted per run on the company's own history (27 features, 200 trees) | **Production-integrated but optional** (`include_ml`, default `false`) and **experimental** |
| **Bankruptcy filing models** (CatBoost, Random Forest, HistGradientBoosting, Logistic Regression) | Supervised: a US Chapter 7 or 11 filing within 365 days of an annual report | **Experimental**, computed on request, never part of the score |
| **HistGradientBoosting, UCI benchmark** | An earlier, different model on the UCI Taiwanese benchmark | **Research only.** Standalone inference code exists and is **never called by the app or the workflow** (the workflow imports only the Isolation Forest functions from `backend/ml_engine/models.py`, a module that also defines the HGB inference function) |
| **XGBoost** | Mentioned in research text only | **Not a dependency and not used** |

Why the deterministic score stays in charge: it is reproducible, explainable and unit-tested, while ML
output can drift and is hard to justify. ML never changes the composite score. The Isolation Forest
flags a fixed share of periods by construction and is evaluated on **synthetic data only**: a simple rule
ranked better on one earlier fixture, while Isolation Forest was better under the frozen F1 and PR-AUC
criteria in a later evaluation in which the rule had higher recall
([evaluation report](docs/05_ml_engine/stage3-ml-evaluation-report.md)). It is therefore an optional,
experimental extra.

### Experimental bankruptcy models

```mermaid
flowchart LR
    subgraph research [Research, offline, data not in Git]
        D[US public-company statements] --> F[30 features] --> T[Train, then set a 5% alert line]
    end
    T --> M[(Model files<br/>kept local)]
    subgraph app [Application, on request]
        P[Company periods] --> Y{All required amounts<br/>for a full year?}
        Y -- no --> N[No prediction,<br/>missing inputs listed]
        Y -- yes --> H{File matches<br/>recorded SHA-256?}
        H -- no --> U[Model unavailable]
        H -- yes --> O[Flag or no flag<br/>per model]
    end
    M --> H
```

These were added **at the owner's instruction, against the research recommendation not to integrate**.
On later-period data that had already been examined, recall was 0.32 to 0.54 and precision about 0.04:
about 19 of every 20 flags are wrong and many filings are missed. There is no independent test yet
(not before June 2027). Required inputs, response format, dependencies and model files:
[supervised integration](docs/ml-engine/supervised-integration.md). Evidence:
[research report](docs/ml-engine/supervised-research/README.md) and
[feasibility review](docs/ml-engine/integration-feasibility-review.md).

No further model-accuracy claim is made here: UCI HGB results belong to the research documents
([docs/ml-engine/](docs/ml-engine/model-comparison.md)), and the frozen HGB-Distress protocol has not
been executed.

## Backend and API

45 operations under `/api/v1` (generated from the live OpenAPI document). Main groups:

| Group | Endpoints (summary) |
|---|---|
| Auth | `POST /auth/register`, `POST /auth/login`, `GET /auth/me` |
| Companies | list, create (synthetic or manual), read, update, delete, `POST /companies/{id}/financials`, `POST /companies/{id}/documents/extract` and `POST /documents/extract` (CSV/.xlsx upload; reads figures, stores nothing) |
| Analyses | `POST /companies/{id}/analyses` (202), list, `GET /analyses/{id}`, `/risks`, `/anomalies`, `/bankruptcy-models`, `/mitigations`, `/report`, `/explanations`, `/findings`, `/trace`, `POST /ai-explanation`, `POST /cancel` |
| What-if | `GET/POST /analyses/{id}/counterfactuals`, `POST /analyses/{id}/minimum-intervention` |
| Progress | `GET /analyses/{id}/progress?after=&limit=` (polling) and `GET /analyses/{id}/events` (SSE with `Last-Event-ID`) |
| Scenarios | `GET /scenarios/presets`, `GET/POST /analyses/{id}/scenarios`, `POST /scenarios/{id}/confirm`, `POST /scenarios/{id}/cancel` |
| Stress | `POST/GET /analyses/{id}/stress-tests`, `GET /stress-tests/{id}`, breach policies (`/breach-policies`) |
| Weights, audit, health | `/weights`, `/audit`, `GET /health` (public) |

- **Authentication:** salted scrypt passwords, HS256 JWT (60 minutes), per-user ownership on every record,
  in-process login and registration throttling.
- **Errors:** one envelope, `{"error": {"code", "message", "details"}}`, with stable codes.
- **Database and migrations:** 22 tables, Alembic revisions `0001` to `0006`.
- **Progress and SSE:** every event has a per-analysis sequence number; a reconnect resumes after the
  last event. Full contract: [docs/01_architecture/api.md](docs/01_architecture/api.md); schema:
  [docs/01_architecture/database.md](docs/01_architecture/database.md). A running backend also serves
  interactive documentation at `/docs`.

## Frontend

| Page | Responsibility |
|---|---|
| Login / register | Create an account or sign in (token kept in `sessionStorage`) |
| Dashboard | Counts, latest composite risk per company, recent analyses |
| Companies / Company | Create synthetic or manual-data companies, enter monthly figures, start an analysis, see stored periods |
| Analysis | Live progress, then results: composite, dimensions, metrics, mitigations, report, anomalies |
| Explanations | AI explanation on request, specialist findings with evidence, deterministic contributions and SHAP |
| Scenario Lab | Presets, custom parameters, plain-English scenarios, scenario history, confirmation |
| Stress testing | Run a stress test with a breach policy, browse past results, try hypothetical changes |
| Trace / Audit | Agent steps, LLM calls, guardrail events; the audit log |

The frontend talks to the backend only through `/api/v1` (a dev proxy in Vite). On a 401 it signs the user out.
While an analysis runs it streams events with `fetch` (it cannot use `EventSource`, which cannot send an
Authorization header) and falls back to polling. See [docs/PROJECT_GUIDE.md](docs/PROJECT_GUIDE.md).

## Android app

A second client of the same backend; it calculates no risk itself and holds no sample data. Build,
server address, installation and limits: [mobile/README.md](mobile/README.md). Release APKs are signed
with the debug key, which suits a demonstration only.

## Testing and verification

Each result carries the date it was measured; nothing is copied from older reports.

| Check | Result |
|---|---|
| Backend tests, SQLite (2026-12-06) | **2185 passed, 2 skipped** (LightGBM not installed; one V4FinBench test needs its own interpreter). Tests that need the local model files skip where those are absent |
| Frontend tests, Vitest (2026-12-06) | 156 passed |
| TypeScript, ESLint, production build (2026-12-06) | clean; builds (one chunk-size warning) |
| Ruff and mypy (2026-12-06) | clean (294 source files) |
| Android `flutter analyze` and `flutter test` (2026-12-06) | clean; 23 passed, the live test skipped by default |
| Android live contract test against a running backend (2026-12-06) | passed |
| Android debug and release APKs (2026-12-06) | build; release installed on an emulator and used with synthetic data |
| Backend integration tests, PostgreSQL 18.3 (disposable scratch cluster; 2026-12-02, not re-run since later changes) | **433 passed** (integration suite) |
| Migration chain 0001 to 0006 on PostgreSQL (upgrade, downgrade, re-upgrade; 2026-12-02) | 17 of 17 checks passed |
| `alembic check` (2026-12-03) | **fails**: `guardrail_events.detail` is nullable in the migrations, required in the models (not fixed; needs a migration) |
| Browser journey on an empty SQLite database, no LLM (2026-12-03) | registration, manual 12-month entry, analysis, findings, fallback explanation, what-if, minimum change, stress test, history, trace, audit |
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
report that they are unavailable, and the AI explanation shows application-written text instead. For PostgreSQL use a URL such as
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

**Experimental bankruptcy models (optional).** `python -m pip install -e ".[bankruptcy]"` installs the
pinned libraries. The model files are not in the repository; without them everything else works and
each model reports itself unavailable.

**Android (optional).** Needs Flutter and the Android SDK:

```powershell
cd mobile
flutter pub get
flutter run
```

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

## Responsible AI and limitations

- **One authoritative number.** The deterministic score comes from documented formulas, weights and
  thresholds. Anomaly detection, the bankruptcy models and language models cannot change it.
- **Three separate outputs:** the risk score, supervised bankruptcy-filing flags, and Isolation Forest
  anomalies. They are never combined.
- **The bankruptcy models are not production validated** and are unsuitable for real financial
  decisions. They were trained on US public non-financial companies, not on the businesses this
  application is meant for (INR, EUR, private or small firms).
- **Errors are large:** most flags are false and many filings are missed. A model score is not a
  probability of bankruptcy.
- **Unvalidated input route:** monthly or quarterly records summed into a year were never tested.
- **Synthetic companies check software behaviour, not predictive accuracy.**
- **Open concerns:** no independent test set; labels rest largely on one automated or AI reading; one
  leakage check (missing-value flags alone) failed; one source-data defect was found by sampling.
- **Licensing:** the main source's licence is unverified, so no data or model file derived from it is
  distributed ([dataset register](docs/DATASET_REGISTER.md)). A fresh clone therefore shows these
  models as unavailable. The register also lists older derived files in this repository whose source
  licences are still to be reviewed.

## Limitations and roadmap

| Category | Items |
|---|---|
| **Implemented** | Risk engine, scenarios, stress testing, guardrails (bounds, coverage gate, numeric verification, human review, token/time budgets), audit trail, progress journal and SSE, web app |
| **Older analyses** | Runs made before registry 2.0.0 computed eleven indicators from one month or quarter of flows; they are kept as they were and carry a notice |
| **Missing history** | An indicator without enough history is left out, so a score can be lower than it would be with full data; the website marks this as limited data |
| **Partially implemented** | Specialist agents (engine evidence; no live market or macro data; the tool registry is not wired in), agent permissions/timeouts (tool-level, so not active) |
| **Experimental** | Isolation Forest anomaly detection (`include_ml`); supervised bankruptcy models |
| **Research only** | UCI HGB model and benchmark, HGB-Distress protocol (frozen, not executed) |
| **Deferred** | The counterfactual and narrative *layers* of the explanations endpoint (what-if and AI explanation have separate endpoints), standalone simulations, `/metrics`, EDGAR import, running-analysis cancellation |
| **Data limits** | The app never fetches market or macro data: adapters for FRED, Stooq, Yahoo, the World Bank and EDGAR exist in `backend/data_engine/ingest/`, but no application or workflow code calls them (companies come from the synthetic generator or from periods posted to the API). Every run therefore leaves at least 8 of the 40 metrics unevaluable (equity volatility, beta, VaR, expected shortfall, Merton distance to default, inflation pass-through, rate environment, FX volatility). On the canonical synthetic fixture the Market score rests on 4 of 8 metrics, Credit on 4 of 5 and Macro on 1 of 4, while each dimension keeps its 1/7 weight. The digital twin uses a fixed 6% base rate |
| **Future improvements** | Production packaging and hosting, CI, backups and monitoring, multi-worker execution, wiring specialist tools; the pre-registered 2027 test of the bankruptcy model; licence confirmation; Android release signing and physical-device testing |

## Documentation index

Start with [docs/DOCUMENTATION_INDEX.md](docs/DOCUMENTATION_INDEX.md), which classifies every document.

| Document | Purpose |
|---|---|
| [docs/academic/FINAL_PROJECT_REPORT.md](docs/academic/FINAL_PROJECT_REPORT.md) | Final academic project report, with the 13-stage completion status |
| [docs/academic/PRESENTATION_OUTLINE.md](docs/academic/PRESENTATION_OUTLINE.md) and [VIVA_PREPARATION.md](docs/academic/VIVA_PREPARATION.md) | Presentation outline and viva notes |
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
