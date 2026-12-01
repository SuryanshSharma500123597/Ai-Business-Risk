# M8 P1 final audit: M1–M8, the eight-phase roadmap and the A–H plan

**Date:** 2026-12-01. **Scope:** the end of M8 P1 (Steps 1–9). **Baseline:** `main` at `028b38b`
(= `origin/main`) plus the Step 9 documentation changes. This audit supersedes nothing: the earlier
audits ([M1-M8_PHASE_E_AUDIT.md](M1-M8_PHASE_E_AUDIT.md),
[POST_PHASE_E_M1-M8_REASSESSMENT.md](POST_PHASE_E_M1-M8_REASSESSMENT.md)) remain the record of
their dates. The three planning structures stay separate: the **M1–M8 technical milestones**, the
**original eight-phase roadmap**, and the **A–H execution plan**. M8 P1 was the priority-1 backend
track recommended by the post-Phase E reassessment; it ran after execution phase E.

**Evidence labels used below**
- **[code]** checked by reading the source in this working tree.
- **[run]** a command run during this audit (2026-12-01).
- **[log]** a machine-local output under `.tmp/`. `.tmp/` is git-ignored, so these files are **not
  version-controlled** and exist only on the development machine; the progress document
  ([PROJECT_DEVELOPMENT_PROGRESS.md](../PROJECT_DEVELOPMENT_PROGRESS.md)) records their results.
- **[record]** taken from the progress document, not re-run.

---

## 1. Verdict

- **M8 P1 (the approved D2 scope) is complete.** Steps 1–8 are committed and pushed; Step 9 is
  this documentation pass.
- **M8 as a whole (the frozen api.md) is partially complete:** 21 of the 26 api.md operations are
  registered; SSE events, `/metrics`, standalone simulations (2 operations) and EDGAR import are
  deferred by the approved scope.
- **The project is not complete.** Of the M1–M8 milestones only M1 is complete; the frontend,
  CI, deployment and several agent capabilities remain (sections 4–6, 9).

## 2. M8 P1 steps and evidence

| Step | What | Commit | Evidence |
|---|---|---|---|
| 1 | D1 rank stability: contribution-based method, four separate measures, `REGISTRY_VERSION` 1.1.0 → 1.2.0, goldens regenerated | `029109f` | `backend/risk_engine/sensitivity.py`, `backend/tests/unit/test_sensitivity_d1.py` [code]; golden entry in [development-log.md](../development-log.md) |
| 2 | Migration 0004: `breach_policies`, `simulation_runs`, `stress_comparisons`, `scenarios.origin`, `created_at` backfills | `029109f` | `backend/database/migrations/versions/0004_stress_policies.py` [code]; PostgreSQL 16/16 `.tmp/pg_m8_0004_check.out` [log] |
| 3 | Breach-policy API (versioned, soft delete; extension to api.md) | `029109f` | `backend/app/api/breach_policies.py`, `test_api_breach_policies.py` [code] |
| 4 | Scenarios on an existing analysis; conditional confirm/cancel | `029109f` | `backend/app/services/analyses.py`, `test_api_scenarios_standalone.py` [code] |
| 5 | Stress-test API (200, synchronous: approved deviation) | `029109f` | `backend/app/api/stress_tests.py`, `test_api_stress_tests.py` [code]; PostgreSQL 9/9 `.tmp/pg_m8_s5_check.out` [log] |
| 6 | Migration 0005 (`agent_steps`, `llm_calls`, `explanations`) and per-run instrumentation; `/trace` from stored rows | `e31c3a9` | `0005_instrumentation.py`, `backend/observability/run_trace.py` [code]; PostgreSQL 10/10 and 2/2 `.tmp/pg_m8_s6_check.out`, `.tmp/pg_m8_s6_usage_check.out` [log] |
| 7 | `/explanations`: deterministic (L1) and SHAP (L2) layers; counterfactual (L3) and narrative (L4) listed `unavailable` | `9d77759` | `backend/app/services/explanations.py`, `test_api_explanations.py` [code]; PostgreSQL 8/8 `.tmp/pg_m8_s7_check.out` [log] |
| 8 | Postman collection (115 requests, 281 assertions, all 35 operations), isolated Newman runner, TEST-ONLY fake LLM | `028b38b` | `docs/postman/`, `scripts/run_postman.ps1`, `scripts/fake_llm_server.py` [code]; Newman 281/281 on SQLite and PostgreSQL `.tmp/newman_sqlite.out`, `.tmp/newman_postgres.out` [log] |
| 9 | Documentation and this final audit | not committed | this file; README and progress-document corrections |

## 3. API specification coverage [run]

