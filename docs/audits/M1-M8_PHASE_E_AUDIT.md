# Audit: M1–M8 milestones, A–H execution plan, eight-phase roadmap, and Phase E

**Date:** 2026-12-01 · **Type:** read-only audit (this report is the only file created; nothing else was edited, staged, committed or pushed).
**Baseline:** `main` at `56f3788` (= `origin/main`) plus the uncommitted Phase E work.
**Evidence (raw outputs, inside the project):** `.tmp/audit_pytest.txt`, `.tmp/audit_ruff.txt`, `.tmp/audit_mypy.txt` (re-run for this audit), `.tmp/pg_phaseE_check.out` (PostgreSQL run during Phase E), `.tmp/pg_offline_0003.sql`.

Status vocabulary: **COMPLETE**, **PARTIALLY COMPLETE**, **NOT STARTED**, **DEFERRED**, **NEEDS VERIFICATION**.

The three plans are kept separate:
- **M1–M8:** the original technical milestones. M1–M5 match the git history's "Phase 9 M1a/M1b/M1c" agent-system commits.
- **A–H:** the current execution plan.
- **Phases 1–8:** the authoritative overall roadmap.

The older `docs/AI_BUSINESS_RISK_FULL_PROJECT_REPORT.md` (untracked, held back) uses a *different* M1–M8 mapping (M1 = foundation, M2 = database, ...) and predates Phases A–E. It is not used as a source of status here.

---

## 1. M1–M8 milestone completion

| Milestone | Status | Evidence (verified in code/tests) | What is missing |
|---|---|---|---|
| **M1 Architecture & State** | **COMPLETE** | The frozen 24-field `RiskState` (`backend/agents/state.py`), the `GraphState` channels with pure audit reducers (`graph_state.py`), the `FIELD_OWNERS` ownership wrapper (`nodes/_wrapper.py`), and the proof/deterministic graphs. Tests: `test_state_contract.py`, `test_m1a_proof_graph.py`, `test_m1b_deterministic_path.py`. | None. |
| **M2 Multi-Agent Orchestration** | **PARTIALLY COMPLETE** | Full LangGraph topology: supervisor, 4 specialists, `ml_anomaly`, aggregator, `supervisor_gate` with a bounded replan, the scenario segment and the M5 chain. The whole topology is drawn and asserted (Phase D). `test_m2_orchestration.py`. | Specialists are **LLM-only with no tools**: every finding has `drivers=[]` (`orchestration.py:180`, "M2: no tools to supply verified driver values"). Specialist narratives are not numerically verified. Specialists run in a fixed order, not "the plan's order" (agents.md §2). With no LLM configured, all 4 findings are `degraded` (checked at runtime). |
| **M3 Tools & Permissions** | **PARTIALLY COMPLETE** | Registry, the frozen 15-tool permission matrix, strict I/O validation, and a bounded executor (30 s tool / 120 s agent / 600 s run timeouts, ≤2 retries). Tests: `test_m3_tools.py`, `test_m3_executor.py`. | **5 of the 15** frozen tools are implemented (`get_run_status`, `list_presets`, `get_financials`, `compute_ratios`, `compute_altman_z`). Missing: `get_market_series`, `compute_market_risk`, `get_fx_commodity_exposure`, `compute_efficiency_metrics`, `get_operations_profile`, `get_macro_series`, `validate_scenario`, `get_risk_profile`, `search_mitigation_library`, `get_result_pack`. **No tool or executor is wired into the graph:** no production module imports `agents.tools.financial`, `.system` or `.executor`. |
| **M4 Scenarios & Guardrails** | **COMPLETE** (with a documented deviation) | Translator (params/text, bounded retries), deterministic bounds re-check, an enforced `block` (`route_after_bounds`), and a `scenario_confirm` interrupt that shows the candidate and commits only the echoed, revalidated params (Phase D). `test_m4_*.py`, `test_scenario_confirm_resume.py`. | The interrupt lives inside the translator, not after the bounds node as agents.md §2 draws it. On resume the LLM is called again and its answer discarded (if the provider is down at that moment, the run continues without a scenario, with a `degrade` event; tested). |
| **M5 Stress, Mitigation, Reporting** | **COMPLETE** (deterministic implementation) | `stress_engine` (Phase 8 engine), library-grounded `mitigation`, deterministic `report` with a content-hash `result_pack_ref`, and a `numeric_verifier` that escalates to `needs_review`. `test_m5_*.py`. FR7/FR8 acceptance holds. | Mitigation and report are **templates, not LLM steps** (agents.md lists them as LLM). Report regeneration (≤2 attempts) is not applicable while the report is deterministic. |
| **M6 Integration & Acceptance** | **PARTIALLY COMPLETE** | Integration tests run the real graph (`test_m5_graph_integration.py`) and the real API end to end (`test_api_analyses.py`); live PostgreSQL checks passed (Phase B 27/27, Phase E 11/11). | No formal acceptance run against `requirements.md` FR1–FR14 / NFR1–NFR10 exists. Not measured: NFR4 (p95 run time), NFR9 (agent tests with the real GLM adapter), FR10 (SSE). Acceptance status per requirement: **NEEDS VERIFICATION**. |
| **M7 Supervised Bankruptcy Prediction** | **PARTIALLY COMPLETE** | HGB research pipeline on **UCI 572** (94 features), a deterministic artifact with metadata, and a repeated-CV comparison (HGB / balanced HGB / RF / LR) with evidence (`docs/ml-engine/model-comparison.md`, `docs/evidence/phases-a-c/supervised-cv/`). | The **Kaggle datasets have no labels**, so no supervised model can be trained or evaluated on Kaggle data. HGB is **not integrated** (feature-space incompatibility, §6). XGBoost was not evaluated and is not installed. |
| **M8 Backend & Domain APIs** | **PARTIALLY COMPLETE** | Phase E core workflow (§4). | Stress-test and simulation APIs, breach policies, scenario management on an existing analysis, explanations, SSE, metrics, normalized persistence, report export, and Postman coverage (§4, §5). |

