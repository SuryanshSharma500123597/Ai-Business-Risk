# Development status register

*Factual status of every major part of AI Business Risk, as verified on **2026-12-02** (source reading, a
fresh test run, a live browser check and a production-readiness audit) and updated on **2026-12-03** (roadmap
gates, test results, data handling, the Gemini provider and the Stage 3 machine-learning work). A feature is marked complete only
if it is wired into the real execution path **and** tested; the existence of a file or class is not
enough. Nothing is claimed that was not checked.*

## Contents

- [Roadmap gates](#roadmap-gates)
- [Status vocabulary](#status-vocabulary)
- [Summary](#summary)
- [Frontend](#frontend)
- [Backend and API](#backend-and-api)
- [Database](#database)
- [Agents and orchestration](#agents-and-orchestration)
- [Tools](#tools)
- [Machine learning](#machine-learning)
- [Guardrails](#guardrails)
- [Testing](#testing)
- [Security](#security)
- [Deployment and operations](#deployment-and-operations)
- [Known defects and risks](#known-defects-and-risks)
- [Verification evidence](#verification-evidence)

## Roadmap gates

Status on 2026-12-06 (stages other than 3 and 4 as on 2026-12-03). Only a stage with a recorded gate audit is marked as passed; features built ahead of their
stage do not complete it.

| Stage | Gate verdict | Qualification |
|---|---|---|
| 1 | PASS | Audited on the working files; plain-English scenarios, manual input, from-scratch install and PostgreSQL were not covered |
| 2 | PASS (technical completion) | Licensing, redistribution and publication history are unresolved and outside the gate |
| 3 | **PASS** (2026-12-06) | [Re-audited](audits/STAGE3_GATE_AUDIT.md): second SHAP check passed (54 of 54 months); the first run's FAIL stands on record. Synthetic data only; holds while Isolation Forest stays experimental and off by default; HGB is an accepted blocker; completion commit not yet made |
| 4 | **CLOSED by owner with recorded limitations** (2026-12-06) | [Audit](audits/STAGE4_GATE_AUDIT.md): registry 3.0.0, twin 1.1.0; written gate met; synthetic data only; no independent review or financial validation; completion commit not yet made |
| 5 to 13 | Not passed | No gate audit recorded |

**2026-12-06:** four experimental supervised bankruptcy models were added at the owner's instruction ([record](ml-engine/supervised-integration.md)); not validated, not part of any gate.

### Completion assessment (2026-12-03, final pass)

Not a gate audit and not independent. "Complete and verified" is used only where a gate audit passed.

| Stage | Assessment | Main reason |
|---|---|---|
| 1 Stabilisation | Complete and verified | Gate PASS; journey repeated |
| 2 Data and governance | Complete and verified (technical) | Licensing and redistribution open |
| 3 ML engine | Complete and verified (technical) | Gate PASS on 2026-12-06; synthetic evidence only; HGB blocked; not committed |
| 4 Risk engine and twin | Closed with recorded limitations | Owner closure 2026-12-06; not committed |
| 5 Scenario and stress | Partially complete | Plain-English path live-tested once, through the API only |
| 6 Agents and Gemini | Partially complete | Tool layer not connected; AI explanation not tested live |
| 7 Backend | Partially complete | Current Postman collection never run |
| 8 Frontend | Partially complete | Limited responsive and accessibility checks |
| 9 Database, security | Partially complete | PostgreSQL not migrated; no backups or headers; schema drift |
| 10 Testing and integration | Partially complete | SQLite journey passes; PostgreSQL and Postman not run |
| 11 Evaluation | Partially complete | Synthetic only; agent, latency and cost comparisons not done |
| 12 Deployment | Not complete | Nothing deployed |
| 13 Documentation and viva | Partially complete | [Report](academic/FINAL_PROJECT_REPORT.md), outline and viva notes written; slides not designed |

Details are in the [progress log](PROJECT_DEVELOPMENT_PROGRESS.md). The Stage 2, dependency, backend, website and
documentation commits are on `origin/main` (`b7872c8`). The Stage 3 commits made after it are local and have **not
been pushed**.

### Stage 3 (ML engine) progress

| Milestone | State | Kind | Commit |
|---|---|---|---|
| M1 Isolation Forest run metadata and safe failure handling | Done | Implementation | `9a177fa` |
| M2 Attribution-method labels | Done | Implementation | `b269203` |
| M3 Rolling Z-score and IQR validation | Done | Verification | `76b74fb` |
| M4 Anomaly-method evaluation on synthetic data | Done, run once | Research evaluation | `ecfe625`, `bc3e9e7`, `3b3c98b` |
| M5 HGB integration blocker | Accepted by the owner | Accepted blocker, not an integration | `89c54fb` |
| M6 XGBoost exclusion | Done | Scope decision | `d5d4294` |
| M7 step 1 Full test and quality checks | Done | Verification | none (no files changed) |
| M7 step 2 Evaluation report | Done | Documentation | `d5f1057` |
| M7 step 3 Status documents | Done | Documentation | not committed |
| M7 step 4 Company page caveat | Done | Text only | not committed |
| M7 step 5 Completion-gate audit (2026-12-03) | Done: verdict then **NOT PASSED** | Audit | not committed |
| SHAP concurrency fix (found by the audit) | Done | Implementation | not committed |
| Independent check of the SHAP values | Run once: verdict **FAIL** (50 of 50 months within limits; one series skipped) | Verification | not committed |
| Second check of the SHAP values, new data | Run once 2026-12-06: **PASS** (54 of 54 months) | Verification | not committed |
| Gate re-audit, 2026-12-06 | Done: **PASS** | Audit | not committed |
| What "validated outputs" requires | Decided by the owner: tested computation plus synthetic evaluation, while experimental and off by default | Decision | not committed |

No detection result exists on real company data, and nothing here is a production validation of an ML component.
See the [Stage 3 evaluation report](05_ml_engine/stage3-ml-evaluation-report.md).

## Status vocabulary

| Label | Meaning |
|---|---|
| **Completed and verified** | Implemented, on the execution path, tested, and checked in this verification |
| **Implemented, with limitations** | Works and is tested, but with stated constraints |
| **Partially implemented** | Some parts work; other parts are missing or not connected |
| **Experimental / research-only** | Exists for research or optional use; not a production feature |
| **Deferred** | Deliberately postponed by decision; documented |
| **Not implemented** | Does not exist (it may be described in older specifications) |

## Summary

| Area | Status |
|---|---|
| Deterministic risk engine (40 metrics, 7 dimensions, composite, sensitivity) | Completed and verified; live runs leave at least 8 metrics unevaluable (no market or macro input, see [Known defects](#known-defects-and-risks)) |
| Scenario engine (presets, bounds, text translation, confirmation) | Completed and verified |
| Stress testing (digital twin, breach policies, history) | Completed and verified |
| Progress journal, SSE, polling fallback | Completed and verified |
| Guardrails 11 and 13, numeric verification | Completed and verified |
| Web frontend (all MVP pages) | Completed and verified |
| Specialist agents | Implemented, with limitations (engine evidence; no live market or macro data) |
| Grounded AI explanation, what-if, minimum change | Implemented, with limitations (added 2026-12-03) |
| Anomaly detection (Isolation Forest) | Experimental, off by default |
| HGB / XGBoost | HGB research only, integration blocked / XGBoost excluded |
| Production deployment, CI, monitoring | Not implemented |

## Frontend

| Item | Status | Notes |
|---|---|---|
| Login, registration, session handling (token in `sessionStorage`, sign-out on 401) | Completed and verified | Browser-checked 2026-12-02 |
| Dashboard, Companies, Company detail | Completed and verified | Companies are created as synthetic or for manual data (manual added 2026-12-03) |
| Manual financial data entry screen | Implemented, with limitations | Added 2026-12-03: monthly periods, 26 figures, review before saving. Customer, supplier, exposure and debt-schedule details cannot be entered; stored periods cannot be edited or removed one by one. Tested with mocked responses and one browser pass against a temporary SQLite database; not on PostgreSQL |
| Analysis workflow (start, live progress, results, cancel while pending or paused) | Completed and verified | |
| Live progress (fetch-based SSE, reconnect with `Last-Event-ID`, polling fallback) | Completed and verified | Polling fallback and refresh replay verified earlier on 2026-12-02 and by unit tests; not re-driven in the final browser pass |
| Scenario Lab, confirmation of AI scenarios, scenario history | Completed and verified | |
| Stress testing page and history | Completed and verified | |
| Explanations page | Implemented, with limitations | AI explanation (only on a button press) and specialist findings added 2026-12-03; layers 3 and 4 of the layer list are still marked deferred |
| What-if panel (stress testing page) | Implemented, with limitations | Added 2026-12-03: comparison and minimum change, labelled hypothetical, nothing saved |
| Trace and Audit pages | Completed and verified | |
| Responsive layout | Implemented, with limitations | Checked at 375, 768 and wide viewports in one browser; no automated or screen-reader testing |
| End-to-end and accessibility test suites | Not implemented | 126 component and unit tests only |
| Production hosting configuration (static hosting, `/api` proxy) | Not implemented | The app assumes same-origin `/api` |

## Backend and API

| Item | Status | Notes |
|---|---|---|
| 44 operations under `/api/v1` | Completed and verified | Counted from the live OpenAPI document; each is exercised by the Postman collection definition and the test suite |
| Auth (scrypt, JWT 60 min), ownership on every record | Completed and verified | No server-side logout or revocation |
| Analysis lifecycle (conditional transitions, atomic terminal event) | Completed and verified | |
| Startup recovery (fail unfinished analyses, cancel their run scenarios, one transaction) | Completed and verified | Corrected 2026-12-02 so both happen atomically; regression tests added |
| Run budgets: token budget and timeout | Completed and verified | No cost ceiling by design; token usage is never estimated |
| `/metrics`, standalone simulations (`/scenarios/{id}/simulate`), EDGAR import | Deferred | Described in the original specification only |
| Cancelling a *running* (not paused) analysis | Not implemented | |
| Stress test endpoint | Implemented, with limitations | Runs synchronously and returns 200 (older text said 202) |
| Limits on concurrent analyses or LLM spend per user | Not implemented | See [Known defects and risks](#known-defects-and-risks) |

## Database

| Item | Status | Notes |
|---|---|---|
| 22 tables, Alembic revisions 0001-0006 | Completed and verified | Upgrade, downgrade and re-upgrade verified on PostgreSQL 18.3 |
| PostgreSQL | Implemented, with limitations | Verified on 18.3 only; `docker-compose.yml` pins 16 (not tested) |
| SQLite | Implemented, with limitations | Tests and light single-process use; foreign keys are not enforced, so deletes are explicit |
| Company deletion without orphans (including the progress journal) | Completed and verified | |
| Backups, retention policies | Not implemented | |

## Agents and orchestration

| Item | Status | Notes |
|---|---|---|
| LangGraph workflow (validate, supervisor, four specialists, ML, aggregator, gate, scenario segment, report, verifier, finalize) | Completed and verified | Fixed order; one bounded replan |
| Specialist findings | Implemented, with limitations | Since 2026-12-03 `drivers` are the engine's own values; weaknesses and missing data are listed; severity and data coverage come from the engine. AI commentary is optional and withheld if it states a figure that is not in the evidence. Analyses run earlier show "not recorded" |
| Grounded AI explanation | Implemented, with limitations | On request, not stored, outside the run token budget; falls back to application text. Tested with a mocked model only |
| Plan-driven specialist order or selection | Not implemented | The order is fixed in code |
| Mitigations and report | Implemented, with limitations | Deterministic templates with verified numbers; no LLM-written narrative |
| Pause and resume for scenario confirmation | Completed and verified | Paused runs live in process memory (single process only) |
| LLM providers | Implemented, with limitations | Gemini is the primary provider; tests use a fake provider. Gemini was tried live on 2026-12-03: scenario translation worked, but requests often failed with HTTP 503 or timed out. The other providers were not exercised live. Specialist commentary is off unless `LLM_AGENT_COMMENTARY=true`. Retries for transient failures and a configurable timeout were added later on 2026-12-03 and tested with mocked responses only |
| Multi-worker execution | Not implemented | Would need a persistent checkpointer and a job queue |

## Tools

| Item | Status | Notes |
|---|---|---|
| Tool registry, permission matrix, executor (`backend/agents/tools/`) | Partially implemented | Implemented and unit-tested, but **not connected** to the workflow; specialists read the risk engine's results directly. **Open Stage 6 limitation** (decided 2026-12-03): the model interface has no tool calling, only 5 of the 15 specified tools exist and the market, operational and macro agents have no existing permitted tool, so wiring it would add indirection without changing results. Guardrails 6, 9 and the tool-level part of 8 stay inactive |
| Three market and operations tools from the specification | Not implemented | |

## Data and datasets

| Item | Status | Notes |
|---|---|---|
| Synthetic company generator | Completed and verified | What the website uses |
| Manual financial periods | Implemented, with limitations | Website form and API; validated on write (2026-12-03); source and accuracy are not verified |
| External source adapters | Implemented, with limitations | Seven defects fixed on 2026-12-03 and tested offline; the application never calls them, and live ingestion is deferred |
| Dataset register and preparation | Completed, with limitations | See [DATASET_REGISTER.md](DATASET_REGISTER.md); licensing and redistribution are not cleared |

## Machine learning

| Item | Status | Notes |
|---|---|---|
| Deterministic engine as the authoritative score | Completed and verified | |
| Isolation Forest (27 features, 200 trees, fitted per run) | Experimental | Optional (`include_ml`, default off); flags a fixed share of periods by construction; records run metadata; a failure is recorded and the analysis still completes (M1). Synthetic evidence only: the rule ranked better on one earlier 24-period fixture, and Isolation Forest was better under the frozen F1 and PR-AUC criteria in M4, where the rule had higher recall |
| SHAP drivers for flagged periods | Experimental | Approximate SHAP (`shap_permutation`); the fallback reports no direction. For synthetic companies a driver can be a difference that is only rounding. Reproducible when computed concurrently since 2026-12-03. An independent check found all 50 compared months within its limits but did not pass, because one series was skipped |
| Rolling Z-score / IQR rule | Experimental / research-only | Checked against hand calculations; used for evaluation only, not shown by the application |
| HistGradientBoosting | Research only; integration blocked | Standalone inference code and a research model exist; never called by the app or workflow (the workflow imports only Isolation Forest functions from `ml_engine/models.py`, which also defines the HGB inference function). [Blocker](ml-engine/hgb-integration-blocker.md) accepted 2026-12-03 |
| XGBoost | Not implemented (excluded) | Never installed or evaluated; not a dependency. [Exclusion record](ml-engine/xgboost-exclusion.md) |
| HGB-Distress (V4FinBench) protocol | Experimental / research-only | Frozen; execution (PF-8) not authorised |
| Counterfactual and narrative explanation layers | Deferred | The two layers of the explanations endpoint only |
| What-if comparison and minimum change | Implemented, with limitations | Digital twin, 4 levers, no composite score for the simulated case, exhaustive search of a coarse grid (not an optimum) |

## Guardrails

The master specification (section 24) lists 13. Real status:

| # | Guardrail | Status | Where / note |
|---|---|---|---|
| 1 | Schema validation | Completed and verified | Pydantic on requests, state and tools; `extra="forbid"` on API bodies |
| 2 | Numerical validation | Completed and verified | Finite-value and division guards in the engine |
| 3 | Missing-data coverage gate (70%) | Completed and verified | Blocks with `DATA_COVERAGE_LOW` |
| 4 | Source validation | Partially implemented | Source and licence tags are stored, and the external-data cache reports hit, stale, miss or corrupt; analysis runs never read the cache because the app and workflow call no market or macro source (checked 2026-12-03), so staleness cannot affect a run |
| 5 | Scenario bounds | Completed and verified | Clamp within 1.25x of a bound, reject beyond |
| 6 | Agent permissions | Partially implemented | Matrix exists in the unconnected tool layer, so not enforced at run time |
| 7 | Maximum loops | Implemented, with limitations | One bounded replan (the specification said two); no tool-call loops exist |
| 8 | Timeouts | Implemented, with limitations | 600 s per run (configurable) and 30 s per LLM request attempt (`LLM_TIMEOUT_SECONDS`), with up to 2 retries of transient failures; per-tool and per-agent limits belong to the unconnected tools |
| 9 | Tool validation | Partially implemented | In the unconnected executor |
| 10 | Calculation verification | Implemented, with limitations | Numbers are verified; a mismatch sets `needs_review` (no regeneration, since the report is deterministic) |
| 11 | Human-review triggers | Implemented, with limitations | Composite above 85, three or more genuine events, coverage under 70%; "agents disagree" is not evaluable (agents give no structured direction) |
| 12 | Prompt-injection handling | Partially implemented | Fixed prompts; model output is validated and bounded; no external text is ingested |
| 13 | Budget | Implemented, with limitations | Token budget (default 200,000) and timeout; no cost ceiling by decision; providers that report no usage are not budget-limited |

## Testing

| Item | Status | Notes |
|---|---|---|
| Backend unit, integration, agent, property and golden tests | Completed and verified | See [evidence](#verification-evidence) |
| PostgreSQL integration run | Completed and verified | On a disposable PostgreSQL 18.3 cluster through a test plugin kept under `.tmp/` |
| Concurrency and race tests (SQLite file and PostgreSQL) | Completed and verified | Transition and sequence races, 200-iteration loops |
| Frontend unit and component tests | Completed and verified | 126 tests (2026-12-03) |
| Postman collection (146 requests, 361 assertions) | Partially implemented | An earlier version ran clean with Newman on 2026-12-01 against SQLite and PostgreSQL scratch servers (281 assertions, 0 failures; reports kept under `.tmp/postman_run/`). The requests added since (Stage 4A history, Stage 4C progress, Phase 2 intelligence) were **never run**: Newman is fetched on demand by `npx`, which was not done here. Only a Node syntax check and the generator tests ran |
| Load and performance tests, dependency vulnerability scans, penetration test | Not implemented | |
| Continuous integration | Not implemented | No `.github/` |

## Security

| Item | Status | Notes |
|---|---|---|
| Password hashing, JWT validation, secret handling | Completed and verified | No default secret; none committed |
| Ownership and cross-user protection | Completed and verified | Includes progress and SSE |
| Input validation, no SQL injection vector found | Completed and verified | |
| Rate limiting | Implemented, with limitations | In-process; behind a proxy that hides client addresses the per-IP limits become global |
| Security headers, CSP, HTTPS | Not implemented | Expected at a reverse proxy |
| Token revocation, refresh tokens | Not implemented | |
| Public `/docs` and `/openapi.json` | Implemented, with limitations | Exposed by default |

## Deployment and operations

| Item | Status | Notes |
|---|---|---|
| Local development (uvicorn + Vite) | Completed and verified | |
| `Dockerfile`, `docker-compose.yml` | Partially implemented | Written, **never run** (no Docker on the development machine); the image runs as root, has no `.dockerignore`, installs unpinned ranges and omits `scripts/` |
| Frontend container, reverse proxy, TLS, static hosting | Not implemented | |
| Structured logging | Partially implemented | Configured, but most modules use standard logging; run-id correlation is unused |
| Monitoring, error tracking, backups | Not implemented | |
| Multi-instance or rolling deployment | Not supported | Startup recovery fails *all* unfinished analyses |

## Known defects and risks

Found by the 2026-12-02 audit unless a row links a later record; none is fixed by the documentation work except where noted.

| Severity | Item |
|---|---|
| Medium | No per-user or global cap on concurrent analyses, standalone scenario translation or AI explanations (LLM calls outside the token budget), stress runs or minimum-change searches |
| Low | Analyses stored before registry 2.0.0 keep scores built on one period's flow; they are not recalculated and keep their warning. Fixed for new runs on 2026-12-06 ([period basis](01_architecture/risk-engine.md); [diagnostic study](research/period-length-impact-study.md)) |
| Medium | Indicators without enough history are left out of the dimension mean, so a company with missing data can score lower than with full data. Shown as limited data; the scoring method is unchanged |
| Medium | An incomplete composite can be lower than the complete one; it is shown with a possible range and not ranked. Manual entry has no FX, commodity, supplier or customer fields, so manually entered companies are always incomplete ([audit](audits/STAGE4_GATE_AUDIT.md)) |
| Low | At phone width the "Limited data" note pushes scores off the dashboard table (M4). Deferred: the website is not meant for phones |
| Low | `alembic check` reports one difference: `guardrail_events.detail` is nullable in the migrations but NOT NULL in the models. Not changed; fixing it needs a new migration (found 2026-12-03) |
| Low | A score that falls exactly on a rounding tie can show differently in two places (31.3 in the table, 31.2 in the explanation facts). Display only |
| Low | The risk engine's DSCR (twelve months of EBITDA against interest plus all short-term debt) and the twin's DSCR (monthly debt service at a 6% base rate) measure different things and can disagree |
| Medium | In-process rate limits become global behind a proxy; no shared state across processes |
| Medium | No security headers or CSP; token in `sessionStorage` (no XSS sink was found) |
| Medium | Startup recovery fails every unfinished analysis (unsafe with overlapping deployments) |
| Medium | Status endpoints parse each analysis' full stored state on every poll (performance, not measured) |
| Low | Deleting a company while one of its analyses runs leaves the background thread writing to deleted rows (its writes lose harmlessly) |
| Low | PostgreSQL pool left at defaults; `/health` returns 500 instead of 503 when the database is down |
| Medium | Live runs supply no market or macro data (the ingestion adapters are never called), so at least 8 of 40 metrics are unevaluable and the Market, Credit and Macro scores are partial while keeping weight 1/7 (checked 2026-12-03 on the canonical synthetic fixture with the same engine call the workflow makes) |
| Fixed 2026-12-03 | SHAP attributions were not reproducible when computed concurrently: the explainer seeded NumPy's global random generator without a lock. A lock now covers it, with a regression test ([audit §2](audits/STAGE3_GATE_AUDIT.md#2-the-concurrency-finding)). Analyses stored earlier were not re-examined |
| Not rated | Synthetic companies hold several ratios constant apart from floating-point rounding, so an anomaly explanation can name differences that are only rounding ([M4 post-hoc notes](05_ml_engine/m4-post-hoc-notes.md)) |
| Fixed 2026-12-03 | `pyproject.toml` did not declare `email-validator`, which the API imports through `EmailStr`. Phase 4A declared `email-validator>=2.0` in `pyproject.toml` and pinned `email-validator==2.4.0` and `dnspython==2.9.2` in `requirements-lock.txt`; the failure was reproduced in a clean virtual environment with the old lock and cleared with the new one |
| Low | The digital twin never applies two items of `simulation.md`: the base rate is always the 6% fallback (not FEDFUNDS plus 200 bp) and `FUNDING_PREMIUM` (200 bp on revolver draws) is defined but unused |
| Fixed 2026-12-02 | Recovery cancelled the run scenario in a separate transaction from failing the analysis |
| Fixed 2026-12-03 | A manual company with an unsupported sector or currency was created, and adding financial data to it then returned 500. It is now rejected with 422 |
| Fixed 2026-12-03 | A scenario on data the digital twin cannot use (under 12 periods, or no operating expenses or total debt) failed the whole analysis, and the stress endpoint returned 500. The analysis now keeps its risk profile with stress skipped, and the endpoint returns 422 with the reason |
| Low | The digital twin treats every stored period as a month. A company given 12 or more quarterly or annual periods through the API would be stress-tested as monthly (the website enters monthly periods only) |

## Verification evidence

**2026-12-03, final pass (Prompt 3), uncommitted working tree on `d5f1057`.** Backend on SQLite: 1943 passed, 2
skipped (V4FinBench), 2 deselected (UCI tests that rewrite a tracked file). Frontend: 126 passed; TypeScript,
ESLint and production build clean. Ruff, mypy (264 source files) and `pip check` clean. SQLite migrations upgrade,
downgrade and re-upgrade succeeded; `alembic check` **failed** (see known defects). PostgreSQL SQL for the upgrade
was generated offline only. Browser journey with the production build on an empty temporary SQLite database, no
LLM: all steps worked after two display fixes (re-scaled dimension weights are explained; 999 runway months shows
as "No cash burn"). Not run: PostgreSQL, Newman (not installed), live Gemini, Docker.

**2026-12-03, Phase 2 (specialists, AI explanation, what-if).** Targeted backend run (agent and integration suites
plus the affected unit files) 1127 passed; frontend 122 passed; TypeScript, ESLint, Ruff and mypy (264 source
files) clean. The full backend suite, PostgreSQL, Newman and a live LLM call were not run.

| Check (2026-12-02) | Result |
|---|---|
| Backend tests, SQLite | 1588 passed (1741 passed, 2 skipped on 2026-12-03) |
| Backend integration tests, PostgreSQL 18.3 | 433 passed (integration suite) |
| Frontend tests, TypeScript, ESLint, production build | 94 passed; clean; clean; builds |
| Ruff, mypy | clean, 241 source files (clean, 247 files on 2026-12-03) |
| Backend line coverage (app, agents, observability, database, core) | 96%, measured before the final recovery fix |
| Browser | All pages exercised on a disposable database; progress streaming verified |

**2026-12-03.** Full backend suite on SQLite 1741 passed, 2 skipped; frontend 94 passed; Ruff, mypy, `pip check`,
TypeScript and ESLint clean; a real-browser walk-through on a SQLite database. PostgreSQL, coverage, the production
build check, Postman and Docker were not re-run.

**2026-12-03, Stage 3 M7 step 1, at commit `d5d4294`.** Backend: 1833 passed, 0 failed, 2 skipped (V4FinBench), 2
deselected (UCI benchmark tests that rewrite a tracked results file). Frontend: 97 passed. TypeScript, ESLint, Ruff
and mypy (253 source files) clean. PostgreSQL was **not** verified: the concurrency tests ran against SQLite files.
The production build, Postman and Docker were not run.

Historical, dated progress entries are in [PROJECT_DEVELOPMENT_PROGRESS.md](PROJECT_DEVELOPMENT_PROGRESS.md).

**Phase 3 documentation checks (2026-12-03).** Executed against a disposable SQLite database and scratch ports
(never `.env` or a real database): `alembic upgrade head` (revision 0006), backend start and `GET /api/v1/health`,
Vite dev server with its `/api` proxy, `pytest --collect-only` (1588 tests), `ruff check backend scripts`, `mypy`,
`npm test` (94 passed), `npx tsc --noEmit` and `npx eslint .`. Only inspected, not executed in this pass: `npm run build`,
the full pytest run, the PostgreSQL suites, Postman and Docker.
