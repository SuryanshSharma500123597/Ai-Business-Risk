# Development status register

*Factual status of every major part of AI Business Risk, as verified on **2026-12-02** (source reading, a
fresh test run, a live browser check and a production-readiness audit) and updated on **2026-12-03** (roadmap
gates, test results, data handling and the Gemini provider). A feature is marked complete only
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

Status on 2026-12-03. Only a stage with a recorded gate audit is marked as passed; features built ahead of their
stage do not complete it.

| Stage | Gate verdict | Qualification |
|---|---|---|
| 1 | PASS | Audited on the working files; plain-English scenarios, manual input, from-scratch install and PostgreSQL were not covered |
| 2 | PASS (technical completion) | Licensing, redistribution and publication history are unresolved and outside the gate |
| 3 to 13 | Not passed | No gate audit recorded; Stage 3 has not started |

Details are in the [progress log](PROJECT_DEVELOPMENT_PROGRESS.md). On 2026-12-03 the Stage 2, dependency, backend
and website work was committed locally and had **not been pushed**.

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
| Specialist agents | Partially implemented (commentary only) |
| Anomaly detection (Isolation Forest) | Experimental |
| HGB / XGBoost | Research only / not used |
| Production deployment, CI, monitoring | Not implemented |

## Frontend

| Item | Status | Notes |
|---|---|---|
| Login, registration, session handling (token in `sessionStorage`, sign-out on 401) | Completed and verified | Browser-checked 2026-12-02 |
| Dashboard, Companies, Company detail | Completed and verified | Companies are created as **synthetic** only; manual financial data has no form (API only) |
| Analysis workflow (start, live progress, results, cancel while pending or paused) | Completed and verified | |
| Live progress (fetch-based SSE, reconnect with `Last-Event-ID`, polling fallback) | Completed and verified | Polling fallback and refresh replay verified earlier on 2026-12-02 and by unit tests; not re-driven in the final browser pass |
| Scenario Lab, confirmation of AI scenarios, scenario history | Completed and verified | |
| Stress testing page and history | Completed and verified | |
| Explanations page | Implemented, with limitations | Layers 3 (counterfactual) and 4 (narrative) are shown as deferred |
| Trace and Audit pages | Completed and verified | |
| Responsive layout | Implemented, with limitations | Checked at 375, 768 and wide viewports in one browser; no automated or screen-reader testing |
| End-to-end and accessibility test suites | Not implemented | 94 component and unit tests only |
| Production hosting configuration (static hosting, `/api` proxy) | Not implemented | The app assumes same-origin `/api` |

## Backend and API

| Item | Status | Notes |
|---|---|---|
| 39 operations under `/api/v1` | Completed and verified | Counted from the live OpenAPI document; each is exercised by the Postman collection definition and the test suite |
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
| Specialist findings | Partially implemented | LLM commentary only; `drivers` stay empty because tools are not wired |
| Plan-driven specialist order or selection | Not implemented | The order is fixed in code |
| Mitigations and report | Implemented, with limitations | Deterministic templates with verified numbers; no LLM-written narrative |
| Pause and resume for scenario confirmation | Completed and verified | Paused runs live in process memory (single process only) |
| LLM providers | Implemented, with limitations | Gemini is the primary provider; tests use a fake provider. Gemini was tried live on 2026-12-03: scenario translation worked, but requests often failed with HTTP 503 or timed out. The other providers were not exercised live. Specialist commentary is off unless `LLM_AGENT_COMMENTARY=true` |
| Multi-worker execution | Not implemented | Would need a persistent checkpointer and a job queue |

## Tools

| Item | Status | Notes |
|---|---|---|
| Tool registry, permission matrix, executor (`backend/agents/tools/`) | Partially implemented | Implemented and unit-tested, but **not connected** to the workflow |
| Three market and operations tools from the specification | Not implemented | |

## Data and datasets

| Item | Status | Notes |
|---|---|---|
| Synthetic company generator | Completed and verified | What the website uses |
| Manual financial periods | Implemented, with limitations | API only; validated on write (2026-12-03); source and accuracy are not verified |
| External source adapters | Implemented, with limitations | Seven defects fixed on 2026-12-03 and tested offline; the application never calls them, and live ingestion is deferred |
| Dataset register and preparation | Completed, with limitations | See [DATASET_REGISTER.md](DATASET_REGISTER.md); licensing and redistribution are not cleared |