---

## 2. A–H execution progress

| Phase | Status | Notes |
|---|---|---|
| **A Stabilisation** | **COMPLETE** | The 11 baseline failures were fixed, stray files removed, and the code is lint/type clean. Committed in `83164e7`. |
| **B Security & database** | **COMPLETE** | scrypt hashing with rehash-on-login; a mandatory JWT secret; no admin self-registration; throttling; migration 0002 verified on PostgreSQL 18.3 (27/27). Committed in `83164e7`. `docker compose` itself was never run (Docker is not installed): **NEEDS VERIFICATION**. |
| **C ML architecture & model selection** | **COMPLETE** (analysis + safe fixes) | Isolation Forest guard and sentinel fixed; HGB verified and kept research-only; engine concentration/Spearman fixed. Several decisions are still open (§10). |
| **D LangGraph orchestration** | **COMPLETE** | Verifier, routing, topology and confirm/resume fixed. Committed and pushed in `56f3788`. |
| **E FastAPI backend** | **PARTIALLY COMPLETE** | The core workflow is implemented and verified (§7) but **uncommitted**. The deferred items in §5 belong to the full M8/api.md scope. |
| **F Frontend** | **NOT STARTED** | No frontend code (the `docker-compose.yml` frontend entry is commented out). |
| **G Testing & integration** | **NOT STARTED** | Backend test depth is high, but there is no frontend–backend, Postman or E2E work yet. |
| **H Documentation & deployment** | **NOT STARTED** (as a phase) | Documentation exists from earlier phases (README, architecture, model docs); no deployment. |

---

## 3. Original eight-phase roadmap

