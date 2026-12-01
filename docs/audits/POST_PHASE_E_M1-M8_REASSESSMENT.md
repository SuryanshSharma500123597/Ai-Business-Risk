# Post-Phase E reassessment: M1–M8, the eight-phase roadmap and the A–H plan
*Read-only audit · baseline `ee613b4` · 2026-12-01*

## 1. Executive summary
- **Overall:** phases A–E delivered a solid, well-tested deterministic core: the risk engine, stress testing, ML anomaly detection, a LangGraph pipeline with ownership and audit guarantees, and a working core API. The suite gives 1113 passed, 0 failed; Ruff and Mypy are clean.
- **Against the original plan:** only **M1 is complete**. M2–M8 are **partially complete**.
- **The largest structural gap is the agent layer (M2/M3).** Specialists call the LLM with **no tools**, so their findings never contain verified values. Only 5 of the 15 planned tools exist, and **none is connected to the production graph**.
- **New compared with the previous audit:**
  - guardrail 11 (human-review triggers) is **not implemented**;
  - run budgets and timeouts (guardrail 13) are **not enforced**;
  - run counters are never incremented, apart from `replans`;
  - the LLM adapter has **no retries or backoff** (agents.md §5 specifies them).
- **M8:** 17 of the 26 api.md endpoints exist, and 9 are missing. Breach policies have no API at all.
- **M7:** HGB is research-only, and its integration is **blocked by data**: no labelled dataset matches company financials. XGBoost does not exist in the project.
- **Bugs found:** no data-corrupting or security defect in the current single-process setup. One deployment risk: the startup recovery would wrongly fail other workers' runs if the server ran with more than one worker.
- **Earlier audit superseded:** `M1-M8_PHASE_E_AUDIT.md` called **M4 and M5 COMPLETE**. This reassessment downgrades both to partially complete, because of the missing guardrails and the template-based mitigation and report.

## 2. Verified Git and working tree
- Branch `main`; HEAD = `origin/main` = **`ee613b4`**.
- No tracked changes, nothing staged, no stashes, no commits since `ee613b4`.
- **Untracked: exactly the 9 held-back files**, all dated 29–30 November, before this session's work, so untouched: `audit_script.py` (0 B), `python.ipynb`, `setup_db.sql`, `verify_tables.py`, `write_report.py`, the three stale reports in `docs/`, and `docs/postman/POSTMAN_TESTING_GUIDE.md` (0 B).
- **Re-run during this audit:** pytest 1113/1113 passed; Ruff clean; Mypy clean (202 files).

**Where M1–M8 are defined:** no milestone document exists in the repository.
- The milestones appear only as tags in code and docs: M1a–c, M2, M3, M4-C1–C3, M5-A–F, M7-B/C/D, M8.
- The master specification uses Phases 0–13 instead: Phase 9 = multi-agent, which matches M1–M5; Phase 10 = API, which matches M8; Phase 12 = hardening; Phase 13 = evaluation.
- **Authoritative sources used:** your M1–M8 definitions for scope, and the frozen `agents.md`, `api.md`, `database.md`, `requirements.md` and master specification for detail.
- The held-back `AI_BUSINESS_RISK_FULL_PROJECT_REPORT.md` uses a **conflicting** M1–M8 mapping and was not used.

## 3. M1–M8 status

| Milestone | Status | One-line reason |
|---|---|---|
| M1 Architecture and State | **COMPLETE** | 24-field state, ownership wrapper and audit reducers are in production use and tested |
| M2 Multi-Agent Orchestration | **PARTIALLY COMPLETE** | Topology, routing and resume work; specialist findings are LLM-only with no verified values, and budgets/counters are not enforced |
| M3 Tools and Permissions | **PARTIALLY COMPLETE** | 5/15 tools exist and are tested in isolation; **none is wired into the production graph** |
| M4 Scenarios and Guardrails | **PARTIALLY COMPLETE** | Scenario flow is complete; guardrails 11 and 13 are missing, and 6–9 only run inside the unused executor |
| M5 Stress, Mitigation, Reporting | **PARTIALLY COMPLETE** | Deterministic core works end to end; mitigation and report are templates (the frozen spec says LLM), and the report shows no stress figures |
| M6 Integration and Acceptance | **PARTIALLY COMPLETE** | Strong integration tests; no acceptance run against the FR/NFR requirements, no CI, `docker compose` never run |
| M7 Supervised Bankruptcy | **PARTIALLY COMPLETE** | UCI HGB research is complete; integration is blocked by data; XGBoost not started |
| M8 Backend and Domain APIs | **PARTIALLY COMPLETE** | 17/26 api.md endpoints; breach policies, stress and simulation APIs, explanations, SSE and metrics missing |

