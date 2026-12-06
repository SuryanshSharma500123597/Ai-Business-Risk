# AI Business Risk: final project report

**Autonomous multi-agent business risk intelligence and stress testing platform**
B.Tech (Computer Science and Engineering) major project

| | |
|---|---|
| Student(s) | *[fill in]* |
| Roll number(s) | *[fill in]* |
| Guide | *[fill in]* |
| Institution and session | *[fill in]* |

*Written 2026-12-03 from the code and the records in this repository. Every result below is either a test run,
a recorded experiment or a browser walk-through on the date given. The application is **not deployed** and is
**not production ready**. It is a decision-support tool, not investment or financial advice.*

## Contents

1. [Abstract](#1-abstract)
2. [Problem statement](#2-problem-statement)
3. [Objectives](#3-objectives)
4. [Scope and limitations](#4-scope-and-limitations)
5. [System architecture](#5-system-architecture)
6. [Technology stack](#6-technology-stack)
7. [Data and preparation](#7-data-and-preparation)
8. [Financial risk methodology](#8-financial-risk-methodology)
9. [Machine learning and anomaly detection](#9-machine-learning-and-anomaly-detection)
10. [Multi-agent architecture](#10-multi-agent-architecture)
11. [Language model integration and fallback](#11-language-model-integration-and-fallback)
12. [Digital twin and stress testing](#12-digital-twin-and-stress-testing)
13. [What-if analysis and minimum intervention](#13-what-if-analysis-and-minimum-intervention)
14. [API and web application](#14-api-and-web-application)
15. [Testing and evaluation](#15-testing-and-evaluation)
16. [Period-length study](#16-period-length-study)
17. [Security and database](#17-security-and-database)
18. [Deployment status](#18-deployment-status)
19. [Completion status](#19-completion-status)
20. [Future scope](#20-future-scope)
21. [Sources](#21-sources)

## 1. Abstract

The project takes a company's financial statements and produces a 0 to 100 risk score built from 40 metrics in
7 dimensions, explains which metrics caused it, and simulates what happens to cash and earnings under a shock.
All scores and simulations come from deterministic Python code. A workflow of agents (built with LangGraph)
organises the analysis, an optional Isolation Forest flags unusual months, and an optional language model
translates plain-English scenarios and explains computed results. The language model never calculates a score.

## 2. Problem statement

Small and mid-sized businesses, and students of finance, rarely get a transparent answer to three questions:
how risky is this company, why, and what happens if conditions worsen. Black-box scores are hard to trust,
spreadsheets are slow and error-prone, and a language model on its own can state numbers that are not true.

## 3. Objectives

1. Score business risk reproducibly: the same input always gives the same result.
2. Show the contribution of every metric and dimension to the score.
3. Stress-test a company with a month-by-month model.
4. Use AI only where its output can be checked or confirmed by a person.
5. Keep an audit trail of what the user and the system did.
6. Offer all of this through a web application.

## 4. Scope and limitations

**In scope:** monthly financial data typed in by hand or generated synthetically; the risk profile; optional
anomaly detection; preset, custom and plain-English scenarios; stress tests; what-if comparisons; history,
trace and audit; local demonstration on SQLite.

**Out of scope or not done:** public deployment; live market or macroeconomic data; real-company validation;
supervised bankruptcy prediction inside the application; XGBoost; lending or investment decisions.

The limitations that matter most when reading any result:

| # | Limitation |
|---|---|
| 1 | Eleven indicators use one period's flow without annualising it, so monthly and quarterly results are distorted ([section 16](#16-period-length-study)) |
| 2 | No market or macro series are connected, so at least 8 of 40 metrics cannot be evaluated |
| 3 | A dimension with no data (for example Concentration for hand-entered data) is left out and the other weights are re-scaled |
| 4 | Severity bands are engineering thresholds, not calibrated probabilities of failure |
| 5 | Anomaly detection is experimental and was tested on synthetic data only |
| 6 | The Stage 3 (machine learning) gate passed on synthetic evidence only |
| 7 | No deployment, continuous integration, backups, HTTPS configuration or token revocation |

## 5. System architecture

```mermaid
flowchart LR
    U[User] --> FE[React + Vite]
    FE -- REST + JWT --> API[FastAPI]
    FE -. SSE or polling .-> API
    API --> SVC[Services]
    SVC --> RUN[Background analysis runner]
    RUN --> GRAPH[LangGraph workflow]
    GRAPH --> ENG[Risk engine and digital twin]
    GRAPH --> ML[Isolation Forest, optional]
    GRAPH --> LLM[(Language model, optional)]
    SVC --> DB[(SQLite or PostgreSQL)]
```

**Design principle: code decides, language models explain.**

**Analysis flow.** The browser asks for an analysis. The server stores it as `pending` and replies at once
(HTTP 202). A background thread runs the workflow and writes numbered progress events, which the page streams.
Results, status and the final event are committed in one transaction.

## 6. Technology stack

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript, Vite, React Router, TanStack Query, ECharts |
| Backend | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic |
| Workflow | LangGraph |
| Machine learning | scikit-learn, SHAP, pandas, NumPy |
| Language model | Gemini as primary provider (OpenAI-compatible endpoint); deterministic fallback |
| Database | SQLite for the demonstration; PostgreSQL as the intended deployment database |
| Quality | pytest, Vitest, Testing Library, Ruff, mypy, ESLint |

## 7. Data and preparation

| Dataset | Kind | Labels | Used by the application |
|---|---|---|---|
| Synthetic companies | Generated from a seed | Injected anomalies on request | **Yes** |
| Manually entered data | Typed by the user | None | **Yes** |
| Kaggle bankruptcy ratios | Anonymised | None | No (research) |
| Kaggle financial statements | Listed companies, compiled by a third party | None | No (research) |
| UCI Taiwanese bankruptcy (6,819 rows, 96 columns, 220 positive) | Anonymised | Bankrupt flag | No (HGB research) |
| V4FinBench | Company records | Rule-defined distress | No (research only) |

Licensing and redistribution are **not cleared** for the external datasets; the details are in the
[dataset register](../DATASET_REGISTER.md). Raw data is not stored in Git.

**Preparation inside the application.**

1. Data is mapped to one canonical monthly schema.
2. Validation checks types, ranges and accounting consistency (for hand entry: assets = liabilities + equity).
3. A coverage gate blocks an analysis with less than 70% of the required figures.
4. Missing values stay missing. They are never filled with zero.
5. For anomaly detection, 27 ratios and rolling features are derived per month.

## 8. Financial risk methodology

### 8.1 Metrics

| Dimension | Metrics | Examples |
|---|---|---|
| Financial strength | 9 | margins, ROA, ROE, debt/equity, debt/EBITDA, interest coverage, DSCR |
| Liquidity | 5 | current, quick and cash ratios, cash runway |
| Market | 8 | rate, FX and commodity exposure, volatility measures |
| Credit | 5 | days sales outstanding (DSO), Altman Z |
| Operational | 6 | DIO, DPO, cash conversion cycle, cost rigidity |
| Concentration | 3 | Herfindahl-Hirschman index, top-1 and top-3 shares |
| Macro | 4 | GDP sensitivity, inflation pass-through |

### 8.2 From value to score

1. **Metric score.** Each metric has anchor points (value to score). The engine interpolates linearly between
   them and clamps at the ends. Higher score means higher risk.
2. **Dimension score** `S_d` = mean of the scores of the metrics that could be computed.
3. **Composite** = Σ w_d · S_d, with w_d = 1/7 by default, re-scaled over the dimensions that have data.
4. **Severity:** 0-25 Low, 25-50 Moderate, 50-75 High, 75-100 Critical.
5. **Sensitivity:** each weight is moved by ±20% and the change in composite and ranking is reported.

### 8.3 Key formulas

| Metric | Formula |
|---|---|
| Current ratio | current assets / current liabilities |
| Quick ratio | (current assets − inventory) / current liabilities |
| Debt/EBITDA | total debt / EBITDA |
| Interest coverage | EBIT / interest expense |
| DSCR | EBITDA / (interest expense + short-term debt) |
| DSO | receivables / revenue × 365 |
| DIO / DPO | inventory / COGS × 365, and payables / COGS × 365 |
| Cash conversion cycle | DSO + DIO − DPO |
| HHI | Σ (share)² |
| Altman Z (listed manufacturer) | 1.2 X1 + 1.4 X2 + 3.3 X3 + 0.6 X4 + 1.0 X5 |
| Altman Z′ (private manufacturer) | 0.717 X1 + 0.847 X2 + 3.107 X3 + 0.420 X4 + 0.998 X5 |
| Altman Z″ (non-manufacturer) | 6.56 X1 + 3.26 X2 + 6.72 X3 + 1.05 X4 |

The full registry with anchors is in [risk-engine.md](../01_architecture/risk-engine.md). These formulas are
**frozen**; the period they are applied to is discussed in section 16.

### 8.4 Worked example (from the browser walk-through of 2026-12-03)

A hand-entered retail company with 12 identical months scored: Financial strength 56.9, Operational 53.0,
Liquidity 48.4, Credit 48.3, Macro 45.0, Market 31.3. Concentration had no data. The composite is the mean of
the six scored dimensions: **47.1 (Moderate)**. The listed weight of each is 1/7, but after re-scaling each one
counts as 1/6.

## 9. Machine learning and anomaly detection

| Component | Role |
|---|---|
| Deterministic engine | Authoritative; computes every score |
| Isolation Forest | The application's only anomaly detector. Optional, off by default, experimental |
| SHAP | Approximate attribution of each flagged month |
| Rolling Z-score and IQR rule | Comparator in evaluation only |
| HistGradientBoosting (HGB) | Research only; integration blocked |
| XGBoost | Excluded; never installed or evaluated |

### 9.1 Isolation Forest

It isolates points with random splits; points that need fewer splits are more unusual. The score is
`s = 2^(−E[h(x)] / c(n))`, where `h(x)` is the path length and `c(n)` normalises for sample size. Settings:
200 trees, 27 features, seed 42, fitted on the company's own months for each run (no saved model), median and
IQR scaling, at least 10 complete months. It flags about one month in six **by design**, so a flag is not proof
of a problem. It never changes the composite score.

### 9.2 SHAP

`shap` resolves to its `PermutationExplainer`, a seeded sampling estimate of Shapley values, so the values are
**approximate**. Each row is checked for additivity (base value + attributions = model output, within 1e-6). If
SHAP fails, a permutation-importance fallback is used, which gives size of effect only, with no direction.
Attributions explain the model, not the business cause.

### 9.3 Evaluation on synthetic data (frozen protocol M4, run once)

90 synthetic companies, injected 3-month anomalies, 36-month series (primary):

| Measure (injected series) | Isolation Forest | Rule |
|---|---|---|
| Precision | 0.604 | 0.165 |
| Recall | 0.972 | 0.999 |
| F1 | 0.743 | 0.282 |
| False-positive rate | 0.078 | 0.629 |
| PR-AUC | 0.956 | 0.642 |

Verdict under the pre-fixed criteria: **Isolation Forest better**. How to read it: the rule had higher recall at
both series lengths; both methods flagged something in every clean series; Isolation Forest saw later months and
the rule did not; an earlier one-company test favoured the rule on PR-AUC. **This is not evidence about real
companies.** Full record: [Stage 3 evaluation report](../05_ml_engine/stage3-ml-evaluation-report.md).

### 9.4 The check that failed first

A first independent check of the SHAP values (2026-12-03) found all 50 compared months within its limits,
but one series was skipped, so its **verdict was FAIL**. A second check on new synthetic companies, with
rules written first and the first result already known, passed on 2026-12-06 (54 of 54 months). The
Stage 3 gate passed on re-audit ([audit](../audits/STAGE3_GATE_AUDIT.md)). Neither check says anything
about real companies.

### 9.5 HGB and XGBoost

HGB was studied on the UCI Taiwanese benchmark ([model comparison](../ml-engine/model-comparison.md)). It
needs 94 features whose mapping from the application's 27 is not established, so it is
[not integrated](../ml-engine/hgb-integration-blocker.md). The separate V4FinBench protocol is frozen and its
execution step is not authorised. XGBoost is [excluded](../ml-engine/xgboost-exclusion.md).

## 10. Multi-agent architecture

```mermaid
flowchart TD
    A[validate_data] --> B[supervisor]
    B --> C[financial, market, operational, macro]
    C --> D[ml_anomaly, optional]
    D --> E[aggregator]
    E --> F{supervisor gate}
    F -- no scenario --> Z[finalize]
    F -- scenario --> G[scenario translator]
    G --> H[bounds guardrail, stress engine, mitigation, report]
    H --> I[numeric verifier]
    I --> Z
```

- The graph holds a shared typed state; each node writes its own part.
- Each specialist reads the risk engine's results for its dimensions and records evidence, weaknesses, missing
  data, a severity and a data-coverage share. Missing data is reported as unavailable, not as low risk. The
  macro specialist has no data source and says so.
- The supervisor's order is fixed; the gate allows one re-plan.
- A failure inside a specialist is recorded and the run continues.
- A text scenario pauses the run until the user confirms or cancels.

**Open limitation (Stage 6): the tool layer is not connected.** A tool registry, permission matrix and executor
exist and are unit-tested, but the workflow does not call them. The model interface used here has no
tool-calling support, only 5 of the 15 specified tools exist, and the market, operational and macro agents have
no existing permitted tool. Connecting it would add indirection without changing any result, so it was left
open. As a result the tool-level permission, timeout and validation guardrails are not active at run time.

## 11. Language model integration and fallback

| Use | When | Safety |
|---|---|---|
| Scenario translation | User types a scenario in words | Bounds check, then the user must confirm |
| Plain-language explanation | User presses a button | Only computed facts are sent; a reply with any figure not in the facts is rejected |
| Agent commentary | Only if `LLM_AGENT_COMMENTARY=true` | Withheld if it states an unsupported figure |

- **Fallback.** With no key, or on failure, scores and stress tests are unaffected; translation reports that it
  is unavailable and the explanation is written by the application, labelled "not AI".
- **Retries.** Timeouts and HTTP 408, 429, 500, 502, 503 and 504 are retried twice (after 2 s and 8 s).
- **Records.** Provider, model, purpose, tokens when reported and latency are stored; prompts and replies only
  as hashes. A token budget and a run timeout apply to analysis runs.
- **Limits of the check.** It proves a figure exists in the facts, not that the sentence attaches it to the
  right indicator; numbers written as words are not checked.
- **Evidence.** One live test of scenario translation on 2026-12-03 succeeded through the API, with frequent
  HTTP 503 responses and timeouts. The explanation feature and the retries were tested with mocks only.

## 12. Digital twin and stress testing

The twin is a deterministic month-by-month model
([equations](../01_architecture/simulation.md)). In outline, for each month:

```text
revenue      = previous revenue x (1 + growth) x (1 + shock), capped by supply
gross profit = revenue - cost of goods sold
EBITDA       = gross profit - operating expenses
net income   = EBITDA - depreciation - interest - tax
cash         = previous cash + operating cash flow - capex - repayments + borrowing - one-off costs
```

A stress test runs the twin twice, unchanged and shocked, and reports trajectories, KPI differences, an EBITDA
bridge, and threshold breaches (cash runway, DSCR, interest coverage, cash buffer, funding gap). There are 8
presets and custom parameters with fixed bounds. The result carries a hash of its inputs.

Points to know:

- A revenue shock **compounds monthly**: −15% per month is about −86% after 12 months.
- The base interest rate is always the 6% fallback, not the interest expense entered.
- 999 months of runway is the engine's marker for "no cash burn".
- The twin needs at least 12 months and treats every period as a month.
- The twin's DSCR is monthly earnings over monthly debt service, while the risk engine's DSCR formula includes
  all short-term debt against one period's earnings. The two can disagree sharply on monthly data (0.19 in the
  risk profile and no baseline breach in the simulation, in the walk-through example).

## 13. What-if analysis and minimum intervention

Four changes are permitted, only in the helpful direction: monthly revenue growth (0 to 2%), cost of goods
sold (0 to −10%), operating expenses (0 to −15%) and collection days (0 to −15). The twin is run unchanged and
changed, and the two are compared. Nothing is saved and no composite score is produced for the hypothetical
case, because the twin does not rebuild a balance sheet.

**Minimum change:** for a chosen goal, a fixed grid of combinations (1,079 when all four are allowed) is
searched, fewest changes first, then the smallest share of the permitted ranges. The first combination that
meets the goal is returned, or the search says that none does. It is the smallest **on that grid**, not a proven
optimum, and says nothing about cost or feasibility in practice.

Example from the walk-through: for "EBITDA in the last month at least 115,000", the result was operating
expenses −6%.

## 14. API and web application

- 44 operations under `/api/v1`: authentication, companies and financial periods, analyses (results, findings,
  explanations, trace), progress and server-sent events, scenarios, stress tests, what-if, weights, audit and
  health ([API contract](../01_architecture/api.md)).
- One error format with stable codes. Every record is private to its owner.
- Pages: sign in, dashboard, companies, manual data entry, analysis results, explanations, scenario lab, stress
  testing with what-if, trace, audit.

## 15. Testing and evaluation

### 15.1 Automated checks, 2026-12-03

| Check | Result |
|---|---|
| Backend tests on SQLite | 1,943 passed, 0 failed, 2 skipped, 2 deselected |
| Frontend tests | 126 passed in 9 files |
| TypeScript, ESLint, production build | clean, clean, builds |
| Ruff, mypy (264 source files), `pip check` | clean |
| Migrations on SQLite (upgrade, downgrade, upgrade) | succeeded, 22 tables |

Skipped: two V4FinBench tests (one needs a special interpreter flag, one a package that is not installed).
Deselected: two UCI benchmark tests that rewrite a tracked results file. Tests use a fake language model.

**One check fails.** `alembic check` reports that `guardrail_events.detail` is nullable in the migrations but
required in the models. It predates this phase and was not changed, because it needs a new migration.

### 15.2 End-to-end walk-through, 2026-12-03

Real browser, production build, empty temporary SQLite database, no language model:

| Step | Result |
|---|---|
| Register and sign in | Done |
| Create a company and enter 12 months by hand | An unbalanced balance sheet was rejected; saved after correction |
| Analysis with the Combined Stress preset | Completed; composite 47.1 Moderate |
| Dimensions, indicators, specialist findings | Shown, with missing data listed |
| Plain-language explanation | Application fallback, labelled "not AI" |
| What-if and minimum change | Worked, labelled hypothetical |
| Stress test | 2 breaches (DSCR, interest coverage) |
| History, trace, audit, dashboard | Present; 16 workflow steps, 0 model calls; no console errors |

Two display problems found in the walk-through were fixed: dimension weights now say when a dimension had no
data, and the stress table shows "No cash burn" instead of 999 months. Anomaly detection was not exercised in
this walk-through.

### 15.3 Not verified

PostgreSQL in this phase (an earlier run of 433 integration tests on PostgreSQL 18.3 on 2026-12-02 predates
later changes); the current Postman collection (146 requests, 361 assertions; Newman is not installed; all 44
operations appear in it); live Gemini in the later phases; load and performance; dependency vulnerability
scans; accessibility testing; Docker.

### 15.4 Evaluation coverage

Done: anomaly detector against a rule baseline on synthetic data; SHAP check; period-length study; digital-twin
validation ([report](../external-evaluation/digital-twin-stress-validation-report.md)). Not done: agent versus
non-agent comparison, latency study, token and cost measurement, any real-company validation.

## 16. Period-length study

Several formulas divide a balance, or an annual quantity, by **one period's** flow. That is right for annual
data and wrong for monthly data. Eleven indicators are affected: **DSO, DIO, DPO, cash conversion cycle,
debt/EBITDA, ROA, ROE, rate sensitivity, DSCR, Altman Z-score and receivable trend.**

Example: receivables 1,200,000 and monthly revenue 1,000,000 give DSO = 438 days as the application computes
it. On an annual revenue of 12,000,000 it would be about 36.5 days.

A diagnostic study ([report](../research/period-length-impact-study.md),
[script](../research/period_length_study.py)) on 810 synthetic monthly companies compared the application's
values with a period-scaled calculation:

| Composite | Application (current) | Period-scaled (diagnostic) |
|---|---|---|
| Mean score | 43.2 | 34.8 |
| Low / Moderate / High / Critical | 0 / 708 / 102 / 0 | 57 / 744 / 9 / 0 |

150 companies (18.5%) changed category; the rank correlation was 0.98; 8,100 values matched an annual-statement
cross-check.

**What this does and does not mean.** The application's formulas are **unchanged**; the period-scaled values
are research calculations that the application does not produce. The 18.5% applies only to that synthetic
population. The alternative has not been validated and the study does not show it is universally correct. The
application shows a warning on monthly and quarterly analyses. Stress tests use the twin's own monthly
calculations.

## 17. Security and database

**Implemented:** salted scrypt password hashing; HS256 tokens valid for 60 minutes with no default secret;
ownership checks on every record (another user's id returns 404); login and registration throttling; input
validation; audit log; analyst and admin roles.

**Not implemented:** token revocation and refresh; security headers, CSP and HTTPS (expected at a reverse
proxy); shared rate limits across processes; backups and retention; limits on concurrent analyses per user.

**Database:** 22 tables, Alembic revisions 0001 to 0006. The demonstration uses a disposable SQLite file. The
local PostgreSQL database has **not** been migrated to the current revision. Details:
[security and database notes](../SECURITY_AND_DATABASE_NOTES.md).

## 18. Deployment status

**Not deployed.** The application runs locally. A `Dockerfile` and `docker-compose.yml` exist and have never
been run. There is no continuous integration, monitoring or backup procedure. The server must run as a single
process, because paused analyses live in memory.

## 19. Completion status

Against the 13-stage completion roadmap, on 2026-12-03. A stage is not counted as passed because code exists.
Only Stages 1 and 2 have a passing gate audit; the others were assessed for this report by the same assistant
that did the work, so the assessment is not independent.

| Stage | Subject | Status | Main reason |
|---|---|---|---|
| 1 | Application stabilisation | Complete and verified | Gate PASS; the journey was repeated on 2026-12-03 |
| 2 | Data engineering and dataset governance | Complete and verified (technical) | Gate PASS; licensing and redistribution remain open |
| 3 | Machine-learning engine | Complete and verified (technical) | Gate PASS on 2026-12-06; synthetic evidence only; HGB blocked |
| 4 | Risk engine and digital twin | Partially complete | Reproducible and tested; period-length defect open |
| 5 | Scenario and stress testing | Partially complete | Plain-English path live-tested once, through the API only |
| 6 | Multi-agent and Gemini | Partially complete | Tool layer not connected; AI explanation not tested live |
| 7 | FastAPI backend | Partially complete | Tested; current Postman collection never run |
| 8 | React frontend | Partially complete | Pages walked through; limited responsive and accessibility checks |
| 9 | Database, security, reliability | Partially complete | PostgreSQL not migrated; no backups or security headers; schema drift |
| 10 | Testing and integration | Partially complete | SQLite journey passes; PostgreSQL and Postman not run |
| 11 | Evaluation and benchmarking | Partially complete | Synthetic evaluation only; several comparisons not done |
| 12 | Deployment | Not complete | Nothing deployed |
| 13 | Documentation, presentation, viva | Partially complete | Report, outline and viva notes written; slides not designed |

## 20. Future scope

1. Decide how to treat period length, then version the formulas and re-baseline the tests.
2. Connect market and macroeconomic data sources.
3. Validate on real, properly licensed company data.
4. Close the SHAP verification and the Stage 3 gate.
5. Connect the tool layer with a model interface that supports tool calling.
6. Establish a legitimate feature mapping, or an approved retraining plan, for HGB.
7. Migrate and verify PostgreSQL; add backups, CI, HTTPS and deployment.

## 21. Sources

Project records: [master specification](../master-project-specification.md),
[architecture documents](../01_architecture/architecture.md), [development status](../DEVELOPMENT_STATUS.md),
[dataset register](../DATASET_REGISTER.md), [progress log](../PROJECT_DEVELOPMENT_PROGRESS.md), and the reports
linked above. Background reading recorded at the start of the project is in
[phase-0-research.md](../00_research/phase-0-research.md). **Check each external reference at its source before
citing it in a submitted report.**