## Machine learning

| Item | Status | Notes |
|---|---|---|
| Deterministic engine as the authoritative score | Completed and verified | |
| Isolation Forest (27 features, 200 trees, fitted per run) | Experimental | Optional (`include_ml`, default off); flags a fixed share of periods by construction; did not beat a rule baseline on the synthetic fixture; an error inside this step fails the whole run |
| SHAP drivers for flagged periods | Experimental | Approximate SHAP (`shap_permutation`); the fallback reports no direction |
| HistGradientBoosting | Research only | Standalone inference code and a research model exist; never called by the app or workflow (the workflow imports only Isolation Forest functions from `ml_engine/models.py`, which also defines the HGB inference function) |
| XGBoost | Not implemented | Not a dependency; mentioned in research text only |
| HGB-Distress (V4FinBench) protocol | Experimental / research-only | Frozen; execution (PF-8) not authorised |
| Counterfactual and narrative explanation layers | Deferred | |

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
| 8 | Timeouts | Implemented, with limitations | 600 s per run (configurable) and 30 s per LLM request; per-tool and per-agent limits belong to the unconnected tools |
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
| Frontend unit and component tests | Completed and verified | 94 tests |
| Postman collection (139 requests, 344 assertions) | Partially implemented | An earlier version ran clean with Newman on 2026-12-01 against SQLite and PostgreSQL scratch servers (281 assertions, 0 failures; reports kept under `.tmp/postman_run/`). The requests added since (Stage 4A history, Stage 4C progress) were **never run**: Newman is fetched on demand by `npx`, which was not done here. Only a Node syntax check and the generator tests ran |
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

Found by the 2026-12-02 audit; none is fixed by the documentation work except where noted.

| Severity | Item |
|---|---|
| Medium | No per-user or global cap on concurrent analyses, standalone scenario translation (LLM calls outside the token budget) or stress runs |
| Medium | In-process rate limits become global behind a proxy; no shared state across processes |
| Medium | No security headers or CSP; token in `sessionStorage` (no XSS sink was found) |
| Medium | Startup recovery fails every unfinished analysis (unsafe with overlapping deployments) |
| Medium | Status endpoints parse each analysis' full stored state on every poll (performance, not measured) |
| Low | Deleting a company while one of its analyses runs leaves the background thread writing to deleted rows (its writes lose harmlessly) |
| Low | PostgreSQL pool left at defaults; `/health` returns 500 instead of 503 when the database is down |
| Medium | Live runs supply no market or macro data (the ingestion adapters are never called), so at least 8 of 40 metrics are unevaluable and the Market, Credit and Macro scores are partial while keeping weight 1/7 (checked 2026-12-03 on the canonical synthetic fixture with the same engine call the workflow makes) |
| Fixed 2026-12-03 | `pyproject.toml` did not declare `email-validator`, which the API imports through `EmailStr`. Phase 4A declared `email-validator>=2.0` in `pyproject.toml` and pinned `email-validator==2.4.0` and `dnspython==2.9.2` in `requirements-lock.txt`; the failure was reproduced in a clean virtual environment with the old lock and cleared with the new one |
| Low | The digital twin never applies two items of `simulation.md`: the base rate is always the 6% fallback (not FEDFUNDS plus 200 bp) and `FUNDING_PREMIUM` (200 bp on revolver draws) is defined but unused |
| Fixed 2026-12-02 | Recovery cancelled the run scenario in a separate transaction from failing the analysis |

## Verification evidence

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

Historical, dated progress entries are in [PROJECT_DEVELOPMENT_PROGRESS.md](PROJECT_DEVELOPMENT_PROGRESS.md).

**Phase 3 documentation checks (2026-12-03).** Executed against a disposable SQLite database and scratch ports
(never `.env` or a real database): `alembic upgrade head` (revision 0006), backend start and `GET /api/v1/health`,
Vite dev server with its `/api` proxy, `pytest --collect-only` (1588 tests), `ruff check backend scripts`, `mypy`,
`npm test` (94 passed), `npx tsc --noEmit` and `npx eslint .`. Only inspected, not executed in this pass: `npm run build`,
the full pytest run, the PostgreSQL suites, Postman and Docker.