## 4. Milestone findings

**M1 Architecture and State: COMPLETE**
- **Requirement:** a frozen run-state schema, field ownership and an audit trail (agents.md §1).
- **Implemented:**
  - `RiskState` (24 fields; `agents/state.py`);
  - `GraphState` with pure reducers that reject duplicate or stale audit records (`graph_state.py`);
  - `FIELD_OWNERS` and `guarded_node` (`nodes/_wrapper.py`), used by the production graph.
- **Tests:** `test_state_contract.py`, `test_m1a_proof_graph.py`, `test_m1b_deterministic_path.py`.
- **Limitation:** `FIELD_OWNERS["status"]` still names `echo_bravo`, a test proof node, as an owner. This is harmless, but it is test scaffolding inside a frozen production policy.
- **Remaining:** none.

**M2 Multi-Agent Orchestration: PARTIALLY COMPLETE**
- **Requirement:** a supervisor plans the run; specialists produce findings whose `drivers[]` must reference computed values ("never the agent's own arithmetic", agents.md §3); bounded replanning; budgets and timeouts (agents.md §2).
- **Implemented and verified (Phase D):**
  - the full topology is drawn and asserted;
  - one bounded replan (`supervisor_gate`);
  - routing on scenario bounds;
  - confirm/resume;
  - `needs_review` escalation.

  With no LLM configured, the run degrades to the deterministic path (FR13).
- **Not implemented:**
  - Specialist findings always have `drivers=[]` (`orchestration.py:180,190`), so their narratives are unverified LLM text. With no LLM they are all `degraded`; verified at runtime.
  - Specialists run in a **fixed order**, not "the plan's order" (agents.md §2).
  - `RunConfig.budgets` (run timeout and token budget) is **never enforced**.
  - `counters.llm_calls`, `tool_calls` and the token counts are **never incremented**; only `replans` is.
  - The LLM adapter (`llm.py`) makes one attempt with a 30 s timeout and **no retries or 2 s/8 s backoff** (agents.md §5).
  - Prompt hashes exist but are not logged per call.
- **Tests:** `test_m2_orchestration.py`, `test_m5_graph_integration.py`, `test_scenario_confirm_resume.py`.
- **Remaining:** connect tools to the specialists (depends on M3); enforce budgets, timeouts and counters; add the retry policy; respect plan order (or accept the fixed order formally).

**M3 Tools and Permissions: PARTIALLY COMPLETE**
- **Requirement:** 15 tools with a central permission matrix, timeouts and retries (agents.md §4).
- **Implemented:**
  - registry, permission matrix, strict input/output validation and the bounded executor (`agents/tools/registry.py`, `executor.py`);
  - 5 tools: `get_run_status`, `list_presets`, `get_financials`, `compute_ratios`, `compute_altman_z`.
- **Integration:** **no production module imports `agents.tools.financial`, `.system` or `.executor`.** The tools register only when the tests import them, so in production the registry is empty and permission enforcement never runs.
- **Missing tools (10):** `get_market_series`, `compute_market_risk`, `get_fx_commodity_exposure`, `compute_efficiency_metrics`, `get_operations_profile`, `get_macro_series`, `validate_scenario`, `get_risk_profile`, `search_mitigation_library`, `get_result_pack`.
- **Tests:** `test_m3_tools.py`, `test_m3_executor.py` (unit level only).
- **Remaining:** implement the 10 tools; connect the executor to the specialists; integration tests showing tool calls, denials and timeouts inside real runs.

**M4 Scenarios and Guardrails: PARTIALLY COMPLETE**
- **Scenarios (complete):**
  - params and text translation with bounded retries;
  - a deterministic bounds re-check whose `block` is enforced (`route_after_bounds`);
  - the `scenario_confirm` pause, which shows the validated candidate and commits only the echoed, revalidated params;
  - cancel, and resume through the API.

  Tests: `test_m4_*`, `test_scenario_confirm_resume.py`, `test_api_analyses.py`.