| Roadmap phase / item | Status | Evidence / gap |
|---|---|---|
| **1 Stabilise the existing project** | **COMPLETE** | |
| · Review M1–M8 | COMPLETE | Done in the initial audit; refined by this report. |
| · Resolve the 11 failing tests | COMPLETE | 10 owner-column + 1 stray file (Phase A). |
| · Migrations and company–user relationship | COMPLETE | Migration 0002 backfill, verified on PostgreSQL. |
| · Stray files, architecture test failures | COMPLETE | |
| · Clean baseline | COMPLETE | Now 1091 passed, 0 failed. |
| **2 Backend security & database** | **COMPLETE** | |
| · Password hashing | COMPLETE | scrypt (documented deviation from bcrypt/argon2). |
| · Insecure JWT fallback removed | COMPLETE | |
| · Privilege escalation prevented | COMPLETE | |
| · Migrations and PostgreSQL verified | COMPLETE | 0001–0003 on PostgreSQL 18.3. |
| · Auth and ownership tested | COMPLETE | |
| **3 Complete AI agent system** | **PARTIALLY COMPLETE** | |
| · Complete LangGraph | COMPLETE | Phase D. |
| · Review all 15 planned tools | PARTIALLY COMPLETE | 5/15 exist. |
| · Implement and test missing tools | NOT STARTED | 10 tools missing. |
| · Agents use verified calculations | NOT STARTED for specialists | Their findings carry no drivers. The deterministic engine, the stress test and the numeric verification of the report do use verified values. |
| **4 Machine-learning integration** | **PARTIALLY COMPLETE** | |
| · Isolation Forest anomaly detection | COMPLETE | §6. |
| · HGB bankruptcy prediction on Kaggle data | NOT STARTED (blocked) | Kaggle data is unlabeled; HGB was trained on UCI 572 instead (research only). |
| · XGBoost candidate | NOT STARTED | Not installed; Phase C recommended against adding it without a labelled, compatible dataset. |
| · 95 vs 27 features investigated | COMPLETE | 94 UCI features (one constant dropped) vs 27 app features; not mappable (Phase C). |
| · Integrate HGB into risk assessment with valid inputs | NOT STARTED (blocked) | Needs a labelled, application-compatible dataset (pending decision). |
| · Benchmark only on valid comparable data | COMPLETE | UCI repeated CV only; no cross-dataset scores. |
| · Never combine model scores arbitrarily | COMPLETE | The composite is deterministic; ML is reported separately. |
| **5 Complete FastAPI backend** | **PARTIALLY COMPLETE** | |
| · Financial analysis | COMPLETE | Phase E. |
| · Bankruptcy prediction | NOT STARTED | No valid model for application data. |
| · Anomaly detection | COMPLETE | `/analyses/{id}/anomalies`. |
| · Stress testing | PARTIALLY COMPLETE | Only inside a scenario analysis; no `/stress-tests`. |
| · Report generation | COMPLETE | `/analyses/{id}/report`, JSON only. |
| · Authentication and protected routes | COMPLETE | |
| **6 Frontend development** | **NOT STARTED** | |
| **7 Full integration & testing** | **NOT STARTED** | Postman covers 2 auth requests only; no frontend integration or E2E. Backend model inference and DB/auth are tested. |
| **8 Documentation & deployment** | **PARTIALLY COMPLETE** (docs) / **NOT STARTED** (deployment) | |
| · README, architecture, model and API docs | Exist | OpenAPI at `/docs`; model docs in `docs/ml-engine/`. |
| · Vercel frontend, Oracle Cloud backend, availability checks | NOT STARTED | |

---

## 4. M8 versus Phase E (detailed)