Computed by `.tmp/s9_api_coverage.py` (not version-controlled): every `METHOD /path` in
[docs/01_architecture/api.md](../01_architecture/api.md), compared with the operations the app
registers in its OpenAPI schema (path parameters normalised).

| | Count |
|---|---|
| Operations in api.md | **26** |
| Registered operations | **35** |
| api.md operations implemented | **21 / 26** |
| Registered operations not in api.md (extensions) | **14** |

**Not implemented (all deferred by the approved scope):** `GET /api/v1/analyses/{id}/events` (SSE),
`GET /metrics`, `POST /api/v1/scenarios/{id}/simulate`, `GET /api/v1/simulations/{id}`,
`POST /api/v1/companies/{id}/edgar-import`.

**Extensions (14):** auth (`POST /auth/register`, `POST /auth/login`, `GET /auth/me`; api.md places
auth in Phase 12), `PUT`/`DELETE /companies/{id}`, `POST /companies/{id}/financials`,
`GET /companies/{id}/analyses`, `GET /analyses/{id}/anomalies`, `GET /analyses/{id}/report`, and the
five breach-policy operations. Each is justified in the deviation register of the progress document
("Deviations from the frozen api.md").

## 4. M1–M8 status after M8 P1

Changes are relative to the post-Phase E reassessment.

| Milestone | Status | Change in M8 P1 | Remaining |
|---|---|---|---|
| M1 Architecture and State | **COMPLETE** | none | — |
| M2 Multi-Agent Orchestration | **PARTIALLY COMPLETE** | run counters now record LLM calls, retries and tokens (Step 6) | specialist `drivers[]` are empty (no tools wired); fixed specialist order; run budgets/timeouts not enforced; no provider retry/backoff [code] |
| M3 Tools and Permissions | **PARTIALLY COMPLETE** | none | `backend/agents/tools/` is not imported by any production module [code]; the missing tools and the executor wiring remain |
| M4 Scenarios and Guardrails | **PARTIALLY COMPLETE** | scenarios on existing analyses (Step 4) | guardrail 11 (human-review triggers) and 13 (token/cost budget) not implemented [code] |
| M5 Stress, Mitigation, Reporting | **PARTIALLY COMPLETE** | stress tests persisted and served (Step 5) | mitigation and report are templates; dimension deltas deferred |
| M6 Integration and Acceptance | **PARTIALLY COMPLETE** | HTTP end-to-end tests with Postman/Newman (Step 8) | no acceptance matrix against FR1–FR14/NFR1–NFR10; no CI; no container run |
| M7 Supervised Bankruptcy Prediction | **PARTIALLY COMPLETE (integration blocked)** | none | HGB stays offline research/benchmark only (`backend/external_data/hgb_uci_pipeline.py`; no app, agent or API use) [code]; **XGBoost is not installed** [run] and was not evaluated; blocked on a labelled, application-compatible dataset |
| M8 Backend and Domain APIs | **PARTIALLY COMPLETE (M8 P1 scope complete)** | 17/26 → **21/26** api.md operations; breach policies, stress tests, explanations, instrumentation | SSE, `/metrics`, simulations, EDGAR import (section 3) |

## 5. Original eight-phase roadmap

| Phase | Status | Done | Remaining / blockers |
|---|---|---|---|
| 1 Stabilise | **COMPLETE** | baseline failures fixed; clean lint/type baseline | — |
| 2 Security and database | **COMPLETE** (deployment item unverified) | scrypt hashing; mandatory JWT secret; throttling; migrations 0001–0005 verified on PostgreSQL 18.3 | `docker compose` never run |
| 3 AI agent system | **PARTIALLY COMPLETE** | LangGraph orchestration; run instrumentation and counters | tools and wiring; verified drivers; guardrails 11 and 13; budgets |
| 4 ML integration | **PARTIALLY COMPLETE** | Isolation Forest in the graph (`include_ml`), anomalies and the SHAP explanation layer over HTTP | HGB integration and XGBoost **blocked** on a dataset decision |
| 5 FastAPI backend | **PARTIALLY COMPLETE** | analyses, results, scenarios, weights, audit, breach policies, stress tests, trace, explanations | SSE, `/metrics`, simulations, EDGAR import; bankruptcy prediction (blocked by phase 4) |
| 6 Frontend | **NOT STARTED** | — | no `frontend/` directory [run] |
| 7 Integration and testing | **PARTIALLY COMPLETE** | backend HTTP end-to-end tests (Postman/Newman, Step 8) | frontend E2E (depends on phase 6); CI |
| 8 Documentation and deployment | **PARTIALLY COMPLETE** (docs) / **NOT STARTED** (deployment) | README, progress record, Postman guide, this audit | deployment targets; multi-worker safety (see section 9) |

## 6. A–H execution plan