- **Guardrails, per master specification §24:**
  - Active in production:
    - 1 (schema);
    - 2 (numeric);
    - 3 (coverage gate);
    - 4 (source licence tags, partial);
    - 5 (scenario bounds);
    - 10 (calculation verification, escalating to `needs_review`; the regeneration loop does not apply while the report is a template);
    - 12 (fixed prompts, documented).
  - 6–9 (permissions, loop limits, timeouts, tool validation) exist **only in the unwired executor**.
  - **11 is not implemented anywhere.** The human-review triggers (composite > 85, three or more guardrail events, coverage below 70%, specialists disagreeing on a dimension's direction) never fire, so a composite of 90 ships as `completed`.
  - **13 is not implemented** (token and cost budget).
- **Deviations:**
  - The pause sits inside the translator, not after the bounds node.
  - The LLM is called again on resume and its answer discarded.
  - The master specification says "replanning ≤ 2" while agents.md says "≤ 1 loop"; the code follows agents.md (an ambiguity, recorded).
- **Remaining:** guardrail 11; guardrail 13; activate 6–9 via M3.

**M5 Stress, Mitigation, Reporting: PARTIALLY COMPLETE**
- **Calculated deterministically:**
  - stress engine: baseline and stressed runs, KPI deltas, breaches, waterfall (`nodes/stress_engine.py` → `simulation/stress.py`);
  - numeric verification (`numeric_verifier.py`).
- **Template-based (no LLM):**
  - `mitigation.py`: library rules, plus `NONE_FOUND` when no rule matches;
  - `report.py`: fixed sections built from committed values.

  So no agent invents financial figures, but agents.md §2/§3 specify **LLM** mitigation rationale and report prose.
- **Gaps:**
  - The report's stress section gives counts and breach names but **no stress figures**.
  - Trajectories are not shown anywhere.
  - The regeneration-with-feedback loop does not exist.
- **Tests:** `test_m5_*.py`, `test_m5_graph_integration.py`. Verified: the real run's report passes verification.
- **Remaining:** decide whether to formally accept the template design or add an LLM narrative layer kept in check by the verifier; put stress figures in the report.

**M6 Integration and Acceptance: PARTIALLY COMPLETE**
- **Implemented:** real-graph and real-API integration tests; PostgreSQL 18.3 checks (Phase B 27/27, Phase E 12/12).
- **Missing:**
  - an acceptance run against `requirements.md` FR1–FR14 and NFR1–NFR10;
  - measurements for NFR4 (p95 run time), NFR9 (the real GLM adapter) and NFR10 (offline mode);
  - CI (NFR7 requires "CI clean");
  - a `docker compose` run (Docker is not installed).
- **Remaining:** an acceptance matrix with evidence per requirement, CI and a container run.

**M7 Supervised Bankruptcy Prediction: PARTIALLY COMPLETE (integration blocked)**
- **Implemented:**
  - HGB research pipeline on **UCI 572** (CC BY 4.0, DOI 10.24432/C5004D; 95 feature columns, 1 constant dropped, **94 used**): `external_data/hgb_uci_pipeline.py`;
  - artifact metadata `data/models/hgb_uci/`; the binary is git-ignored and regenerable;
  - repeated-CV comparison: `docs/ml-engine/model-comparison.md`, evidence in `docs/evidence/phases-a-c/supervised-cv/`.
- **Kaggle:** the bankruptcy set is `bankruptcy_Test_X.csv`, a test matrix **with no labels**, licence unverified. The financial-statements set has no labels either; it is ODbL with "redistribution not recommended", unverified. So "HGB on Kaggle data" is impossible as worded.
- **Feature spaces:** 94 UCI features against 27 application features. The UCI definitions and scaling are undocumented, so no mapping can be established (`feature-compatibility.md`).
- **HGB integration:** `ml_engine/hist_gradient_boosting.py` exists and is tested, but its only non-test caller is the research pipeline. **It is not integrated.**
- **Isolation Forest (counted under M7 here):** integrated in the graph when `include_ml` is on, with 27 features and SHAP drivers; served at `/anomalies`; kept separate from the composite score.
- **XGBoost:** not installed, not in `pyproject.toml`; only a comment mentions it. **Does not exist.**
- **Remaining:** blocked until a labelled, application-compatible dataset is chosen (your decision). No score combination without a validated method.

**M8 Backend and Domain APIs: PARTIALLY COMPLETE**
- **Implemented:** 17 of the 26 api.md endpoints, plus 9 additional ones. Covered:
  - auth, company CRUD and ingestion;
  - analyses: create, status, risks, mitigations, trace, cancel, history;
  - anomalies, report;
  - scenario presets, confirm and cancel;
  - weights;
  - audit;
  - health.
- **Database:** migration 0003 adds six tables (verified: up/down offline and live on PostgreSQL).
- **P0 fixes verified in code and tests:**
  - every error uses the envelope;
  - `/risks` returns `value`, `band_source`, `per_weight`, `score_range`, `factors` and `detail_available`;
  - risk detail is stored only after the input hash and every composite, dimension and metric score of a re-evaluation match the run;
  - a save failure marks the run `failed`;
  - the input snapshot is taken at run start;
  - every mutating action is audited.
- **Rank stability:** explicitly deferred. Re-measured at 1.0 for 90/90 companies. The frozen method requires it, but api.md has no field for it, so decision D1 remains open.
- **Missing api.md endpoints (9):**
  - `/analyses/{id}/events` (SSE);
  - `/analyses/{id}/explanations`;
  - `POST /analyses/{id}/scenarios`;
  - `POST /analyses/{id}/stress-tests` and `GET /stress-tests/{id}`;
  - `/scenarios/{id}/simulate` and `/simulations/{id}`;
  - `/companies/{id}/edgar-import`;
  - `/metrics`.
- **Other gaps:**
  - **breach policies** (your M8 list; api.md has no endpoint, which is a conflict);
  - `agent_steps` and `llm_calls` tables;
  - Postman covers 2 of 26 operations.
- **Intentional deferrals (agreed scope):** SSE, metrics, simulate, stress-tests, explanations, EDGAR import, the normalized result tables.
- **Genuine defect:** `recover_orphaned_analyses` runs at every process start. Under several workers it would mark other workers' live runs `failed`. Today's single-worker setup is safe, but this blocks any multi-worker deployment.
- **Tests:** `test_api_companies_data.py` (17), `test_api_analyses.py` (25), `test_api_weights_audit.py` (8), `test_api_openapi.py` (4), `test_api_p0_contract.py` (22).

## 5. Eight-phase roadmap

| Phase | Status | Done | Remaining / blockers |
|---|---|---|---|
| 1 Stabilise | **COMPLETE** | 11 failures fixed; migrations; clean baseline | — |
| 2 Security and database | **COMPLETE** (one item NEEDS VERIFICATION) | scrypt hashing; mandatory JWT secret; no admin self-registration; throttling; PostgreSQL verified | `docker compose` never run |
| 3 AI agent system | **PARTIALLY COMPLETE** | LangGraph complete | 10 tools; wiring; verified drivers; guardrails 11 and 13; budgets and counters |
| 4 ML integration | **PARTIALLY COMPLETE** | Isolation Forest integrated; feature-compatibility study; valid benchmarking; no score mixing | HGB integration and XGBoost **BLOCKED** on a dataset decision |
| 5 FastAPI backend | **PARTIALLY COMPLETE** | analysis, anomalies, reports, auth | stress-test API; bankruptcy prediction (blocked by Phase 4) |
| 6 Frontend | **NOT STARTED** | — | depends on the P1 APIs |
| 7 Integration and testing | **NOT STARTED** | strong backend tests | Postman, E2E, CI; depends on Phase 6 |
| 8 Documentation and deployment | **PARTIALLY COMPLETE** (docs) / **NOT STARTED** (deployment) | README, architecture, model and API docs | Vercel, Oracle Cloud; multi-worker safety (M8 defect) |

## 6. A–H execution plan
- **A–E:** complete as checkpoints.
- **E covered the core-workflow scope you agreed;** M8 is not finished.
- **F, G and H:** not started.

## 7. Prioritised remaining work (none started)

**P0: critical correctness, security, data integrity**
- No active P0 defect in the current single-worker setup.
- **P0 before any multi-worker deployment:** make startup recovery worker-safe, for example by recording the owning process or a lease, and failing only runs whose owner is gone. Files: `services/analyses.py`, `main.py`. Acceptance: a two-worker test where neither worker fails the other's live run. **Needs an architectural decision** (in-process runs versus a durable queue).

**P1: M8 backend**
1. **Stress-test and simulation APIs** (`/stress-tests`, `/simulations`, `/scenarios/{id}/simulate`), exposing trajectories, KPIs, breaches, waterfall and dimension deltas (FR6).
   - Files: new router and service; `simulation_runs` and `stress_comparisons` tables (migration 0004).
   - Acceptance: FR6 outputs returned; waterfall closes within 0.5%; results reproducible.
   - Safe once D2 is decided.
2. **Breach-policy API** using the existing `BreachPolicy`. **Decision D2**, because api.md has no endpoint for it.
3. **`POST /analyses/{id}/scenarios`** (re-run with a new scenario). **Decision D2.**
4. **`/explanations`:** deterministic and SHAP layers from stored data; counterfactual and narrative layers need definitions. Partly safe.
5. **Instrumentation:** `agent_steps` and `llm_calls` tables, run counters, and a complete `/trace` (FR9). Safe; overlaps with P2.
6. **SSE `/events`** (FR10, replay via `Last-Event-ID`). Needs a design for the event store.
7. **`/metrics`:** needs approval for the new `prometheus_client` dependency.
8. **Postman collection** for all operations, with tests. Safe.
9. **EDGAR import:** priority S, feature-flagged. Needs network and licence approval.

**P2: M2/M3 agents**
1. Implement the 10 tools: safe individually.
2. Connect the executor to the specialists so `drivers[]` carry verified values. **Decision D3**, because it changes how specialists work.
3. Guardrail 11 (human-review triggers): needs an agreed mapping of triggers to `needs_review` (**D5**).
4. Guardrail 13 and run budgets and timeouts; run counters: safe.
5. LLM retries with 2 s/8 s backoff (agents.md §5): safe.
6. Numeric verification of specialist narratives: depends on item 2.
7. Specialists in plan order, or accept the fixed order (**D3**).

**P3: M7 ML**
- A labelled, application-compatible dataset (**D4**); HGB integration only after that.
- XGBoost (**D4**).
- The `include_ml` default (**D6**).
- No score combination without a validated method.

**P4: M6, frontend, documentation, deployment**
- An acceptance matrix with evidence for FR1–FR14 and NFR1–NFR10;
- CI;
- a `docker compose` run;
- phases F, G and H;
- deployment to Vercel and Oracle Cloud.

## 8. Decisions that need your approval
- **D1 Rank stability:** redesign it (for example, rank dimensions by weighted contribution) or drop it from the method. Today it is always 1.0, and the frozen documents conflict.
- **D2 Remaining M8 scope:** which deferred endpoints to build next, and how breach policies should look, since api.md has none (a contract extension).
- **D3 Agent tools and specialists:** how the 10 tools connect, whether specialists must cite tool output, and plan order versus fixed order.
- **D4 HGB and XGBoost:** which labelled, application-compatible dataset (if any), the integration strategy, and whether XGBoost deserves evaluation (previous recommendation: no, until a dataset exists).
- **D5 Guardrail 11:** thresholds and what they trigger (`needs_review` or a block).
- **D6 `include_ml` default.**
- **D7 Execution architecture:** stay single-worker with in-process runs, or move to a durable queue and checkpointer (affects P0 and deployment).
- **D8 Frozen-spec changes:** M5 as templates versus LLM narratives; formally recording the deviations (interrupt position, scrypt hashing, the extra endpoints).
- Plus the decisions still open from earlier phases: unverified engine imputations and missing market inputs; the concentration spec ambiguity; migration 0002 design; deleting `.tmp/pg_throwaway_data`.

## 9. Recommended next step
- **What:** decide **D2 and D1** first, then implement **P1 item 1 (stress-test and simulation APIs) and item 5 (instrumentation)**.
- **Why:**
  - The stress engine already exists, so item 1 exposes verified engine output rather than adding new logic.
  - The frontend (Phase F) depends on these APIs.
  - Instrumentation is also a prerequisite for P2 and for the acceptance matrix.
- **In parallel:** decide **D3 and D5** so the agent work (P2) can follow without contradicting the frozen specifications.

## 10. Confirmation
- During the audit, no files were created, modified or deleted, and no Git state changed: no staging, commit, push or other operation; the tree was clean at `ee613b4`, with only the 9 untracked held-back files.
- The only filesystem side effect during the audit was pytest's temporary folders under the git-ignored `.tmp`.
- This report file was written afterwards, with your approval. It is untracked and not staged or committed.