| M8 requirement | Phase E delivers | Status | Gap |
|---|---|---|---|
| Authentication & company management | register, login, me; company CRUD (owner-scoped, 404 for others); `{total, items}` list | **COMPLETE** | |
| Financial data ingestion & validation | Synthetic generation on create; `POST /companies/{id}/financials` (manual JSON periods) with combined-dataset validation and coverage gate | **PARTIALLY COMPLETE** | No way to *read* the stored periods (api.md: "company + periods list"); no file upload (CSV/Excel/PDF); EDGAR import deferred. |
| Analysis creation & execution | `POST /companies/{id}/analyses` (202, background run), status, cancel, startup recovery | **COMPLETE** (single process) | In-process runner only; a restart loses runs waiting for confirmation (frozen: no cross-restart resume). |
| Risk assessments & results | `/risks` (dimensions, metric scores, composite, contributions, sensitivity), `/anomalies` | **PARTIALLY COMPLETE** | No `factors: [RiskFactor]`; metrics lack `value`/`band_source`; sensitivity shape differs (§8); `/explanations` deferred. |
| Scenario management | presets; scenario chosen at analysis creation (none/text/params/preset); `/scenarios/{id}/confirm` and `/cancel` | **PARTIALLY COMPLETE** | No `POST /analyses/{id}/scenarios` (scenarios on an existing analysis), no `GET` of a scenario, no multi-scenario comparison (FR14). |
| Stress tests | Stress runs inside a scenario analysis; `/report.stress` carries deltas, breaches and waterfall | **PARTIALLY COMPLETE** | No `/stress-tests`, `/simulate` or `/simulations`; baseline and stressed **trajectories/KPIs are not exposed** by any endpoint; no dimension deltas. |
| Mitigations | `/mitigations` (library-grounded, `verified_numbers`) | **COMPLETE** | `confidence` is a float (database.md says low/medium/high); not persisted in a table. |
| Breach policies | None | **NOT STARTED** | The engine supports a custom `BreachPolicy` (runway/DSCR/interest-coverage thresholds, `simulation/stress.py`), but the graph always uses the frozen default; no API, no persistence. |
| Database persistence | Migration 0003: `scenarios`, `agent_runs` (final-state snapshot), `guardrail_events`, `audit_log` | **PARTIALLY COMPLETE** | `risk_assessments`, `risk_factors`, `explanations`, `simulation_runs`, `stress_comparisons`, `mitigations`, `ml_artifacts`, `agent_steps`, `llm_calls` not created (deferred). |
| Reports & analysis history | `/report` (JSON), `GET /companies/{id}/analyses` (paginated history per company), `/trace` | **PARTIALLY COMPLETE** | No report export (PDF/Markdown); no cross-company history; `/trace` has no LLM-call records or step timings. |
| Error handling | One error envelope for every error, frozen code table, no input echo, correlation id on 500 | **COMPLETE** | |
| OpenAPI documentation | 26 operations, bearer auth declared, every 4xx/5xx documented as the envelope; regression-tested | **COMPLETE** | |
| Postman testing | Unchanged collection: 2 requests (register, login); `POSTMAN_TESTING_GUIDE.md` is empty and untracked | **PARTIALLY COMPLETE** (≈2 of 26 operations) | Collection for all endpoints, tests and environment. |
| Audit (FR9: "audit rows for every mutating action") | analysis create/cancel, scenario confirm/cancel, weights create/version | **PARTIALLY COMPLETE** | Company create/update/delete, financial ingestion and user registration are **not audited**. |
| Weights (FR11) | `GET/POST /weights`, `PUT` (new version row), applied to the composite | **COMPLETE** | No admin "default weights" management. |
| SSE progress (FR10), `/metrics` | None | **DEFERRED** | `/metrics` needs the `prometheus_client` dependency (approval). |

**Conclusion:** Phase E completes a **working subset** of M8: the core workflow from company to analysis to results, scenario confirmation, mitigations and report. It does **not** complete M8 as defined: stress-test/simulation APIs, breach policies, explanations, SSE, metrics, normalized persistence, report export and Postman coverage remain.

---

## 5. Missing API and backend requirements (consolidated)

1. **Stress & simulation APIs:** `POST /analyses/{id}/stress-tests`, `GET /stress-tests/{id}`, `POST /scenarios/{id}/simulate`, `GET /simulations/{id}`, plus trajectory and KPI exposure (FR6).
2. **Breach policies:** create, read and apply custom thresholds per analysis or stress test, with persistence.
3. **Scenario management:** `POST /analyses/{id}/scenarios` (re-run with a new scenario), `GET /scenarios/{id}`, multi-scenario comparison (FR14, priority C).
4. **Results completeness:** `/risks` `factors` and metric `value`/`band_source`; frozen sensitivity shape; `/explanations` (deterministic, SHAP, counterfactual and narrative layers, FR4); a company periods list.
5. **Observability:** SSE `/analyses/{id}/events` (FR10), `/metrics`, `agent_steps`/`llm_calls` instrumentation (FR9 trace completeness), audit rows for all mutating actions.
6. **Persistence:** the normalized result tables (derivable from `agent_runs.final_state`).
7. **Ingestion:** file upload (CSV/Excel/PDF) and EDGAR import (FR12, feature-flagged).
8. **Bankruptcy prediction endpoint:** blocked until a valid, application-compatible supervised model exists.
9. **Postman:** a full collection with tests for all operations.
10. **Operational:** multi-process or restart-safe execution (a durable queue and checkpointer) if more than one server process is needed; `docker compose` still to be verified.

---

## 6. Isolation Forest, HGB and XGBoost