| Phase | Status | Evidence |
|---|---|---|
| A Stabilisation | **COMPLETE** | `83164e7` |
| B Security & database | **COMPLETE** | `83164e7` |
| C ML architecture & model selection | **COMPLETE** (analysis + safe fixes) | `83164e7` |
| D LangGraph orchestration | **COMPLETE** | `56f3788` |
| E FastAPI backend (core workflow) | **COMPLETE** | `ee613b4`; the backend completion that followed is M8 P1 (`029109f`, `e31c3a9`, `9d77759`, `028b38b`) |
| F Frontend | **NOT STARTED** | — |
| G Testing & integration | **NOT STARTED** as a phase | M8 P1 Step 8 added backend HTTP tests; frontend–backend integration needs F |
| H Documentation & deployment | **NOT STARTED** as a phase | Step 9 updated the documentation; no deployment |

## 7. Testing and validation evidence

| Check | Result | Source |
|---|---|---|
| Full pytest suite | **1286 passed**, 0 failed; coverage **91%** (10376 statements, 899 missed) | [run] `.tmp/s9_full.out` |
| `ruff check backend scripts` | **All checks passed** | [run] |
| `mypy` (project configuration, `backend/`) | **no issues in 226 source files** | [run] |
| `ruff format --check backend scripts` (ruff 0.16.8, check only) | **not clean: 69 files would be reformatted**, 168 already formatted (25 application, 29 test, 3 script files among the 69); nothing was reformatted | [run] `.tmp/s9_ruff_format.out` |
| Newman, SQLite | 133 requests, **281/281** assertions; ports checked; own processes verified; report redacted | [log] `.tmp/newman_sqlite.out` |
| Newman, PostgreSQL 18.3 | 134 requests, **281/281**; no scratch database left | [log] `.tmp/newman_postgres.out` |
| Migration tests (SQLite) | upgrade/downgrade/re-upgrade with data; model ↔ migration column agreement; FK indexes and cascades | `backend/tests/integration/test_migrations.py` [code] |
| PostgreSQL checks | Phase A–C migrations 27/27; Phase E 11/11, 12/12, 12/12; 0004 16/16; Step 5 9/9; Step 6 10/10 and 2/2; Step 7 8/8 | [log] `.tmp/pg_*_check.out` |
| CI | **none** (`.github/` absent) | [run] |

## 8. Database

- **21 tables** in the ORM metadata [run]: `agent_runs`, `agent_steps`, `aggregation_weights`,
  `analyses`, `audit_log`, `breach_policies`, `companies`, `explanations`, `financial_periods`,
  `financials`, `guardrail_events`, `llm_calls`, `macro_cache`, `market_cache`,
  `risk_assessments`, `risk_factors`, `scenarios`, `simulation_runs`, `source_fetch_log`,
  `stress_comparisons`, `users` (plus Alembic's `alembic_version`).
- **Migrations:** a linear chain `0001` → `0002` → `0003` → `0004` → `0005` [code].
- **SQLite** serves the test suite; **PostgreSQL 18.3** was verified locally on a throwaway cluster
  (`.tmp/pg_throwaway_data`, 127.0.0.1:55432, stopped after each check) [log].
- **PostgreSQL 16:** `docker-compose.yml` pins `postgres:16-alpine` and runs `alembic upgrade head`,
  but the stack has **never been booted** (Docker is not installed on the development machine)
  [run], so PostgreSQL 16 itself is **unverified**.

## 9. Deferred work, blockers and decisions

**Deferred by the approved M8 P1 scope:** SSE events, `/metrics`, standalone simulations, EDGAR
import, counterfactual (L3) and narrative (L4) explanations, stress dimension deltas.

**Known limitations**
- Single-worker, in-process execution: paused runs live in memory, and `recover_orphaned_analyses`
  would mark other workers' runs `failed` under several workers (post-Phase E reassessment).
- No frontend, no CI, no container or cloud deployment.
- `ruff format --check` drift (69 files).
- Four Newman reports from runs before redaction existed
  (`.tmp/postman_run/20261201_195058_sqlite`, `…_200236_postgres`, `…_200922_sqlite`,
  `…_201001_postgres`) still contain those runs' throwaway credentials; `.tmp/` is git-ignored, the
  JWT secrets were random per run and never saved, and the databases were scratch databases.

**Open decisions** (the "Blockers needing your decision" list in the progress document)
- unverified engine imputations and market inputs; the Concentration specification ambiguity;
- the `include_ml` default; XGBoost (recommendation: do not install);
- a labelled, application-compatible dataset for supervised prediction;
- the legacy-owner design of migration 0002;
- permission to delete `.tmp/pg_throwaway_data`;
- D3 (wiring tools into the specialists) from the post-Phase E reassessment.
