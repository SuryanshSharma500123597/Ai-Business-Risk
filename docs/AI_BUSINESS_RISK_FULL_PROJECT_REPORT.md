# AI Business Risk — Complete Project Analysis & Technical Report

**Project Title:** Autonomous Multi-Agent Business Risk Intelligence & Stress Testing Platform  
**Repository:** [SuryanshSharma500123597/Ai-Business-Risk](https://github.com/SuryanshSharma500123597/Ai-Business-Risk)  
**Audit Scope:** Complete read-only codebase, dataset, model, API, database, agent, and test audit (Milestones M1–M8 and supporting engines)  
**Audit Date:** 2026-11-30  

> [!IMPORTANT]
> **Evidence-First Audit Standard:** Every claim, metric, endpoint, table, formula, and status in this report is derived directly from inspecting the repository source files, configuration, datasets, processed evaluation artifacts, and live `pytest` execution. Planned or documented features that are not implemented in code are explicitly marked as **Not Implemented** or **Partially Complete**.

---

## PART 1 — COMPLETE PROJECT STRUCTURE

### 1.1 Repository Directory Tree

```text
E:\AI Business Risk\
├── .env.example                        # Environment variable contract (no secrets committed)
├── .gitignore                          # Git ignore rules
├── alembic.ini                         # Alembic migration config (runtime URL via DATABASE_URL)
├── docker-compose.yml                  # PostgreSQL 16 + FastAPI backend services (frontend commented out)
├── Dockerfile                          # Python 3.12-slim container for uvicorn backend
├── LICENSE                             # Project license
├── pyproject.toml                      # Build config, dependencies, pytest/ruff/mypy settings
├── requirements-lock.txt               # Locked dependency versions
├── README.md                           # Project handbook
├── audit_script.py                     # 0-byte empty file (untracked)
├── setup_db.sql                        # Local PostgreSQL setup SQL (untracked)
├── verify_tables.py                    # Local table verification utility (untracked)
├── write_report.py                     # Local helper script (untracked)
├── backend/
│   ├── __init__.py
│   ├── core/
│   │   ├── config.py                   # Pydantic BaseSettings (env vars, LLM & DB config)
│   │   └── errors.py                   # AppError, ErrorCode constants, error_envelope()
│   ├── app/
│   │   ├── main.py                     # FastAPI app factory (health, auth, companies routers)
│   │   ├── logging.py                  # structlog JSON logging with run_id contextvars
│   │   ├── security.py                 # SHA-256 salted password hashing & hand-rolled HS256 JWT
│   │   ├── api/
│   │   │   ├── deps.py                 # OAuth2PasswordBearer & get_current_user dependency
│   │   │   ├── auth.py                 # /api/v1/auth/{register,login,me}
│   │   │   └── companies.py            # /api/v1/companies CRUD with owner_id isolation
│   │   ├── schemas/
│   │   │   ├── auth.py                 # UserCreate, UserLogin, TokenResponse, UserResponse
│   │   │   └── companies.py            # CompanyCreate, CompanyUpdate, CompanySummary, CompanyDetail
│   │   └── services/
│   │       ├── auth.py                 # AuthService (register, login, token lookup)
│   │       └── companies.py            # CompanyService (CRUD + user_id ownership checks)
│   ├── database/
│   │   ├── models.py                   # 9 SQLAlchemy 2.0 ORM tables
│   │   ├── session.py                  # Lazy cached engine/sessionmaker (PG & SQLite) + get_db()
│   │   └── migrations/
│   │       ├── env.py                  # Alembic online/offline runner
│   │       └── versions/
│   │           ├── 0001_core_tables.py # Initial 9-table schema
│   │           └── 0002_add_company_user_owner.py # Adds companies.user_id FK -> users.id
│   ├── data_engine/
│   │   ├── contracts.py                # Canonical Pydantic models (CompanyDataset, PeriodFinancials)
│   │   ├── features.py                 # Raw numeric & coverage frame builder (no ratios/imputation)
│   │   ├── market_inputs.py            # Equity/benchmark/FX return alignment & provenance
│   │   ├── macro_inputs.py             # CPI 24m change, FedFunds median, gross margin change
│   │   ├── risk_inputs.py              # Builds RiskEngineMarketInputs from Phase 3 series
│   │   ├── cache.py                    # Market/macro DB cache helpers
│   │   ├── provenance.py               # Source provenance metadata
│   │   ├── storage.py                  # save_company() / load_company() ORM persistence
│   │   ├── ingest/                     # base.py, synthetic.py, stooq.py, yahoo.py, fred.py, world_bank.py, edgar.py, edgar_map.py
│   │   ├── normalize/                  # currency.py, periods.py
│   │   └── validate/                   # identities.py, schema_checks.py (coverage gate)
│   ├── risk_engine/
│   │   ├── contracts.py                # MetricResult, DimensionResult, CompositeResult, RiskAssessmentReport
│   │   ├── engine.py                   # QuantitativeRiskEngine.evaluate_company()
│   │   ├── registry.py                 # FormulaRegistry with 40 metrics across 7 dimensions
│   │   ├── scoring.py                  # Piecewise-linear interpolation, dimension & composite aggregation
│   │   ├── sensitivity.py              # Dimension-weight sensitivity analysis
│   │   └── metrics/                    # financial_strength.py, liquidity.py, market.py, credit.py, operational.py, concentration.py, macro.py
│   ├── ml_engine/
│   │   ├── contracts.py                # FEATURE_SCHEMA_VERSION, ModelMetadata, AnomalyExplanation
│   │   ├── features.py                 # 27 scale-free ratio/delta/rollvol feature builder
│   │   ├── models.py                   # IsolationForest wrapper + HGB prediction helper
│   │   ├── hist_gradient_boosting.py   # HGB artifact loader & inference (95-feature UCI schema)
│   │   ├── baseline.py                 # Rolling Z-score (3.0) & IQR (1.5x) rule baseline
│   │   ├── train.py                    # Offline IsolationForest training & joblib/JSON persistence
│   │   ├── evaluate.py                 # PR-AUC, ROC-AUC, P/R/F1, precision@k, verdict
│   │   └── explain.py                  # Exact SHAP (decision_function) + permutation fallback
│   ├── external_data/
│   │   ├── bankruptcy.py               # Kaggle Bankruptcy.csv adapter (5,000 x 64)
│   │   ├── financial_statements.py     # Kaggle Financial Statements.csv adapter (161 x 20)
│   │   ├── uci_bankruptcy.py           # Official UCI 572 dataset loader & leakage audit
│   │   ├── uci_benchmark.py            # Supervised benchmark (Dummy, LogReg, RF, HGB)
│   │   ├── run_experiment.py           # Kaggle external evaluation orchestrator
│   │   ├── evaluation.py               # Cross-dataset evaluation helpers
│   │   ├── preprocessing.py            # External preprocessing & leakage checks
│   │   ├── stability.py                # Seed rank stability & threshold sensitivity
│   │   ├── risk_mapping.py             # Partial mapping of Financial Statements.csv to Risk Engine
│   │   ├── figures.py                  # Matplotlib figure generation
│   │   ├── contracts.py                # External dataset provenance contracts
│   │   └── provenance.py               # SHA-256 verification helpers
│   ├── simulation/
│   │   ├── contracts.py                # TWIN_VERSION, SimulationState, MonthLedger, SimulationRunResult
│   │   ├── assumptions.py              # Trailing 12m [R]/[A] parameter derivation
│   │   ├── twin.py                     # Pure monthly Digital Twin recursion (H <= 36)
│   │   ├── scenarios.py                # SCENARIO_VERSION, 10 bounded shocks, 1.25x clamp/reject, 8 presets
│   │   ├── stress.py                   # STRESS_VERSION, baseline vs stressed, 6 breaches, EBITDA waterfall
│   │   └── sensitivity.py              # 9-point OFAT sensitivity sweeps across 9 shock fields
│   ├── agents/
│   │   ├── state.py                    # Frozen 24-field RiskState Pydantic model & sub-models
│   │   ├── graph_state.py              # LangGraph GraphState TypedDict + pure audit/findings reducers
│   │   ├── graph.py                    # build_deterministic_graph() & build_orchestration_graph()
│   │   ├── proof_graph.py              # M1a minimal proof graph
│   │   ├── runner.py                   # run_graph_compact() & RunOutcome envelope
│   │   ├── llm.py                      # Provider-agnostic ChatModel protocol + OpenAICompatChatModel
│   │   ├── prompts.py                  # System/user prompts for supervisor, specialists, translator
│   │   ├── fix_stress.py               # Stray 21-byte file (untracked; breaks AST import test)
│   │   ├── nodes/
│   │   │   ├── _wrapper.py             # FIELD_OWNERS (24 fields) + guarded_node() audit wrapper
│   │   │   ├── deterministic.py        # validate_data, aggregator, finalize
│   │   │   ├── orchestration.py        # supervisor, 4 specialists, ml_anomaly, supervisor_gate
│   │   │   ├── scenario.py             # scenario_translator, guardrail_scenario_bounds
│   │   │   ├── stress_engine.py        # Deterministic Phase 8 stress runner node
│   │   │   ├── mitigation.py           # Deterministic breach-to-mitigation library node
│   │   │   ├── report.py               # Deterministic ReportPack assembler
│   │   │   ├── numeric_verifier.py     # Regex numeric token verifier vs result pack
│   │   │   └── test_py.py              # Stray 16-byte file (untracked)
│   │   └── tools/
│   │       ├── registry.py             # PERMISSION_MATRIX (8 agents, 15 tools) & ToolSpec validation
│   │       ├── executor.py             # Bounded ThreadPoolExecutor(max_workers=2) + deadlines/retries
│   │       ├── financial.py            # 3 implemented tools: get_financials, compute_ratios, compute_altman_z
│   │       └── system.py               # 2 implemented tools: get_run_status, list_presets
│   └── tests/                          # 756 tests across agents/, golden/, integration/, property/, unit/
├── data/
│   ├── raw/
│   │   ├── kaggle/bankruptcy/Bankruptcy.csv
│   │   ├── kaggle/financial statements/Financial Statements.csv
│   │   └── uci/{data.csv, taiwanese-bankruptcy-prediction.zip}
│   └── processed/
│       ├── kaggle/{run_summary.json, bankruptcy/*, financial-statements/*, stability/*}
│       └── uci-bankruptcy/benchmark_results.json
├── docs/                               # Phase reports, architecture specs, external eval, postman, ml-engine
├── notebooks/                          # 8 validation & profiling Jupyter notebooks
└── scripts/
    ├── generate_company.py             # CLI to generate synthetic CompanyDataset JSON
    └── seed_db.py                      # CLI to migrate DB & seed canonical company JSON
```

### 1.2 Layer & Module Summary

| Category | Location | Responsibility |
|---|---|---|
| **Frontend** | *None* | **Not Implemented.** No `frontend/` directory exists; `docker-compose.yml` has a commented-out Phase 11 placeholder. |
| **Backend API** | `backend/app/` | FastAPI application factory, JWT auth (`/auth`), company CRUD (`/companies`), health check (`/health`), structlog logging. |
| **Core** | `backend/core/` | Environment settings (`pydantic-settings`) and `AppError`/`ErrorCode` envelope. |
| **Database** | `backend/database/` | 9 SQLAlchemy 2.0 ORM tables, PostgreSQL/SQLite session factory, 2 Alembic migrations. |
| **Data Engine** | `backend/data_engine/` | Canonical financial schemas, deterministic synthetic generator, market/macro/EDGAR ingestors, normalization, identity/coverage validation. |
| **Risk Engine** | `backend/risk_engine/` | 40 deterministic financial/risk metrics across 7 dimensions, piecewise-linear 0–100 scoring, additive composite aggregation, weight sensitivity. |
| **ML & AI** | `backend/ml_engine/`, `backend/external_data/` | Production Isolation Forest + rolling Z/IQR baseline + SHAP/permutation explainability; research-only UCI supervised benchmark (LogReg, RF, HGB). |
| **Simulation** | `backend/simulation/` | Monthly Digital Twin recursion (`twin.py`), bounded scenario validator (`scenarios.py`), stress comparison & EBITDA waterfall (`stress.py`), OFAT sweeps (`sensitivity.py`). |
| **Multi-Agent** | `backend/agents/` | LangGraph `StateGraph` orchestration, ownership-guarded state channels, OpenAI-compatible LLM adapter, bounded tool executor (5/15 tools), numeric verifier. |
| **Tests** | `backend/tests/` | 756 automated tests (unit, property, golden, integration, agent). |

---

## PART 2 — PROJECT OVERVIEW

### 2.1 Abstract

**AI Business Risk** is an autonomous, deterministic-first business risk intelligence and stress-testing platform built in Python 3.12. It combines a 40-metric quantitative risk scoring engine across 7 financial and operational dimensions, an unsupervised Isolation Forest anomaly detector with SHAP explainability, a 36-month cash-flow Digital Twin simulator, a bounded scenario and stress-testing engine, and a LangGraph multi-agent orchestration layer that separates deterministic financial computation from LLM narrative synthesis and enforces post-hoc numeric verification.

### 2.2 Problem Statement

Traditional business risk tools suffer from two opposite limitations:
1. **Static ratio/ML classifiers** produce opaque single-point predictions (e.g., bankruptcy probability) without explaining multi-dimensional drivers, testing forward-looking macroeconomic or operational shocks, or enforcing accounting identities.
2. **Unconstrained LLM financial assistants** hallucinate financial figures, conflate correlations with causality, and lack deterministic reproducibility.

AI Business Risk addresses this gap by anchoring all numbers in pure, reproducible Python engines (`data_engine`, `risk_engine`, `ml_engine`, `simulation`) and constraining LLM agents to planning, qualitative interpretation, and untrusted scenario translation—every LLM output is schema-validated, bounds-checked, and numerically verified against committed engine state.

### 2.3 Target Users, Identified Risks & Differentiation

- **Target Users:** Financial risk analysts, corporate treasury/FP&A teams, credit underwriters, and researchers evaluating corporate distress and stress resilience.
- **Business Risks Identified:** Financial strength (margin compression, leverage, coverage), liquidity (cash runway, short-term coverage), market exposure (FX, rates, commodities, equity beta/VaR/ES), credit (DSO, Altman Z/Z'/Z'', Merton DD), operational (DIO/DPO/CCC, supplier concentration, single-source flags), concentration (HHI, CR1, CR3), macroeconomic exposure, and multivariate financial anomalies.
- **Differentiation from Basic Prediction Models:** Instead of a black-box classifier, the platform provides additive dimension-level risk decomposition, counterfactual Digital Twin stress testing with EBITDA waterfalls and covenant breach detection, and an auditable multi-agent workflow.

### 2.4 Objectives, Current Capabilities & Limitations

- **Implemented Capabilities:**
  - Deterministic synthetic company generation and canonical data validation with coverage gating.
  - 40-metric, 7-dimension quantitative risk scoring with exact additive contributions.
  - Unsupervised Isolation Forest anomaly detection + rolling Z-score/IQR baseline + exact SHAP / permutation attribution.
  - Monthly Digital Twin simulation (up to 36 months) with bounded scenarios, 8 presets, 6 breach rules, EBITDA waterfall, and 9-point OFAT sensitivity sweeps.
  - LangGraph multi-agent pipeline (`validate_data -> supervisor -> 4 specialists -> ml_anomaly -> aggregator -> supervisor_gate -> scenario -> stress_engine -> mitigation -> report -> numeric_verifier -> finalize`).
  - FastAPI server with JWT authentication and user-owned Company CRUD.
- **Key Limitations:**
  - **No Frontend UI** exists yet.
  - **Incomplete Domain API:** FastAPI exposes only `/health`, `/auth/*`, and `/companies/*`; analysis, simulation, stress, and report endpoints are not wired to HTTP routes.
  - **HGB Bankruptcy Model is Research-Only:** Trained on 95 UCI features and incompatible with the 27-feature production pipeline.
  - **XGBoost is Not Implemented.**
  - **No Saved Model Artifacts:** No `.joblib` models are persisted in the repository; `ml_anomaly` fits Isolation Forest per run on the company's periods.

---

## PART 3 — COMPLETE SYSTEM ARCHITECTURE

### 3.1 Architecture Overview

The system follows a strict layered architecture enforced by AST import tests (`backend/tests/unit/test_architecture_imports.py`):
- **Engines (`data_engine`, `risk_engine`, `ml_engine`, `simulation`)** are pure, deterministic, and never import `agents`, `app`, or `database`.
- **Agents (`agents`)** orchestrate engines and optional LLM calls over a 24-field `RiskState` without directly importing persistence (`database`).
- **API (`app`)** handles HTTP routing, JWT authentication, and PostgreSQL/SQLite persistence (`database`), though domain analysis/simulation routes are not yet exposed.

### 3.2 Overall System Architecture

```mermaid
flowchart TB
    User["Client / API Consumer (Postman / CLI)"] -->|HTTP + JWT| API["FastAPI Layer (backend/app)"]
    subgraph Implemented_API["Implemented HTTP Routes"]
        Health["GET /api/v1/health"]
        Auth["POST /auth/register, /login, GET /me"]
        Companies["CRUD /api/v1/companies"]
    end
    API --> Implemented_API
    Implemented_API --> DB[("PostgreSQL / SQLite\n9 ORM Tables")]

    subgraph Engines["Deterministic Core Engines (No LLM / No DB)"]
        DE["Data Engine\n(Contracts, Synthetic, Ingest, Validate)"]
        RE["Risk Engine\n(40 Metrics, 7 Dimensions, Composite)"]
        ML["ML Engine\n(Isolation Forest, Z/IQR Baseline, SHAP)"]
        SIM["Simulation Engine\n(Digital Twin, Scenarios, Stress, OFAT)"]
    end

    subgraph Agents["LangGraph Multi-Agent Layer (backend/agents)"]
        Graph["StateGraph + MemorySaver"]
        LLM["ChatModel Adapter\n(GLM / OpenAI / Ollama via httpx)"]
        Tools["Bounded Tool Executor\n(5/15 Tools, ThreadPool max_workers=2)"]
        Verifier["Numeric Verifier\n(Regex vs Result Pack)"]
    end

    Graph --> DE
    Graph --> RE
    Graph --> ML
    Graph --> SIM
    Graph <--> LLM
    Graph --> Tools
    Graph --> Verifier

    Note["Planned / Not Implemented:\n- React Frontend\n- Domain HTTP Endpoints (Analysis, Stress, Reports)\n- Production HGB 95-Feature Pipeline"]
```

### 3.3 Complete Data Flow

```mermaid
flowchart LR
    Raw["Canonical CompanyDataset\n(Synthetic / Manual / EDGAR)"] --> Val["validate_dataset()\n& Coverage Gate"]
    Val -->|Blocked| Fail["Terminal status='failed'\n(No Fabricated Scores)"]
    Val -->|Passed| Risk["QuantitativeRiskEngine\n40 Metrics -> 7 Dimensions -> Composite"]
    Val -->|Passed| ML["build_feature_frame() (27 features)\n-> IsolationForest + SHAP"]
    Val -->|Passed| Scen["Scenario Engine\nValidate / Clamp 1.25x / Presets"]
    Scen --> Twin["Digital Twin (run_twin)\nBaseline & Stressed (H<=36m)"]
    Twin --> Stress["Stress Engine (run_stress)\nKPI Deltas, 6 Breaches, EBITDA Waterfall"]
    Stress --> Mit["Mitigation Library\nRule-Mapped Candidates"]
    Risk --> Rep["ReportPack Assembler"]
    ML --> Rep
    Stress --> Rep
    Mit --> Rep
    Rep --> Ver["Numeric Verifier\n(0.5% rel / 0.05 abs)"]
    Ver -->|Pass| Done["status='completed'"]
    Ver -->|Fail >2 Retries| Review["status='needs_review'"]
```

### 3.4 ML Inference Workflow

```mermaid
flowchart TD
    P["Canonical Periods (sorted by period_end)"] --> F["build_feature_frame()\n27 scale-free features\n(14 base + ccc + 6 delta + 6 rollvol)"]
    F --> Drop["Drop incomplete rows\n(first 7 rows lack min_periods=8 rollvol)"]
    Drop --> Scale["Robust Scaling\n(x - median) / IQR"]
    Scale --> IF["IsolationForest\n(n_estimators=200, seed=42)"]
    IF --> Score["Rank-CDF Anomaly Score in [0, 1]\n& -decision_function >= threshold"]
    Score -->|Flagged| SHAP["shap.Explainer(decision_function)\nmax 50 bg samples, tol=1e-6"]
    SHAP -->|Additivity Fail / No SHAP| Perm["Deterministic Permutation Fallback\n(5 rounds, seed=42)"]
    SHAP -->|Success| Out["MLAnomaly + Top-5 SHAPDriver"]
    Perm --> Out

    UCI["HGB Classifier (Research-Only)\n95 UCI Features"] -.->|"status='insufficient_features'\n(68-feature gap)"| Unavailable["unavailable=True\n(Non-blocking)"]
```

### 3.5 Multi-Agent Communication (LangGraph Orchestration Topology)

```mermaid
flowchart TD
    START((START)) --> VD["validate_data\n[guarded]"]
    VD --> SUP["supervisor\n[guarded, LLM or deterministic]"]
    SUP --> FIN["financial\n[guarded, LLM]"]
    FIN --> MKT["market\n[guarded, LLM]"]
    MKT --> OPS["operational\n[guarded, LLM]"]
    OPS --> MAC["macro\n[guarded, LLM]"]
    MAC --> MLA["ml_anomaly\n[guarded, deterministic]"]
    MLA --> AGG["aggregator\n[guarded, deterministic]"]
    AGG --> GATE{"supervisor_gate\n[raw Command]"}
    GATE -->|"status=='failed'"| FINAL["finalize\n[guarded]"]
    GATE -->|"incomplete & replans < 1"| SUP
    GATE -->|"scenario.kind != 'none'"| ST["scenario_translator\n[raw, LLM/params]"]
    GATE -->|"scenario.kind == 'none'"| FINAL
    ST --> GB["guardrail_scenario_bounds\n[raw, deterministic]"]
    GB --> STRESS["stress_engine\n[raw, deterministic]"]
    STRESS --> MIT["mitigation\n[raw, deterministic]"]
    MIT --> REP["report\n[raw, deterministic]"]
    REP --> NV["numeric_verifier\n[raw, deterministic]"]
    NV --> FINAL
    FINAL --> END((END))
```

### 3.6 Database Entity Relationships

```mermaid
erDiagram
    users ||--o{ companies : "owns (user_id)"
    companies ||--o{ financial_periods : "has"
    financial_periods ||--o| financials : "1-to-1 (period_id)"
    companies ||--o{ analyses : "evaluated_by"
    aggregation_weights ||--o{ analyses : "weights_id (nullable)"

    users {
        uuid id PK
        text email UK
        text password_hash
        text role
        timestamptz created_at
        timestamptz updated_at
    }
    companies {
        uuid id PK
        uuid user_id FK
        text name
        text sector
        text currency
        text data_origin
        jsonb generator_config
        text edgar_cik
    }
    financial_periods {
        uuid id PK
        uuid company_id FK
        date period_start
        date period_end
        text frequency
        text source
    }
    financials {
        uuid id PK
        uuid period_id FK
        double revenue
        double ebitda
        double total_assets
        double total_debt
        jsonb customers
        jsonb quality_flags
    }
    analyses {
        uuid id PK
        uuid company_id FK
        uuid weights_id FK
        text status
        jsonb config
        jsonb input_snapshot
    }
    aggregation_weights {
        uuid id PK
        text name
        jsonb weights
        boolean is_default
    }
    market_cache {
        text symbol PK
        date date PK
        text source PK
        double close
        text license_tag
    }
    macro_cache {
        text series_id PK
        date date PK
        text source PK
        double value
        text license_tag
    }
    source_fetch_log {
        bigint id PK
        text url
        text source
        text status
        timestamptz fetched_at
    }
```

### 3.7 Scenario Simulation Workflow

```mermaid
flowchart LR
    In["ScenarioRequest\n(none | preset | params | text)"] -->|text| LLM["ChatModel -> TranslationCandidate\n(<=2 retries)"]
    In -->|preset| Pre["PRESET_PARAMS\n(8 frozen presets)"]
    In -->|params| Val["validate_params()"]
    LLM --> ValCand["validate_candidate()"]
    Pre --> Val
    ValCand --> Bounds
    Val --> Bounds["Bounds Check & 1.25x Clamp/Reject\n(AppError if > 1.25x)"]
    Bounds --> Confirm["Confirmation Status\n(pending_confirm -> validated)"]
    Confirm --> Base["run_twin(overrides=0)"]
    Confirm --> Str["run_twin(overrides=scenario)"]
    Base --> Comp["run_stress()\nKPIs + 6 Breaches + EBITDA Waterfall"]
    Str --> Comp
```

### 3.8 API Authentication Flow

```mermaid
sequenceDiagram
    participant C as Client
    participant A as FastAPI (/api/v1/auth)
    participant S as AuthService & security.py
    participant DB as Database (users)

    C->>A: POST /api/v1/auth/register {email, password, role}
    A->>S: hash_password() -> "sha256:{salt}:{digest}"
    S->>DB: INSERT INTO users
    S-->>A: create_access_token(sub=user.id, HS256, 60m)
    A-->>C: 201 Created {access_token, token_type="bearer", user}

    C->>A: GET /api/v1/companies (Authorization: Bearer <jwt>)
    A->>S: get_current_user() -> decode_access_token()
    S->>DB: SELECT * FROM users WHERE id = sub
    DB-->>A: User
    A->>DB: SELECT * FROM companies WHERE user_id = User.id
    A-->>C: 200 OK [CompanySummary]
```

---

## PART 4 — DATASETS AND DATA ENGINEERING

### 4.1 Datasets Inspected

| Dataset | Source & Path | Records | Features | Target Variable | Labels Verified? |
|---|---|---|---|---|---|
| **Synthetic Canonical Companies** | `backend/data_engine/ingest/synthetic.py` | Configurable (default 24 monthly periods/company) | 25+ numeric statement fields + exposures + concentration buckets | Optional injected anomaly labels (`AnomalyInjection`) | Yes (synthetic ground truth) |
| **UCI Taiwanese Bankruptcy Prediction (id 572)** | `data/raw/uci/data.csv` (DOI `10.24432/C5004D`, CC BY 4.0) | 6,819 | 95 (96 cols minus `Bankrupt?` and constant ` Net Income Flag`) | `Bankrupt?` (0: 6,599 [96.77%], 1: 220 [3.23%]) | Yes |
| **Kaggle Bankruptcy (`Bankruptcy.csv`)** | `data/raw/kaggle/bankruptcy/Bankruptcy.csv` | 5,000 | 64 anonymized ratios (`Attr1`–`Attr64`) + `ID` | **None** (unlabeled competition test matrix) | **No** |
| **Kaggle Financial Statements (`Financial Statements.csv`)** | `data/raw/kaggle/financial statements/Financial Statements.csv` | 161 (12 companies) | 20 numeric financial columns (`Company`, `Year`, `Category` excluded) | **None** | **No** |

### 4.2 Data Cleaning, Preprocessing & Leakage Prevention

- **Synthetic Data (`synthetic.py`):** Deterministic RNG (`np.random.default_rng(seed)`). Accounting identities hold by construction (`equity` is the balance-sheet plug, `gross_profit = revenue - cogs`, `current_assets = cash + receivables + inventory`).
- **Production ML Preprocessing (`backend/ml_engine/features.py`):**
  - Strictly excludes `FORBIDDEN_COLUMNS` (`company_id`, `period_start`, `period_end`, `sector`, `size`, `health`, `seed`, `label`, `anomaly`, etc.).
  - Computes 27 scale-free ratios, period-over-period deltas, and trailing 12-period rolling volatilities (`MIN_ROLLING_OBS = 8`).
  - No silent imputation: incomplete rows are dropped via `frame.dropna()` inside `fit_isolation_forest()`.
  - Robust scaling (`(x - median) / IQR`, with `iqr = 1.0` fallback if `iqr == 0`) is fit on training rows only.
- **UCI Benchmark Preprocessing (`backend/external_data/uci_benchmark.py`):**
  - 0 missing cells, 0 non-finite cells, 0 duplicate rows. Drops constant ` Net Income Flag`.
  - Stratified 80/20 split (`train`: 5,455 rows, 176 positives; `test`: 1,364 rows, 44 positives; `seed=42`).
  - `StandardScaler` for `LogisticRegression` is wrapped inside a `sklearn.pipeline.Pipeline` so scaling is fit inside each CV fold only.
- **Dataset Limitations:**
  - UCI 572 has no documented prediction horizon, company IDs, or dates—a random stratified split is not out-of-time validation.
  - Kaggle `Bankruptcy.csv` and `Financial Statements.csv` lack target labels, so supervised evaluation (PR-AUC, ROC-AUC, F1) cannot be computed on them.

---

## PART 5 — FINANCIAL INTELLIGENCE ENGINE

The deterministic Quantitative Risk Engine (`backend/risk_engine/`) computes **40 metrics** across **7 equal-weighted dimensions** (`1/7` each by default) and maps each metric to a `0–100` risk score (higher = higher risk) via piecewise-linear interpolation (`interpolate_score()` in `registry.py`).

### 5.1 Severity Classification (`backend/risk_engine/contracts.py`)

| Score Range | Severity Label |
|---|---|
| $0 \le S < 25$ | `Low` |
| $25 \le S < 50$ | `Moderate` |
| $50 \le S < 75$ | `High` |
| $75 \le S \le 100$ | `Critical` |

### 5.2 Key Formulas & Implementations

1. **Profitability Ratios (`backend/risk_engine/metrics/financial_strength.py`):**
   - **Gross Margin (%):** $\text{GM} = \frac{\text{gross\_profit}}{\text{revenue}} \times 100$ (fallback $\text{gross\_profit} = \text{revenue} - \text{cogs}$). If $\text{revenue} \le 0$, `forced_score = 100.0`.
   - **Operating Margin (%):** $\text{OM} = \frac{\text{ebit}}{\text{revenue}} \times 100$.
   - **Net Margin (%):** $\text{NM} = \frac{\text{net\_income}}{\text{revenue}} \times 100$.
   - **ROA (%):** $\frac{\text{net\_income}}{\text{total\_assets}} \times 100$; **ROE (%):** $\frac{\text{net\_income}}{\text{equity}} \times 100$.
2. **Solvency & Coverage (`financial_strength.py`):**
   - **Debt-to-Equity:** $\frac{\text{total\_debt}}{\text{equity}}$; **Debt-to-EBITDA:** $\frac{\text{total\_debt}}{\text{ebitda}}$.
   - **Interest Coverage:** $\frac{\text{ebit}}{\text{interest\_expense}}$; **DSCR:** $\frac{\text{ebitda} - \text{capex} - \text{tax}}{\text{interest\_expense} + \text{st\_debt}}$.
3. **Liquidity Indicators (`backend/risk_engine/metrics/liquidity.py`):**
   - **Current Ratio:** $\frac{\text{current\_assets}}{\text{current\_liabilities}}$ (if $\text{CL} \le 0$, `forced_score = 5.0`).
   - **Quick Ratio:** $\frac{\text{current\_assets} - \text{inventory}}{\text{current\_liabilities}}$.
   - **Cash Ratio:** $\frac{\text{cash}}{\text{current\_liabilities}}$.
   - **Cash Runway (months)** & **ST Obligation Coverage**.
4. **Credit & Altman Z-Score (`backend/risk_engine/metrics/credit.py`):**
   - **Days Sales Outstanding (DSO):** $\frac{\text{receivables}}{\text{revenue}} \times 30$ (monthly) or $\times 365$ (annual).
   - **Altman Z-Score** (auto-selected by sector and public status; `re` uses `net_income` as proxy if retained earnings is absent):
     - **Original $Z$ (Public Manufacturer):** $Z = 1.2 X_1 + 1.4 X_2 + 3.3 X_3 + 0.6 X_4 + 1.0 X_5$ (cutoffs: $1.81 / 2.99$).
     - **Private Manufacturer $Z'$:** $Z' = 0.717 X_1 + 0.847 X_2 + 3.107 X_3 + 0.420 X_4 + 0.998 X_5$ (cutoffs: $1.23 / 2.675$).
     - **Non-Manufacturer $Z''$:** $Z'' = 6.56 X_1 + 3.26 X_2 + 6.72 X_3 + 1.05 X_4$ (cutoffs: $1.10 / 2.60$).
     - Where $X_1 = \frac{\text{WC}}{\text{TA}}$, $X_2 = \frac{\text{RE}}{\text{TA}}$, $X_3 = \frac{\text{EBIT}}{\text{TA}}$, $X_4 = \frac{\text{Equity}}{\text{TL}}$, $X_5 = \frac{\text{Revenue}}{\text{TA}}$.
   - **Merton Distance to Default (`merton_dd`):** Optional listed-mode metric.
5. **Operational & Concentration (`operational.py`, `concentration.py`):**
   - **DIO, DPO, Cash Conversion Cycle ($\text{CCC} = \text{DSO} + \text{DIO} - \text{DPO}$)**, `opex_rigidity`, `single_source_flags`.
   - **HHI:** $\sum s_i^2$, **CR1** (top-1 share), **CR3** (sum of top-3 shares).
6. **Composite Aggregation (`backend/risk_engine/scoring.py`):**
   - Dimension score: $S_d = \frac{1}{N_{\text{avail}}} \sum_{m \in \text{avail}} S_m$.
   - Composite score: $S_{\text{composite}} = \sum_{d \in \text{avail}} w'_d S_d$ where $w'_d = \frac{w_d}{\sum_{k \in \text{avail}} w_k}$.
   - **Distinction:** `financial_risk_score` (`composite.score`) is 100% deterministic; ML `anomaly_score` and LLM narrative findings never alter it.

---

## PART 6 — COMPLETE MACHINE LEARNING ANALYSIS

### 6.1 Model Inventory & Separation of Concerns

| Output / Model | Type | Status | Implementation |
|---|---|---|---|
| `financial_risk_score` | Deterministic Rule/Formula Engine | **Production** | `backend/risk_engine/engine.py` |
| `anomaly_score` (**Isolation Forest**) | Unsupervised ML | **Production** | `backend/ml_engine/models.py`, `train.py` |
| **Rolling Z-Score / IQR** | Statistical Baseline | **Production (Baseline)** | `backend/ml_engine/baseline.py` |
| **SHAP / Permutation** | Explainability | **Production** | `backend/ml_engine/explain.py` |
| **HistGradientBoostingClassifier** | Supervised ML (`bankruptcy_probability`) | **Research-Only (Incompatible)** | `backend/external_data/uci_benchmark.py`, `backend/ml_engine/hist_gradient_boosting.py` |
| **RandomForest / LogisticRegression / Dummy** | Supervised ML Benchmark | **Research-Only** | `backend/external_data/uci_benchmark.py` |
| **XGBoost** | Supervised ML | **Not Implemented** | Absent from `pyproject.toml` and codebase (`uci_benchmark.py:102`) |

### 6.2 Production Model: Isolation Forest (`backend/ml_engine/models.py`)

- **Purpose:** Detect multivariate anomalous financial periods without requiring ground-truth labels.
- **Input Features:** 27 scale-free features (`backend/ml_engine/features.py`): 14 base ratios + `ccc` + 6 deltas + 6 rolling volatilities (`ROLLING_WINDOW=12`, `MIN_ROLLING_OBS=8`).
- **Preprocessing:** Drops incomplete rows (`dropna()`), scales each feature via training-set `(x - median) / IQR`.
- **Hyperparameters:** `n_estimators=200`, `max_samples="auto"`, `max_features=1.0`, `bootstrap=False`, `random_state=42`, `n_jobs=1`.
- **Output (`anomaly_score`):** Rank-CDF normalized score in $[0, 1]$ computed over pooled `[-train_decision, -current_decision]`. Binary flag triggered when `-decision_function >= threshold_from_expected_rate(expected_rate)` (agent node uses `EXPECTED_ANOMALY_RATE = 4/24`).
- **Saved Artifacts:** None committed in repo; `train.py` provides `train_artifact()` / `load_artifact()` (`model.joblib` + `metadata.json`). In the agent graph (`make_ml_anomaly_node`), Isolation Forest is fit on-the-fly per company dataset.
- **Metrics on External Kaggle Datasets:** `evaluation_available: false` (no ground-truth labels exist in `Bankruptcy.csv` or `Financial Statements.csv`). On `Bankruptcy.csv` (5,000 rows), 834 rows were flagged; on `Financial Statements.csv` (161 rows), 27 rows were flagged (`data/processed/kaggle/run_summary.json`).

### 6.3 Statistical Baseline: Rolling Z-Score & IQR (`backend/ml_engine/baseline.py`)

- **Algorithm:** Trailing-window (`window=12`, `min_periods=8`) per-feature Z-score (`z_threshold=3.0`) and Tukey IQR fence (`iqr_multiplier=1.5`). No future leakage.
- **Output:** Binary flag if any feature breaches `z >= 3.0` or IQR bounds; period score is $\max(\text{z\_value})$.

### 6.4 Research-Only Supervised Benchmark: UCI 572 (`backend/external_data/uci_benchmark.py`)

- **Dataset:** UCI Taiwanese Bankruptcy Prediction (6,819 rows, 95 features, 3.23% positive prevalence).
- **Split & Validation:** 80/20 stratified split (`seed=42`, train=5,455, test=1,364); 5-fold `StratifiedKFold` on training set to select F1-maximizing operating threshold.
- **Verified Held-Out Test Results (`data/processed/uci-bankruptcy/benchmark_results.json`):**

| Model | PR-AUC (AP) | ROC-AUC | Precision | Recall | F1 | Balanced Acc | Threshold | Confusion Matrix `[[TN, FP], [FN, TP]]` |
|---|---|---|---|---|---|---|---|---|
| `DummyClassifier(stratified)` | 0.0320 | 0.4939 | 0.0323 | 1.0000 | 0.0625 | 0.5000 | 0.0000 | `[[0, 1320], [0, 44]]` |
| `LogisticRegression` (`balanced`) | 0.3190 | 0.9171 | 0.3562 | 0.5909 | 0.4444 | 0.7777 | 0.8703 | `[[1273, 47], [18, 26]]` |
| `RandomForest` (`300`, `balanced`) | 0.4955 | 0.9528 | 0.4333 | 0.5909 | 0.5000 | 0.7826 | 0.3867 | `[[1286, 34], [18, 26]]` |
| `HistGradientBoosting` (`seed=42`) | **0.5238** | **0.9540** | 0.4510 | 0.5227 | 0.4842 | 0.7508 | 0.0415 | `[[1292, 28], [21, 23]]` |

- **Feature Compatibility (`docs/ml-engine/feature-compatibility.md`):** **INCOMPATIBLE** with production. HGB expects 95 UCI features; production `ml_engine/features.py` generates 27 features (a 68-feature gap). `run_hist_gradient_boosting_inference()` in `backend/ml_engine/hist_gradient_boosting.py` safely returns `status="unavailable"` or `"insufficient_features"` without fabricating predictions.

---

## PART 7 — EXPLAINABLE AI

Implemented in `backend/ml_engine/explain.py`:
- **Scope:** Explains **Isolation Forest** `decision_function` predictions only (not wired to HGB or the deterministic Risk Engine).
- **Mechanism:** Uses `shap.Explainer(fitted.model.decision_function, masker, seed=42)` with `shap.maskers.Independent(background, max_samples=50)`. Global NumPy RNG state is pinned and restored for reproducibility.
- **Additivity Guard:** Verifies $|\text{base\_value} + \sum \text{values} - \text{decision}(x)| \le 10^{-6}$ (`ADDITIVITY_TOL`). If SHAP is unavailable or fails the additivity check, falls back to deterministic permutation importance (`PERMUTATION_ROUNDS=5`, `PERMUTATION_SEED=42`).
- **Presentation:** `explain_flagged_period()` returns top-$k$ (`top_k=5`) `DriverContribution` items tagged `"pushes_anomalous"` (`value < 0`) or `"pushes_normal"` (`value >= 0`), plus an explicit causality disclaimer (`CAUSALITY_DISCLAIMER`).

---

## PART 8 — MULTI-AGENT SYSTEM

Implemented in `backend/agents/` using `langgraph==1.2.15` and `langchain-core==1.6.10`.

### 8.1 State, Ownership & Audit Integrity

- **State:** 24-field `RiskState` (`state.py`) mirrored by `GraphState` (`graph_state.py`).
- **Ownership (`_wrapper.py`):** `FIELD_OWNERS` maps every field to its allowed writer(s). `guarded_node()` strips node-supplied `guardrail_events`/`errors`, rejects cross-owner or immutable-field writes, and emits contiguous `seq`-numbered `GuardrailEvent` records.
- **Audit Reducers (`graph_state.py`):** `append_guardrail_events` rejects duplicate or stale `seq` values (`DuplicateEventError`, `StaleSnapshotError`), captured cleanly by `run_graph_compact()` in `runner.py`.

### 8.2 Agent & Node Inventory

| Node | Type | Responsibility | Model / Engine | Output Channel |
|---|---|---|---|---|
| `validate_data` | Deterministic | Validates `CompanyDataset` & enforces coverage gate | `data_engine.validate` | `data`, `status` (fail-fast) |
| `supervisor` | LLM / Deterministic fallback | Builds `SupervisorPlan` across specialists | `ChatModel` (`orchestration.py`) | `plan`, `next_agent` |
| `financial`, `market`, `operational`, `macro` | LLM / Deterministic degrade | Produce narrative `AgentFinding`s (no fabricated numbers) | `ChatModel` (`orchestration.py`) | `findings` |
| `ml_anomaly` | Deterministic | Fits Isolation Forest + SHAP on `data.financials` | `ml_engine` | `ml` |
| `aggregator` | Deterministic | Runs `QuantitativeRiskEngine.evaluate_company()` | `risk_engine` | `dimension_scores`, `composite` |
| `supervisor_gate` | Deterministic (`Command`) | Routes to replan (`<=1`), `scenario_translator`, or `finalize` | `orchestration.py` | `counters`, `guardrail_events` |
| `scenario_translator` | LLM (`text`) / Deterministic (`params`/`preset`) | Translates & validates `ScenarioRequest` via `simulation.scenarios` | `ChatModel` + `simulation` | `scenario` |
| `guardrail_scenario_bounds` | Deterministic | Re-validates scenario bounds & emits audit event | `simulation.scenarios` | `guardrail_events` |
| `stress_engine` | Deterministic | Runs `run_stress()` if scenario is `validated` | `simulation.stress` | `sim_baseline`, `sim_stressed`, `stress_comparison` |
| `mitigation` | Deterministic | Maps breached rules to `_LIBRARY` entries | `mitigation.py` | `mitigations` |
| `report` | Deterministic | Assembles `ReportPack` from committed state | `report.py` | `report` |
| `numeric_verifier` | Deterministic | Regex-checks report numbers vs result pack (`0.5%` rel / `0.05` abs) | `numeric_verifier.py` | `verification`, `status` |
| `finalize` | Deterministic | Sets `status="completed"` unless already `failed`/`needs_review` | `deterministic.py` | `status` |

### 8.3 Tool Execution & LLM Error Handling

- **Tool Executor (`backend/agents/tools/executor.py`):** `ThreadPoolExecutor(max_workers=2)`, 30s per-tool / 120s per-agent / 600s per-run deadlines, up to 2 retries on idempotent retryable tools. **5 of 15** tools in `PERMISSION_MATRIX` are implemented (`get_financials`, `compute_ratios`, `compute_altman_z`, `get_run_status`, `list_presets`).
- **LLM Adapter (`backend/agents/llm.py`):** `OpenAICompatChatModel` over `httpx` (`glm`, `openai`, `ollama`; `gemini`/`anthropic` return `None`). If unconfigured or `ProviderUnavailable`, specialists degrade (`status="degraded"`) while the deterministic pipeline completes normally.

---

## PART 9 — SCENARIO SIMULATION AND STRESS TESTING

Implemented in `backend/simulation/`:
- **Digital Twin (`twin.py`, `TWIN_VERSION = "1.0.0"`):** Pure monthly recursion ($t = 1 \dots H$, $H \le 36$, default $12$) deriving `[R]`/`[A]` assumptions from trailing 12 months (`assumptions.py`). Models revenue growth, supply capacity ceiling (`Capacity0`), FX demand elasticity, commodity/FX cost passthrough, floating/fixed debt interest split, revolver draws at `r0 + 200 bps` (`FUNDING_PREMIUM = 0.02`), minimum cash buffer, and `funding_gap`.
- **Scenario Engine (`scenarios.py`, `SCENARIO_VERSION = "1.0.0"`):**
  - 10 shock fields (`revenue_change_pct`, `cogs_change_pct`, `opex_change_pct`, `interest_rate_change_pp`, `fx_change_pct`, `commodity_price_change_pct`, `supplier_disruption_pct`, `capex_change_pct`, `ar_days_change`, `one_off_cost`).
  - Values within `1.25x` of bounds are clamped with a `GuardrailEvent`; values beyond `1.25x` are rejected with `AppError(SCENARIO_OUT_OF_BOUNDS)`.
  - 8 frozen presets: `recession`, `inflation`, `rate_shock`, `fx_shock`, `commodity_shock`, `demand_collapse`, `supplier_disruption`, `combined_stress`.
- **Stress Testing (`stress.py`, `STRESS_VERSION = "1.0.0"`):**
  - Runs baseline (zero overrides) vs stressed twin.
  - Compares 6 KPIs (`revenue`, `ebitda`, `net_income`, `min_cash`, `runway`, `min_dscr`).
  - Evaluates 6 breach rules (`runway_below_6_months`, `dscr_below_1_2`, `interest_coverage_below_1_5`, `cash_below_buffer`, `funding_gap_occurred`, `current_ratio_proxy_below_1`).
  - Computes monthly-then-sum EBITDA waterfall (`revenue_effect`, `input_cost_effect`, `opex_effect`, `other_one_off`) + below-EBITDA bridge (`interest_effect`, `tax_effect`), verified to close within `0.5%` (`WATERFALL_CLOSURE_REL = 0.005`).
- **Counterfactual / Sensitivity (`sensitivity.py`):** 9-point OFAT sweeps across the 9 bounded shock fields (`MAX_SWEEP_RUNS = 10`).

---

## PART 10 — BACKEND AND API

Entry point: `backend/app/main.py` (`create_app()`). Configured with `structlog` JSON logging (`logging.py`) and global `AppError` exception handler mapping `VALIDATION_ERROR` (422), `UNAUTHORIZED` (401), `FORBIDDEN` (403), `NOT_FOUND` (404), `RATE_LIMITED` (429), and fallback 500. No CORS middleware is configured.

### 10.1 Implemented Endpoints

| Method | Endpoint | Purpose | Auth | Request | Response | Errors | Database |
|---|---|---|---|---|---|---|---|
| `GET` | `/api/v1/health` | Health check | No | None | `{status, db, llm, version}` | 500 | `SELECT 1` |
| `POST` | `/api/v1/auth/register` | Register user | No | `{email, password, role}` | `201` `TokenResponse` | 422 | Insert `users` |
| `POST` | `/api/v1/auth/login` | Login user | No | `{email, password}` | `200` `TokenResponse` | 401 | Query `users` |
| `GET` | `/api/v1/auth/me` | Current user | JWT | None | `200` `UserResponse` | 401 | Query `users` |
| `POST` | `/api/v1/companies` | Create company | JWT | `CompanyCreate` | `201` `CompanyDetail` | 401, 422 | Insert `companies` |
| `GET` | `/api/v1/companies` | List owned companies | JWT | None | `200` `list[CompanySummary]` | 401 | Query `companies` |
| `GET` | `/api/v1/companies/{company_id}` | Get owned company | JWT | Path `company_id` | `200` `CompanyDetail` | 401, 404 | Query `companies` |
| `PUT` | `/api/v1/companies/{company_id}` | Update owned company | JWT | `CompanyUpdate` | `200` `CompanyDetail` | 401, 404, 422 | Update `companies` |
| `DELETE` | `/api/v1/companies/{company_id}` | Delete owned company | JWT | Path `company_id` | `204 No Content` | 401, 404 | Delete `companies` |

> [!WARNING]
> **Unimplemented M8 Endpoint Groups:** Financial data upload/retrieval, risk analysis execution, risk assessment retrieval, scenarios, stress testing, mitigation candidates, breach policies, reports, and history endpoints do **not** exist in `backend/app/api/`.

---

## PART 11 — DATABASE ANALYSIS

- **Technology:** PostgreSQL 16 (dev/Docker) and SQLite (tests) via SQLAlchemy 2.0 (`JSONType` maps to `JSONB` on PG, `JSON` on SQLite; `BigIntPK` maps to `BigInteger` on PG, `Integer` on SQLite).
- **Tables (9 in `backend/database/models.py`):** `users`, `companies`, `financial_periods`, `financials`, `analyses`, `aggregation_weights`, `market_cache`, `macro_cache`, `source_fetch_log`.
- **Key Constraints:** `companies.user_id` FK -> `users.id` (`ON DELETE CASCADE`, `NOT NULL`), `financial_periods` unique `(company_id, period_end, source)`, `financials.period_id` unique FK, `users.email` unique, `CheckConstraint` on `data_origin`, `frequency`, `analyses.status`, `users.role`.
- **Migrations vs `create_all()`:** Alembic (`backend/database/migrations/versions/0001_core_tables.py`, `0002_add_company_user_owner.py`) manages incremental schema evolution. `test_migrations.py` verifies `upgrade head` -> `downgrade base` -> `upgrade head` matches `Base.metadata` on SQLite. Live PostgreSQL migration state was not tested in this read-only audit.

---

## PART 12 — AUTHENTICATION AND SECURITY

- **Strengths:** Strict Pydantic `extra="forbid"` schemas; `UserResponse` explicitly projects fields to prevent `password_hash` leaks; `CompanyService` enforces `owner_id` isolation on all CRUD operations; SQLAlchemy ORM parameterizes all queries (SQL injection protection); secrets are loaded from environment variables.
- **Weaknesses:**
  1. **Single-round SHA-256 password hashing** (`security.py:30-34`) instead of a slow KDF (`bcrypt`, `argon2`, or `PBKDF2`).
  2. **Hardcoded dev JWT fallback secret** (`"dev-only-change-me-in-production-"` in `security.py:19`) if `JWT_SECRET_KEY` is unset.
  3. **Self-assigned role on registration:** `UserCreate` accepts `role: str = "analyst"` directly from the unauthenticated `/register` payload (`auth.py:28`), allowing a caller to pass `"admin"`.
  4. **No CORS middleware** configured in `main.py` and **no automated tests** for `/auth` or `/companies` endpoints.

---

## PART 13 — FRONTEND ANALYSIS

**Not Implemented.** There is no `frontend/` directory, no React/Vite/TypeScript code, and no UI components anywhere in the repository. `docker-compose.yml` explicitly notes `# frontend:  # added in Phase 11 (React + Vite + TS)`.

---

## PART 14 — TESTING AND QUALITY ASSURANCE

Executed `.\.venv\Scripts\pytest.exe -q --tb=short` (Python 3.12.10) during this audit:
- **Total:** 756 tests
- **Passed:** 745
- **Failed:** 11
- **Skipped / Errors:** 0 skipped, 0 collection errors (6 warnings)
- **Duration:** 75.52s

### Failure Analysis (Pre-existing in Working Tree)

1. **10 Database/Storage Failures (`sqlite3.IntegrityError: NOT NULL constraint failed: companies.user_id`):**
   - `backend/tests/integration/test_models.py` (6 failures)
   - `backend/tests/test_cli.py::test_seed_cli_migrates_and_persists_without_create_all` (1 failure)
   - `backend/tests/test_storage.py` (3 failures)
   - **Root Cause:** Uncommitted M8 changes added `NOT NULL` `companies.user_id` without updating Phase 2/3 tests and `save_company()` callers to supply a `User` / `user_id`.
2. **1 Architecture Import Test Failure:**
   - `backend/tests/unit/test_architecture_imports.py::test_agents_layer_never_imports_persistence_layers` failed with `IndentationError: unexpected indent` on `= @()` caused by stray untracked scratch files (`backend/agents/fix_stress.py`, `backend/agents/nodes/test_py.py`).

---

## PART 15 — MILESTONE-BY-MILESTONE REPORT (M1–M8)

| Milestone | Scope | Key Modules | Final Status | Notes |
|---|---|---|---|---|
| **M1** | Foundation, Config, Logging, Errors | `backend/core/`, `backend/app/logging.py`, `pyproject.toml` | **Complete and verified** | Unit tests pass. |
| **M2** | Database Schema & Migrations | `backend/database/models.py`, `migrations/0001`, `0002` | **Implemented, verification pending** | `test_migrations.py` passes, but `0002` broke 10 Phase 2/3 DB tests. |
| **M3** | Data Engine (Contracts, Synthetic, Ingest, Validate) | `backend/data_engine/` | **Implemented, verification pending** | Core logic passes unit tests; `storage.py` fails 3 tests due to `user_id` FK. |
| **M4** | Quantitative Risk Engine (40 Metrics, 7 Dimensions) | `backend/risk_engine/` | **Complete and verified** | Unit, property, and golden tests pass. |
| **M5** | ML Anomaly Engine, Baseline & SHAP | `backend/ml_engine/` | **Complete and verified** | Isolation Forest, rolling Z/IQR, SHAP/permutation pass all tests. |
| **M6** | Digital Twin, Scenario Engine & Stress Testing | `backend/simulation/` | **Complete and verified** | Twin, scenarios, stress, sensitivity, golden & property tests pass. |
| **M7** | External Evaluation & UCI 572 Benchmark (HGB) | `backend/external_data/`, `hist_gradient_boosting.py` | **Research-only** | UCI benchmark verified (`HGB PR-AUC 0.5238`); incompatible with 27-feature prod pipeline. |
| **M8** | Multi-Agent Orchestration & FastAPI Domain API | `backend/agents/`, `backend/app/api/` | **Partially complete** | LangGraph pipeline (M1–M5) passes agent tests; 5/15 tools implemented; API has only `/health`, `/auth`, `/companies` (no domain routes, no API auth/company tests). |

---

## PART 16 — INSTALLATION AND EXECUTION GUIDE (WINDOWS)

1. **Prerequisites:** Python 3.12+ (`.venv` uses 3.12.10), PostgreSQL 16 (or Docker Desktop), Git.
2. **Virtual Environment & Dependencies:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -e ".[dev]"
   ```
3. **Environment Configuration:**
   ```powershell
   Copy-Item .env.example .env
   # Set DATABASE_URL, JWT_SECRET_KEY, and optional LLM_PROVIDER / GLM_API_KEY
   ```
4. **PostgreSQL & Migrations:**
   ```powershell
   docker compose up -d db
   alembic upgrade head
   ```
5. **Seed Synthetic Company (note: requires valid `user_id` after M8 migration):**
   ```powershell
   python scripts/generate_company.py --help
   python scripts/seed_db.py --help
   ```
6. **Start FastAPI Backend:**
   ```powershell
   uvicorn backend.app.main:app --reload --host 0.0.0.0 --port 8000
   ```
7. **Postman Testing:** Import `docs/postman/AI_Business_Risk_M8.postman_collection.json` and `docs/postman/AI_Business_Risk_M8.postman_environment.json` (covers `/auth/register` and `/auth/login`).
8. **Run Automated Tests:**
   ```powershell
   .\.venv\Scripts\pytest.exe -q
   ```

---

## PART 17 — DEPLOYMENT ANALYSIS

- **Current State:** **Local-only.** Configured with `Dockerfile` and `docker-compose.yml` (`db` + `backend`).
- **Proposed / Unimplemented Deployment:**
  - Frontend (Vercel / React + Vite + TS): **Not implemented** (commented out in `docker-compose.yml`).
  - Cloud Backend (Oracle Cloud): **Not implemented** (no IaC, Terraform, or CI/CD deployment manifests).
  - Pre-trained ML Artifacts: **Not persisted** in repository.

---

## PART 18 — PROJECT RESULTS, LIMITATIONS AND FUTURE SCOPE

- **Technical Achievements:** 745 passing tests; 40-metric deterministic risk engine; 36-month Digital Twin with 0.5% EBITDA waterfall closure; reproducible UCI 572 benchmark (`HGB PR-AUC 0.5238`, `RF F1 0.5000`); ownership-guarded LangGraph pipeline with numeric verification.
- **Limitations:** Missing domain API endpoints (analysis, stress, reports); no frontend; 11 failing tests from M8 `user_id` migration & stray agent files; weak SHA-256 password hashing; HGB 95-vs-27 feature mismatch; 10/15 agent tools unimplemented; no live PostgreSQL test run in this audit.
- **Future Scope (Not Implemented):** Document upload & PDF/Excel/CSV parsing, completing the remaining 10 agent tools and M8 domain API routes, React/Vite frontend (Phase 11), `bcrypt`/`argon2` password hashing, and cloud deployment.

---

## PART 19 — FINAL PROJECT ASSESSMENT

| Dimension | Rating / Assessment |
|---|---|
| **Overall Architecture** | **Strong** — Clean separation between deterministic engines, agent orchestration, and API/DB layers. |
| **ML Implementation** | **Strong (Unsupervised) / Research-Only (Supervised)** — Clean leakage controls and honest external evaluation. |
| **Financial Reliability** | **Very High** — Exact accounting identities, explicit `MISSING_INPUT`/`FLAGGED` states, zero silent fabrication. |
| **Agent Architecture** | **Strong** — `FIELD_OWNERS`, pure audit reducers, bounded tool executor, and deterministic `numeric_verifier`. |
| **Backend Maturity** | **Early / Incomplete** — Only `/health`, `/auth`, `/companies` exist; domain endpoints missing. |
| **Database Reliability** | **Moderate** — Clean 9-table schema & Alembic migrations, but `0002` broke 10 existing tests. |
| **Security** | **Needs Hardening** — Single-round SHA-256 hashing, dev JWT fallback, self-assigned `role` on `/register`. |
| **Testing Quality** | **High** — 756 tests including property-based (Hypothesis-style) and golden snapshot tests. |

### Top 15 Technical Evaluation Questions & Grounded Answers

1. **How do you prevent LLMs from hallucinating financial numbers?**  
   *Answer:* All financial calculations run in deterministic engines (`risk_engine`, `ml_engine`, `simulation`). `numeric_verifier.py` regex-extracts numbers from generated reports and checks them against committed state within `0.5%` relative / `0.05` absolute tolerance, routing to `needs_review` after 2 failed retries.
2. **How are `financial_risk_score`, `anomaly_score`, and `bankruptcy_probability` separated?**  
   *Answer:* `financial_risk_score` is deterministic (40 metrics, 7 dimensions); `anomaly_score` is unsupervised Isolation Forest rank-CDF in `[0, 1]`; `bankruptcy_probability` is research-only HGB on 95 UCI features (returns `unavailable` in production).
3. **Why is HistGradientBoosting not used in production?**  
   *Answer:* It expects 95 UCI features while `backend/ml_engine/features.py` produces 27 features; `hist_gradient_boosting.py` refuses to zero-fill the 68 missing features.
4. **Why are there no PR-AUC/F1 metrics for the Kaggle datasets?**  
   *Answer:* Both `Bankruptcy.csv` (competition test matrix) and `Financial Statements.csv` lack ground-truth target labels (`evaluation_available: false`).
5. **How does the Digital Twin handle cash shortfalls?**  
   *Answer:* When cash falls below the minimum buffer, it draws on a revolver at `r0 + 200 bps` (`FUNDING_PREMIUM = 0.02`) and flags `funding_gap` if financing is exhausted.
6. **How are scenario inputs bounded against extreme LLM proposals?**  
   *Answer:* `scenarios.py` enforces `FIELD_BOUNDS`; values within `1.25x` are clamped with an audit event, and values beyond `1.25x` raise `SCENARIO_OUT_OF_BOUNDS`.
7. **How does the EBITDA waterfall verify accounting closure?**  
   *Answer:* `stress.py` decomposes `revenue_effect`, `input_cost_effect`, `opex_effect`, and `other_one_off` monthly-then-summed and asserts closure within `0.5%` (`WATERFALL_CLOSURE_REL`).
8. **How is state mutation controlled in LangGraph?**  
   *Answer:* `FIELD_OWNERS` in `_wrapper.py` restricts each of the 24 `RiskState` fields to specific owner nodes, stripping unauthorized writes and emitting `GuardrailEvent`s.
9. **What happens if the LLM provider is down or unconfigured?**  
   *Answer:* `get_chat_model()` returns `None` or raises `ProviderUnavailable`; specialists degrade (`status="degraded"`) and the deterministic core still completes.
10. **How are agent tools bounded?**  
    *Answer:* `executor.py` uses `ThreadPoolExecutor(max_workers=2)` with 30s tool, 120s agent, and 600s run deadlines, plus `<=2` retries for idempotent tools.
11. **What is the current test status and why did 11 tests fail?**  
    *Answer:* 745/756 passed. 10 failed due to `companies.user_id` `NOT NULL` added in M8 (`0002`); 1 failed due to stray untracked files in `backend/agents/`.
12. **Which M8 API endpoints are actually implemented?**  
    *Answer:* Only `/api/v1/health`, `/api/v1/auth/{register,login,me}`, and `/api/v1/companies` CRUD. Domain analysis, stress, and report routes are not yet built.
13. **What are the biggest security gaps in the current API?**  
    *Answer:* Single-round SHA-256 password hashing, default dev JWT secret fallback, and `/auth/register` accepting `role` directly from client input.
14. **How does SHAP explainability work here, and what is its fallback?**  
    *Answer:* `shap.Explainer` runs on Isolation Forest `decision_function` (max 50 background samples); if additivity (`1e-6`) fails, it falls back to 5-round deterministic permutation importance.
15. **Is there a frontend?**  
    *Answer:* No; `frontend/` does not exist and is deferred to Phase 11.