| Model | Status | Verified facts |
|---|---|---|
| **Isolation Forest** | **COMPLETE** (integrated, opt-in) | Runs in the main graph as the `ml_anomaly` node when `include_ml=true`. The default `include_ml=false` is a pending decision. Uses 27 application features (`ml_engine/features.py`), a thin-data guard (`MIN_ML_COMPLETE_ROWS=10`) and the EBITDA≤0 sentinel. A runtime check on synthetic seed 1001 (24 months) gave 3 anomalies, all with SHAP drivers. Exposed by `GET /analyses/{id}/anomalies`. It does **not** feed the composite score (kept separate by design). |
| **HistGradientBoosting (HGB)** | **Research only; NOT integrated** | Trained on **UCI 572** (94 features), not Kaggle (Kaggle sets are unlabeled). Artifact metadata is tracked; the `.joblib` is git-ignored. `ml_engine/hist_gradient_boosting.py` inference code exists and is tested, but its only non-test caller is the research pipeline (`external_data/hgb_uci_pipeline.py`). **No graph node, runner or API calls it.** The 94 UCI features cannot be computed from application financials (27 features; undocumented rescaled UCI ratios). |
| **XGBoost** | **NOT STARTED** | Not installed, not referenced in code (only a comment in `uci_benchmark.py`). Phase C recommendation: do not add it before a labelled, compatible dataset exists. |

---

## 7. Phase E implementation and testing (verified in this audit)

| Check | Result | Source |
|---|---|---|
| Full test suite (re-run now) | **1091 passed, 0 failed**, 0 xfailed | `.tmp/audit_pytest.txt` |
| Coverage | **90%** (9195 statements, 906 missed); new API code 92–100% (`api/analyses.py` 97%, `services/analyses.py` 92%, `api/weights_audit.py` 97%, `errors.py` 95%) | same |
| Ruff (`backend scripts`) | clean | `.tmp/audit_ruff.txt` |
| Mypy | clean, 200 files | `.tmp/audit_mypy.txt` |
| New Phase E tests | 54: companies/data 17, analyses 25, weights/audit 8, OpenAPI 4 | `backend/tests/integration/test_api_*.py` |
| PostgreSQL 18.3 | **11/11** during Phase E (migration to head, API flow including pause/confirm, persistence, FK-safe delete, 0003 down/up); **not re-run** in this read-only audit (the throwaway cluster is stopped) | `.tmp/pg_phaseE_check.out` |
| Offline PostgreSQL DDL for 0003 | JSONB, BIGSERIAL, `ON DELETE CASCADE` | `.tmp/pg_offline_0003.sql` |
| OpenAPI | 26 operations exactly; bearer auth on all but register/login/health; error envelope documented | `test_api_openapi.py` |

Not verified:
- concurrent requests or multi-worker deployment;
- real LLM provider behaviour (tests use a fake model);
- `docker compose`;
- load/latency (NFR4).

---

## 8. Documented API deviations (frozen api.md vs implementation)

| Area | Frozen api.md | Implemented | Recorded in progress report? |
|---|---|---|---|
| Company create body | `{origin: synthetic, generator}` / `{origin: manual, financials}` | flat body + `generator_config`; manual periods via `POST /companies/{id}/financials` | yes |
| Company `PUT`/`DELETE` | not specified | present (pre-existing) | yes |
| `GET /companies/{id}` | company + **periods list** + coverage | company + `period_count` + `coverage_report` | **no (found in this audit)** |
| Added endpoints | none | `GET /companies/{id}/analyses`, `/analyses/{id}/anomalies`, `/analyses/{id}/report`, `POST /companies/{id}/financials` | yes |
| Analysis status | frozen fields | + `pending_scenario_id` | yes |
| `/risks` metrics | `{formula_id, value, score, band_source}` | `{formula_id, score, contribution}` | **no** |
| `/risks` composite sensitivity | `{per_weight: [{dimension, minus20, plus20}]}` | flat `sensitivity` dict (`sensitivity_summary`) | **no** |
| `/risks` factors | `factors: [RiskFactor]` | absent | **no** |
| Analysis cancel | while pending or running (cooperative) | while pending or awaiting confirmation | yes |
| `/trace` | steps with agent, summaries, tool calls and latency; `llm_calls` | steps `{seq, node, status}`; `llm_calls: []` | partly (only `llm_calls`) |
| `/mitigations.confidence` | database.md: low/medium/high | float | **no** |
| `guardrail_events.action` CHECK | allow/clamp/degrade/block/human_review | no CHECK (wider vocabulary) | yes |
| 405 responses | not specified | mapped to `NOT_FOUND` | yes |
| Deferred | SSE, `/metrics`, scenarios-on-analysis, simulate/stress-tests/simulations, explanations, EDGAR import | absent | yes |

---

## 9. Git status (recorded, not changed)

- Branch `main`, in sync with `origin/main` (`56f3788`); **nothing staged**; no stashes.
- **Modified tracked (10):** `backend/agents/graph.py`, `backend/agents/nodes/deterministic.py`, `backend/app/api/companies.py`, `backend/app/main.py`, `backend/app/schemas/companies.py`, `backend/app/services/companies.py`, `backend/data_engine/storage.py`, `backend/database/models.py`, `backend/tests/integration/test_auth_api.py`, `docs/PROJECT_DEVELOPMENT_PROGRESS.md` (567 insertions, 65 deletions).
- **Untracked Phase E (11):** `backend/app/api/analyses.py`, `backend/app/api/weights_audit.py`, `backend/app/errors.py`, `backend/app/schemas/analyses.py`, `backend/app/services/analyses.py`, `backend/database/migrations/versions/0003_run_results_audit.py`, `backend/tests/integration/conftest.py`, `backend/tests/integration/test_api_{analyses,companies_data,openapi,weights_audit}.py`.
- **Untracked, held back (9, unchanged):** `audit_script.py`, `python.ipynb`, `setup_db.sql`, `verify_tables.py`, `write_report.py`, `docs/AI_BUSINESS_RISK_FULL_PROJECT_REPORT.md`, `docs/PROJECT_AUDIT_REPORT.md`, `docs/PROJECT_EXECUTIVE_SUMMARY.md`, `docs/postman/POSTMAN_TESTING_GUIDE.md` (empty).
- **New from this audit (1):** `docs/audits/M1-M8_PHASE_E_AUDIT.md`.

---

## 10. Prioritised remaining work

**P0: before closing Phase E**
1. Your review, then the Phase E commit (21 files; push separately).
2. Decide whether to close the small contract gaps now or in a later M8 pass:
   - `GET /companies/{id}` periods list;
   - `/risks` `factors`, metric `value`/`band_source` and the frozen sensitivity shape;
   - audit rows for company, financial and registration mutations.
3. Record the deviations newly found here (§8, "no") in the progress report.

**P1: complete M8 (backend/domain API)**
1. Stress-test and simulation endpoints exposing trajectories, KPIs, breaches, waterfall and dimension deltas (FR6).
2. Breach-policy API and persistence, applied through the existing `BreachPolicy`.
3. `POST /analyses/{id}/scenarios` and `GET /scenarios/{id}`.
4. `/explanations` (the SHAP data already exists in `ml`).
5. SSE events (FR10) and `/metrics` (needs dependency approval).
6. `agent_steps`/`llm_calls` instrumentation; the normalized result tables.
7. A full Postman collection with tests (also roadmap Phase 7).

**P2: complete the agent system (roadmap Phase 3; M2/M3)**
1. Implement the 10 missing tools.
2. Wire the executor into the specialists so findings carry verified `drivers`.
3. Extend numeric verification to specialist narratives.

**P3: ML decisions (roadmap Phase 4; M7)**
1. Choose a labelled, application-compatible dataset (approval needed) before any HGB integration or bankruptcy-prediction endpoint.
2. XGBoost: recommended no, until (1) exists.
3. The `include_ml` default.

**P4: later phases**
1. **F (frontend):** dashboard, companies, data input, results, anomalies, stress and reports.
2. **G (integration):** Postman, E2E, frontend–backend integration.
3. **H (documentation and deployment):** Vercel frontend, Oracle Cloud backend, availability checks.

---

## Addendum (same day): P0 gaps closed after this audit
The findings above are the audit snapshot. These items have since been closed (uncommitted, part of Phase E):
- **`/risks`:** metric `value` and `band_source`; the frozen `{per_weight: [{dimension, minus20, plus20}]}` sensitivity; `factors`.
- **Storage:** the frozen `risk_assessments` and `risk_factors` tables were added to migration 0003.
- **`GET /companies/{id}`:** now returns its `periods` list.
- **Audit:** rows for `user.register`, `company.create` / `update` / `delete` and `company.financials.add`.
- **Progress report:** the remaining deviations (trace steps, mitigation confidence type, `band_source` definition) are now recorded there.

Details and verification are in `docs/PROJECT_DEVELOPMENT_PROGRESS.md`, under "P0 contract gaps closed". The M8 status stays **PARTIALLY COMPLETE**: the P1 items in §10 remain.

**Still pending from earlier phases:**
- rank-stability metric;
- unverified engine imputations and missing market inputs;
- concentration spec ambiguity;
- `include_ml` default;
- XGBoost;
- labelled dataset;
- migration 0002 design;
- deleting `.tmp/pg_throwaway_data`;
- `docker compose` verification.
