# Project Development Progress

> **Reading note (added 2026-12-02).** This is a dated, append-only log; earlier entries are kept as written
> and many statements in them are **superseded** (for example "no frontend", "SSE not implemented",
> "guardrails 11 and 13 not implemented", and the older test counts). The current state is in
> [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) and the [README](../README.md). The section *Phase 1 verification
> and documentation overhaul* records the 2026-12-02 re-verification; the sections after it are dated 2026-12-03,
> newest last.

Resumable status log. Every number below was measured in this working tree unless marked *(agent-reported)* or *(not verified)*.
Raw outputs: `.tmp/` (local scratch, git-ignored since the Phase A-C checkpoint); the reproducible subset is copied, with personal paths redacted, to `docs/evidence/phases-a-c/`.

## Current phase
Phase A (stabilization) - complete. Phase B (security and database) - complete, independently reviewed, PostgreSQL-verified. Phase C (ML architecture) - analysis and safe fixes complete; items needing your approval are listed under Decisions. Phase A-C checkpoint committed and pushed (`83164e7`). Phase D (LangGraph) complete, committed and pushed (`56f3788`). Phase E (FastAPI backend) core workflow complete, committed and pushed (`ee613b4`). M8 P1 (the approved D2 scope) complete: steps 1-5 (D1 rank stability, migration 0004, breach policies, scenarios on existing analyses, stress tests) committed and pushed (`029109f`); step 6 (migration 0005 and run instrumentation) committed and pushed (`e31c3a9`); step 7 (explanations) committed and pushed (`9d77759`); step 8 (Postman and HTTP integration tests) committed and pushed (`028b38b`); step 9 (documentation and final audit) committed and pushed (`3e56a0e`) - see `docs/audits/M8_P1_FINAL_AUDIT.md`. M8 as a whole stays partially complete (21 of 26 api.md operations; SSE and `/metrics` are approved for Stage 3 but not implemented; standalone simulations and EDGAR import are formally deferred). Phases F-H not started. Post-M8 P1 reassessment: 14 decisions approved on 2026-12-01 (section "Approved decisions after the post-M8 P1 reassessment"); none implemented yet. Revised 2026-12-02: the ML direction is two models, Isolation Forest (unsupervised) and HGB (supervised), XGBoost out of the current scope (decision 15; decision 6 partly superseded, decision 7 reaffirmed); nothing implemented and no model production-ready.

## Baseline (before any change)
- Tests: 756 collected, 745 passed, 11 failed, 0 skipped. Coverage 87% (7792 statements, 1021 missed).
- Working tree: HEAD `af0484c` = Phase 9 M1a-M1c only. M2-M5, M8 auth/API, HGB inference, 191 tests and several docs are uncommitted (59 status entries).
- The 563 vs 756 discrepancy: committed tests reconstruct to 565; the 2-test gap to 563 is unexplained.

## Failure causes (verified)
| Failures | Cause |
|---|---|
| 6 in `integration/test_models.py`, 3 in `test_storage.py`, 1 in `test_cli.py` | `companies.user_id` is NOT NULL (models.py:71, migration 0002) but `data_engine/storage.py` `save_company`, `scripts/seed_db.py` and test fixtures create companies without an owner. The CLI cause is the same (`seed failed: NOT NULL constraint failed: companies.user_id`). |
| 1 in `unit/test_architecture_imports.py` | `ast.parse` of `backend/agents/fix_stress.py` raises IndentationError. The file holds a PowerShell fragment, not Python. |

## Phase A changes made
| File | Change |
|---|---|
| `backend/database/migrations/versions/0002_add_company_user_owner.py` | Backfills owner-less companies to a non-login placeholder user (`legacy-owner@abr.invalid`, unusable hash) before NOT NULL. The placeholder is created only if orphans exist. Downgrade unchanged (placeholder user is kept). |
| `backend/data_engine/storage.py` | `save_company` takes required keyword `owner_id` and stores it as `user_id`. |
| `scripts/seed_db.py` | Creates or reuses a non-login seed owner; new `--owner-email` option (default `seed-owner@abr.invalid`). |
| `backend/tests/conftest.py` | New `owner_id` fixture. |
| `backend/tests/integration/test_models.py`, `backend/tests/test_storage.py` | Pass an owner. `test_invalid_data_origin_rejected` previously passed for the wrong reason (it would have raised on the missing owner); it now tests the CHECK constraint. |
| `backend/tests/integration/test_migrations.py` | Added `test_0002_backfills_populated_database` (populated upgrade, downgrade, re-upgrade) and `test_0002_empty_database_creates_no_legacy_owner`. |
| `backend/agents/nodes/stress_engine.py` | Imported `ValidatedScenario` (annotation at line 87 referenced an undefined name). |

No files created besides this report and `.tmp/`. No files deleted. No Git mutations.

## After Phase A so far
**Update (stray files deleted with user approval):** `backend/agents/fix_stress.py` and `backend/agents/nodes/test_py.py` (both untracked, unreferenced) were deleted. Result: **758 collected, 758 passed, 0 failed, 0 skipped; coverage 87% (7791 statements, 998 missed)**. Mypy now runs without exclusions: 32 errors in 10 files. Ruff: 140 findings (the 4 invalid-syntax entries are gone). Raw output: `.tmp/after_stray_delete_pytest.txt`. The figures in the bullets below are from before the deletion.

- Tests: 758 collected, 757 passed, 1 failed, 0 skipped. Coverage 87% (7792 statements, 999 missed), measured with pytest-cov.
- Remaining failure: architecture test, blocked on the stray `fix_stress.py` (needs your permission; see below).
- Ruff: 144 findings (145 before). Top rules: F401 unused import 45, E501 34, B008 16, I001 16, E402 13, invalid-syntax 4 (all in `fix_stress.py`). `ruff format --check`: 53 files would be reformatted. Nothing auto-fixed.
- Mypy (excluding `fix_stress.py`, which otherwise stops mypy with a syntax error): 32 errors in 10 files, mostly test files (HGB tests passing `None`/mocks), pydantic `from_attributes` in `app/api/auth.py` and `companies.py`, and `stress_engine.py:240` (`state.get("data")` may be `None`). Before the import fix: 33.

## Findings from parallel read-only investigations
Agents: project-explorer reported itself as Haiku 5.5 *(unverifiable; configured model not checked)*; ml-researcher and code-reviewer reported Sonnet 5.5. Agent models were not changed.

**Docs vs code** *(agent-reported, spot-checked where noted)*
- No frontend, no CI, no Vercel config. `Dockerfile` and `docker-compose.yml` (db + backend) exist.
- `docs/01_architecture/api.md` lists ~25 endpoints. Mounted: auth (3), companies (5), health (1). Missing: analyses, scenarios, simulations, stress-tests, weights, audit, SSE, metrics, edgar-import.
- `PROJECT_AUDIT_REPORT.md:56` claims bcrypt and an environment-configured secret; code uses salted SHA-256 and a fallback secret (confirmed by me).
- Stray: `audit_script.py` (empty), `write_report.py`, `verify_tables.py` (broken), `setup_db.sql`, `log.txt`, `python.ipynb`, `test_results.txt`, `fix_stress.py`, `nodes/test_py.py`.
- Not git-ignored: `.tmp/`, `test_results.txt`, `log.txt`.

**ML** *(agent-reported)*
- UCI bankruptcy: 6819x96, 220 positives (3.23%), CC BY 4.0. Kaggle bankruptcy (5000x65) and financial-statements (161x23) have no labels; licences are unverified.
- The HGB benchmark trains on **94** features (a constant column is dropped), but `models.py:22` declares 95. Any artifact declaring 95 would not match.
- Threshold is chosen from out-of-fold training predictions (no test leakage found). Weak points: one 80/20 split with 44 test positives, no imbalance handling for HGB, no calibration, no group/time split.
- Only ~35-45 of the 94 UCI features look derivable from the app schema, and the UCI definitions are undocumented. Recommendation: keep HGB as research for now.
- XGBoost and LightGBM are not installed and not referenced in code.
- Isolation Forest with `include_ml=True` crashes on thin data: empty periods raise `KeyError`, fewer than 8 periods raise `ValueError`, and `ml_anomaly` does not catch either.

**LangGraph** *(agent-executed in memory, not yet reproduced by me)*
- A deterministic scenario run (`ScenarioRequest(kind="params", ...)`) executes the full M5 chain and ends `completed`, but the numeric verifier reports `passed=False` with 8 mismatches. Its number extractor counts digits inside identifiers such as `MIT-DSCR-002`, so it fails on real reports.
- The interrupt/resume path pauses and resumes, but resume re-runs the translator and re-calls the LLM, so the committed scenario can differ from the one the human confirmed.
- `run_graph_compact` raises a pydantic `ValidationError` on an interrupted graph.
- The conditional edge after `guardrail_scenario_bounds` reads a state key that does not exist and maps both outcomes to `stress_engine`. Guardrail "block" events are not enforced.
- `report.py:281` uses `str(id(pack))` as `result_pack_ref`.
- Several M5 tests are vacuous; `test_mitigation_duplicate_breach_rules` has no body.

## Phase A completion
Measured after all Phase A work (raw output: `.tmp/phaseA_final_pytest.txt`):
- **Tests: 776 collected, 773 passed, 0 failed, 0 skipped, 3 xfailed (strict).** Coverage 87% (7778 statements, 997 missed), measured with pytest-cov.
- **Ruff: 0 findings** (`ruff check backend scripts`). **Mypy: 0 errors** over 179 source files. `ruff format --check` still lists 45 files; formatting was deliberately not mass-applied.
- The test count rose from 756 because `test_hgb_basic.py` was a top-level script (0 tests, ran at collection) and is now 10 real tests, plus new migration, report and graph-integration tests.

### Additional Phase A changes (after the first checkpoint)
| File | Change |
|---|---|
| `backend/agents/fix_stress.py`, `backend/agents/nodes/test_py.py` | Deleted with user approval (untracked, unreferenced). |
| `pyproject.toml` | Ruff `extend-immutable-calls` for `fastapi.Depends/Query/Path/Body/Header` (silences 16 B008 on the standard FastAPI pattern). |
| `backend/app/schemas/{auth,companies}.py` | `from_attributes=True`; `from_orm(obj: Any)` typed; unused imports removed. |
| `backend/agents/nodes/stress_engine.py` | Explicit `None` guard on `state["data"]`; import of `ValidatedScenario`. |
| `backend/ml_engine/models.py` | Mid-file imports (Isolation Forest section) merged into the top import block. |
| `backend/ml_engine/hist_gradient_boosting.py` | `run_hist_gradient_boosting_inference` accepts `None` in its signature (the code already handled it). |
| 17 files | `ruff --fix` limited to F401, I001, UP034/037/045 (unused imports, import order, annotation style) after checking that no removed import was re-exported. Remaining long lines wrapped by hand. |
| `backend/tests/agents/test_hgb_basic.py` | Rewritten from a collection-time script into pytest tests with the same assertions (plus parametrization). |
| `backend/tests/agents/test_m5_numeric_verifier.py` | Rewritten. The old "failure" tests passed only through the empty-result-pack shortcut. Tests now supply a composite, check real mismatch messages, genuinely test relative vs absolute tolerance, and the audit sequence. The old test for 0.98 vs 0.95 would have failed on the real path because the frozen absolute tolerance is 0.05. |
| `backend/tests/agents/test_m5_graph_integration.py` | Rewritten. Runs the real graph with and without a scenario. Asserts the no-scenario path skips the scenario and M5 nodes, and the `params` scenario path runs `scenario_translator -> guardrail_scenario_bounds -> stress_engine -> mitigation -> report -> numeric_verifier -> finalize` and fills the M5 channels. |
| `backend/tests/agents/test_m5_report.py` | Composite-and-stress test now supplies real inputs and asserts report content. Unused variable removed. |
| `backend/tests/agents/test_m5_mitigation.py` | Empty `test_mitigation_duplicate_breach_rules` given its own assertions (moved from the tail of another test). Typed `status`; `zip(strict=True)`. |
| `backend/tests/agents/test_m5_stress.py` | Removed a stray `return [...]` pasted into a test. |
| `backend/tests/agents/test_m4_routing.py` | Removed an unused variable; wrapped a long line. |
| `backend/tests/unit/test_hgb_inference.py` | Added `is not None` asserts so type narrowing is real; wrapped long lines. |

### Known defects now pinned by strict xfail tests
These fail today by design; they will turn into failures (XPASS-strict) the moment the defect is fixed, forcing the marker to be removed. They are Phase D work, not hidden.
1. `test_identifier_digits_are_not_numeric_claims`: the number regex reads digits inside identifiers such as `MIT-DSCR-002`.
2. `test_failed_verification_escalates_to_needs_review`: a failed verification never reaches `needs_review`; `MAX_REGEN_ATTEMPTS` is unused.
3. `test_scenario_numeric_verification_passes`: on the real scenario run the verifier reports `passed=False`, yet the run ends `completed`.

### Phase A acceptance check
- Full suite passes: yes (773 passed, 0 failed; 3 strict xfails are documented defects).
- No unexplained failures: yes. All 11 original failures were explained (10 owner-column contract, 1 stray file).
- Existing functionality preserved: yes by test evidence; no test assertion was removed to get green. Replaced tests are strictly stronger (see table), except that `test_hgb_basic.py` is now collected as tests rather than executed as a script.
- Migration tests cover empty and populated databases: yes, SQLite only. **PostgreSQL is not tested** (no isolated Postgres instance was run).
- Ruff/Mypy documented accurately: yes.
- Coverage from real measurement: yes (87%).

## Phase B - security and database
Details and operating instructions: `docs/SECURITY_AND_DATABASE_NOTES.md`.
Measured after the review fixes (raw output `.tmp/phaseB_pytest2.txt`): **900 collected, 897 passed, 0 failed, 0 skipped, 3 xfailed (strict, Phase D defects)**; coverage **89%** (8026 statements, 858 missed); Ruff 0 findings; Mypy 0 errors over 183 files. New tests in Phase B: 124 (unit security, unit rate limit, API/auth/ownership/admin/migration).
Coverage of changed modules: `security.py` 100%, `rate_limit.py` 100%, `api/auth.py` 100%, `api/companies.py` 100%, `services/companies.py` 93%, `services/auth.py` 82%, `api/deps.py` 83%.

### Issues from the audit and their status
| Issue | Status | Evidence |
|---|---|---|
| Self-registration as admin | **Fixed.** `UserCreate` has no `role`; `extra="forbid"` rejects it (and `roles`, `is_admin`). Users are always `analyst`. | `test_register_rejects_privilege_fields`, `test_register_creates_analyst_and_hides_password` |
| Secure admin creation | **Added** `scripts/create_admin.py` (`AuthService.create_admin`), password from env or no-echo prompt; refuses existing accounts unless `--promote`. | `test_create_admin_*` (incl. CLI against an isolated migrated SQLite DB) |
| Fallback JWT secret | **Removed.** Missing or <32-char secret raises `SecurityConfigError`; app refuses to start. Secret is a `SecretStr`, read via Settings (the old `os.getenv` ignored `.env`). | `test_missing_jwt_secret_*`, `test_app_refuses_to_start_without_jwt_secret`, `test_secret_is_not_exposed_in_settings_repr` |
| Single-round SHA-256 hashing | **Replaced** with salted scrypt (stdlib; no new dependency). Legacy hashes still verify and are upgraded after a successful login. | `test_legacy_sha256_hash_is_upgraded_on_login`, `test_hash_*` |
| Malformed-token handling | **Fixed.** Non-UUID `sub`, non-numeric/bool `exp`, non-object payload, wrong `alg` previously could raise 500 or be accepted; now 401. | 20+ cases in `test_security.py`, `test_signed_token_with_non_uuid_subject_is_401_not_500` |
| Login rate limiting | **Added** atomic per-(ip,email), per-ip and per-ip registration limits, 429 + `Retry-After`; bounded memory. In-memory only; per-IP limits assume real client addresses (see notes). | `test_repeated_failures_*`, `test_throttle_*`, `test_per_ip_limit_*` |
| Email enumeration | **Reduced**: generic login error, dummy hash for unknown email, no email echo on duplicate registration, case-insensitive matching. **Residual:** registration still reveals that an address exists. | `test_wrong_password_and_unknown_email_are_indistinguishable`, `test_unknown_email_login_still_spends_hash_time` |
| Unscoped company access | **Removed** the footgun: `CompanyService` methods require `owner_id`; `create_company` no longer invents a random owner. Cross-user read/update/delete returns 404; `user_id` cannot be changed via update. | `test_users_cannot_read_modify_or_delete_each_others_companies`, `test_company_cannot_be_reassigned_*` |
| Migration 0002 on populated DB | **Fixed** (Phase A) and rewritten as conditional SQL so it also renders for PostgreSQL offline. | `test_0002_*`; `alembic upgrade base:0002 --sql` and `downgrade 0002:0001 --sql` rendered with a PostgreSQL URL (no connection) |
| Deployment includes migrations | **Done**: `docker-compose.yml` runs `alembic upgrade head` before `uvicorn` and requires `JWT_SECRET_KEY`; `.env.example` lists the new variables (names only). | `docs/SECURITY_AND_DATABASE_NOTES.md` |

### Files changed in Phase B
Modified: `backend/core/config.py`, `backend/app/security.py` (rewritten), `backend/app/main.py`, `backend/app/api/auth.py`, `backend/app/api/deps.py`, `backend/app/schemas/auth.py`, `backend/app/services/auth.py` (rewritten), `backend/app/services/companies.py`, `backend/database/migrations/versions/0002_add_company_user_owner.py`, `backend/tests/conftest.py`, `.env.example`, `docker-compose.yml`.
Created: `backend/app/rate_limit.py`, `scripts/create_admin.py`, `backend/tests/unit/test_security.py`, `backend/tests/integration/test_auth_api.py`, `docs/SECURITY_AND_DATABASE_NOTES.md`.
Untouched: all ML, agent, simulation, risk-engine code.

### Behaviour changes to be aware of
- `JWT_SECRET_KEY` is now mandatory (app startup, `docker compose up`). Existing deployments must set it, and tokens signed with the old built-in secret stop being valid.
- `POST /auth/register` with a `role` field now returns 422 instead of honouring it.
- `save_company(...)`, `CompanyService.*` now require an owner argument.
- Default scrypt cost is ~430 ms per hash/verify on the development machine (measured); tune with `PASSWORD_SCRYPT_LOG_N` if needed.

### Not verified / open
- **PostgreSQL: verified (27/27 checks)** on a throwaway PostgreSQL 18.3 cluster created under `.tmp` (loopback port 55432), after you approved testing on Postgres. Covers empty and populated migrations (up/down/up), the seed CLI, auth, ownership, the role CHECK and ON DELETE CASCADE. Details in `docs/SECURITY_AND_DATABASE_NOTES.md`. The `abr` role on the main server (5432) has no `CREATEDB`, so nothing was created there. Not covered: concurrent registration races and the `docker compose` command.
- Token revocation/logout and refresh tokens do not exist.
- Rate-limit state is per process; behind a proxy the client address needs configuring.
- Swagger's "Authorize" button uses the OAuth2 password flow (form fields) but `/auth/login` takes JSON, so it will not work from the docs UI. Not security-relevant; fix in Phase E.

### Independent review (code-reviewer agent, Sonnet 5.5) and what was done
Verdict was "needs changes"; items 1-5 were required before real traffic. Each finding was checked against the code first.
| # | Finding | Outcome |
|---|---|---|
| 1 | Per-IP bucket becomes global behind Docker NAT / proxy (outage by one attacker) | **Mitigated, not eliminated.** Per-IP defaults raised/optional (`LOGIN_IP_MAX_ATTEMPTS` 100, `0` disables); caveat and proxy guidance documented; compose passes the variables. The right fix is deployment-specific (real client address). |
| 2 | `/register` unthrottled, hash skipped for duplicates (timing + cost) | **Fixed**: per-IP registration limit, hash computed before the duplicate check. The 422-vs-201 status oracle remains (product decision). |
| 3 | Login timing leaked legacy/unusable hashes (~0.0 s vs ~0.4 s) | **Fixed**: every failing verification costs one hash. Test asserts the KDF call count per hash kind (timing itself not benchmarked). |
| 4 | Throttle check not atomic (about 40 parallel guesses vs a limit of 5) | **Fixed**: atomic `acquire` before verification, refund on success. Concurrency tests (64 threads -> exactly `limit` allowed). |
| 5 | Unbounded memory / O(n^2) eviction (57 s for 30k keys) | **Fixed**: bounded LRU with expired-first eviction; 30k keys now well under 5 s (asserted). |
| 6 | Downgrade then re-upgrade loses ownership | **Documented** (inherently lossy; migration docstring + notes). Not fixable without keeping the column. |
| 7 | `create_admin` silently promotes a pre-registered address; no token revocation | **Fixed (promotion)**: refuses unless `--promote`; output says created/promoted. **Open:** no token revocation. |
| 8 | scrypt stored-parameter bounds too loose | **Fixed**: stored log2 N 10-17, r = 8, p <= 4, 32-byte digest; configured log2 N capped at 17. Bounds tested. |
| 9 | Minor: login password length, padded base64, NaN `exp`, recursion, non-ASCII legacy digest, whitespace secret | **Fixed**, each with a test. `lower(email)` index **deferred** (needs a migration). |
| 10 | Compose: `:?` breaks every subcommand; DB port exposed on all interfaces | **Fixed**: empty default plus startup check in the command; DB bound to 127.0.0.1. Compose not executed. |
| tests | `test_expired_token_is_401` could pass via "user not found"; `$10$` hard-coded; bound tests that did not test bounds | **Fixed**; the expiry test now compares a fresh and an expired token for the same real user. |
| scope | `load_company`/`save_company` unscoped | **Noted** for Phase E (see notes doc). |

## Phase C - ML architecture and model selection
Measured at the end of Phase C (raw output `.tmp/phaseC_pytest6.txt`): **986 collected, 983 passed, 0 failed, 0 skipped, 3 xfailed (strict, Phase D defects)**; coverage **90%** (8248 statements, 866 missed); Ruff 0 findings; Mypy 0 errors over 189 files. Detailed supervised results: `docs/ml-engine/model-comparison.md` and `data/processed/uci-bankruptcy/phase_c_model_comparison.json`. Experiment scripts and outputs are in `.tmp/` (`if_length_experiment.*`, `if_dropout_experiment.*`, `sentinel_e2e.*`, `verify_hgb_claims.py`).

### 1. Isolation Forest (production anomaly model) - verified, fixed, one decision pending
- **Feature pipeline:** 14 ratios + CCC + 6 deltas + 6 rolling volatilities = 27 (`ml_engine/features.py:121-130`), enforced by construction (fixed ordered column list); no runtime length assert, covered by tests (`frame.shape == (24, 27)`, empty-frame columns).
- **Fixed (thin data):** the node crashed on empty series (`KeyError`) and on fewer than 8 periods (`ValueError`). It now skips with a recorded `degrade` event when fewer than `MIN_ML_COMPLETE_ROWS = 10` complete rows exist.
  Evidence for the threshold (synthetic monthly data, injected anomaly, recall at the train quantile): ~0.39 at a median of 8 complete rows, ~0.57 at 11, ~0.88 at 17, >= 0.97 at 23+. It is a heuristic; the constant is documented and tunable.
- **Finding - annual data cannot use the model:** rolling volatility needs 8 observations, annual series have 3-10 periods, so at most 3 complete rows. Real filings are mostly annual.
- **Fixed with your approval (sentinel):** periods with EBITDA <= 0 have `debt_to_ebitda` undefined (NaN), and `dropna()` silently removed exactly those distress periods. Measured effect on injected anomalies (synthetic, 24 monthly periods):
  | Anomaly | Injected rows reaching the model (before) | Recall before | Recall after (node, 20 seeds) |
  |---|---|---|---|
  | margin_collapse | 0% | 0.00 | 0.95 |
  | cost_explosion | 70% | 0.68 | 0.97 |
  | receivable_spike | 100% | 0.93 | 0.78 (unchanged by the fix; different seeds) |
  The node now fills `debt_to_ebitda` with the engine's worst-band sentinel 999 only when EBITDA <= 0 **and** debt is known; a ratio missing for lack of inputs is never imputed and is reported as a `partial` event. The 27-feature builder and golden files are untouched. Clean companies flag about 3 periods (expected by construction at rate 4/24).
- **Audit trail:** `ml_anomaly` is now a raw self-auditing node (like the scenario and M5 nodes). It writes only `ml`; it emits `skipped` (degrade), `imputed` (info) and `partial` (degrade) events.
- **`include_ml=False` by default** (`agents/state.py:54`): no written rationale found. ML-enabled runs work on >= 17 monthly periods. Not changed; see Decisions.
- **Persistence:** not justified. The node fits a deterministic (seed 42) model per company on that company's own data, so there is nothing to reuse; `ml_engine/train.py` artifact persistence exists but the node does not use it.
- **Limits of this evidence:** all numbers are on the project's own synthetic generator with one injected anomaly of magnitude 0.6; they say nothing about real-company performance.

### 2. Deterministic risk engine - inventory done, defects found, no changes made
Agent inventory (`backend/risk_engine`, 40 metrics in 7 dimensions, dimensions weighted 1/7 each, metrics averaged within a dimension, no randomness). I executed and **confirmed**:
- **Concentration metrics ignore their data:** the generated company has customer and supplier share lists, yet `hhi`, `cr1`, `cr3` all return 0.0 VALID (the engine passes the whole period dict, not the share list: `engine.py:231-232`). `hhi` is also counted in three dimensions.
- **Spearman formula is wrong** (`sensitivity.py:28`, denominator `n*(n^3-n)` instead of `n*(n^2-1)`): a fully reversed 3-item ranking returns 0.33 instead of -1. Affects the rank-stability score, not the composite.
Reported by the agent, **not independently verified:** silent imputations without a MISSING status (quick-ratio inventory -> 0, DSCR interest/short-term debt -> 0, missing operating cash flow scored "not constrained", empty commodity exposure -> 0 VALID); the graph aggregator calls `evaluate_company` with no market inputs so market/equity/rate metrics are never scored there; Altman public branch unreachable and Merton always UNAVAILABLE; doc/code mismatches (revenue-volatility minimum periods, opex rigidity, beta window); hidden constants (risk-free 0.05, pass-through 0.3, GDP elasticities); `default_weight` unused; configured weights reported for unavailable dimensions.
- **Separation from ML (verified in code by the agent, ownership map checked by me):** the deterministic composite never reads ML output and ML never writes it.
- **Concentration and Spearman bugs: fixed with your approval, see section 2b.** The other agent-reported items above remain unchanged (they alter scoring and need separate approval).

### 2b. Deterministic engine fixes (approved) - concentration wiring and Spearman
**Concentration (`risk_engine/metrics/concentration.py`, `registry.py`).** The engine passed the whole period dict to `calc_hhi/cr1/cr3`; iterating a dict yields keys, so no share was ever read and every concentration metric was 0.0 / VALID (concentration score a constant 18.33, operational a constant 46.67 for all five canonical seeds, `receivables_concentration`/`supplier_concentration` mislabelled `hhi`). New period-level calculators implement the frozen spec (risk-engine.md section 5-7): `receivables_concentration` = HHI of customer shares, `supplier_concentration` = HHI of supplier shares, `hhi`/`cr1`/`cr3` = per-bucket value averaged over the reported customers/suppliers/products/regions buckets. A bucket counts as reported only if it holds at least one valid (finite, non-negative, numeric) share; absent, empty or all-invalid buckets are skipped, and when nothing is reported the metric is `MISSING_INPUT` (no score, dimension drops out, composite renormalises) instead of reading as low risk. The pure list functions are unchanged.
**Spearman (`risk_engine/sensitivity.py`).** Denominator `n(n^3-n)` -> `n(n^2-1)`; fully reversed ranking now returns -1 (was 0.33). Verified against scipy on all permutations of 5 and random larger ones. **No engine output changes** and the value stays 1.0 in practice: the analysis ranks dimension *scores* under *weight* perturbations, and scores do not depend on weights, so the rank-stability score is vacuous (see Decisions).
**`compute_ratios` tool (found by the review):** it computed `hhi/cr1/cr3` from the customers bucket only, so a report could cite two numbers under one metric id. It now uses the engine's calculators (a test asserts tool == engine).
**Registry version 1.0.0 -> 1.1.0** (`risk_engine/contracts.py`), as the repo's golden policy requires (`testing.md` section 4). Two tests that hard-coded "1.0.0" (`test_m1b_deterministic_path`, `test_stress_a`) now use `REGISTRY_VERSION`.
**Golden diffs (reviewed field by field, scripts `.tmp/golden_diff.py`, `.tmp/golden_bump_diff.py`):**
- Composite goldens `seed_1001..1005`: only concentration, credit and operational moved (financial strength, liquidity, market, macro identical). Composite +1.02, +1.03, +2.58, +1.05, +2.59 (seeds 1001-1005); credit moves Moderate -> High and concentration Low -> Moderate in seeds 1003 and 1005. Checked by hand (e.g. seed 1001 concentration = mean(19.03, 20.0, 29.86) = 22.961; credit delta = (19.53 - 15)/4; operational delta = (23.09 - 15)/6). The independent reviewer recomputed all five through the live engine to 1e-9 and confirmed internal consistency (dimension = mean of metric scores, contribution = weight x score, composite = sum).
- Version bump: composite goldens changed only in `registry_version`; stress goldens only in `registry_version` and `result_hash` (the hash includes the version); no numeric change; twin and ML goldens untouched.
**Tests:** `test_risk_concentration_wiring.py` (22 tests) and `test_risk_sensitivity_rank.py` (17); mutation check (old calculators swapped back in at runtime) made all four engine-level wiring tests fail.
**Independent review (code-reviewer agent, Sonnet 5.5):** core fix correct; findings acted on: tool/engine disagreement (fixed), all-invalid bucket diluting the average (fixed, tested), registry-version policy (done), duplicate `__all__` entries (removed), `ruff format` on the changed file (applied), spec wording (clarified below). Not changed by me:
- **Stale Kaggle evaluation results: regenerated with your approval.** `risk_mapping.json` and `risk_reports.json` (financial-statements) and `docs/assets/external-evaluation/financial-statements/risk-dimension-distribution.png` were rebuilt with the corrected engine, using the project's own code path (`load_financial_statements` -> `evaluate_companies` -> `availability_summary` -> `write_json`) on the unchanged raw CSV. They were generated aside first, backed up (`.tmp/kaggle_risk_backup/`; `risk_reports.json` is untracked so that copy is the only one of the old file), diffed, and only then moved into place. Diff: same 12 companies and structure; financial strength, liquidity (unscored), macro and market dimension scores identical; **metrics computable 15 of 38 -> 12 of 40** (the old 38 counted two metrics under the wrong id `hhi`); **credit and concentration now `None` for all 12** (were the constants 15.0 and 18.33, both artifacts of the bug); operational 12.5 -> 10.0 (one computable metric, `single_source_flags`); **composite scores rose by 1.4-8.5 points** (MSFT 20.8 -> 22.2, SHLDQ 34.9 -> 43.3) because they no longer average in two fabricated low-risk dimensions. `docs/external-evaluation/external-financial-dataset-evaluation.md` (banner now a change note, summary, coverage table, composite range, limitations) and README (6 statements) were updated to the new figures; no old count remains except in the change note. Not re-run (unaffected): anomaly detection, SHAP, leakage, provenance. **Also fixed (approved): the cross-dataset figure `risk-dimension-comparison.png`.** It was drawn from a matrix hard-coded in `run_experiment.py` that did not match the engine (financial strength 1.0, liquidity 0.5, macro 0, operational 0, whereas the measured values are 0.67, 0, 0.25 and 0.17). `run_cross_dataset` now derives the matrix from the measured per-metric availability via the new `dimension_computability()` in `external_data/risk_mapping.py` (share of a dimension's registry metrics computable for at least one company, the same rule as `metrics_computable`); it requires `financial_statements["risk_mapping"]` and raises `KeyError` instead of silently inventing numbers (the existing test's input dict was missing it only because the matrix used to be hard-coded; it now supplies it). Bankruptcy stays 0 in every dimension, as documented (anonymised Attr columns, no computable metric). Result: financial strength 0.67 (6/9), market 0.50 (4/8), macro 0.25 (1/4), operational 0.17 (1/6), liquidity/credit/concentration 0. The figure was generated aside, checked visually, then replaced (old copy in `.tmp/kaggle_risk_backup/`, tracked in git). README caption and the evaluation-doc note were updated; the README caption's "15-of-38" (hyphenated, missed by the first search) is now 12-of-40. 8 new tests in `test_external_risk_computability.py`.
- **Spec ambiguity:** risk-engine.md section 5/6 say the customer/supplier HHI metrics are "excluded from Concentration mean (no double counting)" while section 7 averages customers, suppliers, products and regions. Implemented literally (so customer and supplier data feed both places); noted in the spec, owner decision pending.
- Pre-existing, left alone: string shares like `"0.5"` raise in the pure list functions (the new wrappers ignore non-numeric shares).

### 3. Supervised distress model (HGB) - verified, kept as a research/standalone model
*Status note (2026-12-02): the "research/standalone" conclusion of this section is superseded as current direction by decision 15 (the two-model strategy). The measurements, results and dated conclusions below are unchanged historical evidence, and the blockers it lists remain valid.*

Independently re-verified by me (not using the agent's code): 6819 rows, **94** model features (95 minus the constant ` Net Income Flag`), 220 positives (3.23%), 0 duplicates; the single 80/20 split reproduces **AP 0.523770 / ROC-AUC 0.953994** exactly; the saved artifact loads through the existing loader and matches sklearn `predict_proba` with 0 difference on 195 sampled held-out rows; missing features -> `insufficient_features`.
Repeated 5x5 stratified CV (agent-run; means with Nadeau-Bengio 95% CI):
| Model | AP | ROC-AUC | F1 at training-chosen threshold |
|---|---|---|---|
| HGB default | 0.488 [0.418, 0.558] | 0.939 [0.924, 0.954] | 0.481 |
| HGB balanced class weights | 0.491 [0.415, 0.568] | 0.938 | 0.472 |
| RandomForest | 0.424 [0.352, 0.496] | 0.938 | 0.431 |
| LogisticRegression | 0.342 [0.269, 0.415] | 0.886 | 0.421 |
HGB beats logistic regression on AP in 25/25 folds; beats random forest on AP (corrected p = 0.028); ROC-AUC is indistinguishable between HGB and random forest. The single split was optimistic (fold AP 0.386-0.595; 8 of 25 folds reach 0.524). Pooled operating point: precision ~0.42 (about 58% false alerts). Calibration helps Brier/ECE (ECE 0.023 -> 0.010) but not F1.
- **Why it is not wired into the application:** the UCI columns are undocumented and visibly rescaled (only 70 of 94 lie in [0,1]; Current Ratio median 0.0106; 24 columns reach 1e6-1e10), most have no source in `PeriodFinancials`, there is no time or company structure (leakage cannot be excluded), and the only labelled data is this one dataset. Feeding application ratios into it would be meaningless, so it stays "implemented inference module + research artifact", **not** production-integrated.
- **Artifact:** `data/models/hgb_uci/` (model + metadata, 94 whitespace-stripped feature names, threshold 0.041514, fingerprinted); pipeline `backend/external_data/hgb_uci_pipeline.py`, deterministic, 9 tests. It is a joblib pickle: only load trusted local files.
- **Fixed after review:** `HIST_GRADIENT_BOOSTING_N_FEATURES` 95 -> 94 (the old test asserted the wrong value and was corrected); inference results now carry `feature_schema_version`/`model_version` from the artifact in every case (successful results used to omit them); `feature-compatibility.md`, `hgb-inference.md` corrected.

### 4. XGBoost - not evaluated
*Status note (2026-12-02): this Phase C recommendation stands as a dated record. XGBoost is now out of the current implementation scope (decision 15); the reasoning below is unchanged historical evidence.*

Not installed and not referenced in code. Evaluating it needs a package install, which is an approval item. Recommendation: **do not install it**. sklearn's `HistGradientBoostingClassifier` is the same histogram-gradient-boosting family; the comparison CIs are wide (HGB vs random forest is only marginally separable), so an XGBoost run could not be distinguished from HGB on 220 positives, and it would not address the real blockers (input compatibility, labels, validation). Revisit only if a larger, app-compatible labelled dataset exists.

### 5. Recommended ML architecture (nothing here replaces an existing model)
1. **Deterministic risk engine = the authoritative score** (`dimension_scores`, `composite`). Keep. Fix the verified defects (concentration, Spearman) and document the silent imputations once approved.
2. **Isolation Forest = per-company anomaly detection**, monthly series of at least 17 periods (7 warm-up + 10 complete rows). Keep, now crash-free and honest about excluded periods. Not applicable to annual data.
3. **Supervised distress prediction = separate pipeline, not yet available.** HGB stays research. Making it real needs a labelled dataset whose features the application can compute (documented definitions, entity/time-aware validation), then a new artifact trained on those features; sourcing such data (licensing, downloads) needs your approval. *(Status note 2026-12-02: "HGB stays research" is superseded as current direction by decision 15; the blockers named here remain valid and unresolved.)*
4. **Scenario / stress analysis = simulation engine + agent segment (Phase D).**
Outputs stay separate: composite score, anomaly list and (future) predicted probability are different quantities and must not be merged into one number or labelled with the same word.

### Files
Regenerated: `data/processed/kaggle/financial-statements/{risk_mapping,risk_reports}.json`, `docs/assets/external-evaluation/financial-statements/risk-dimension-distribution.png`, `docs/assets/external-evaluation/cross-dataset/risk-dimension-comparison.png`; text updated in `README.md`. Code: `backend/external_data/{risk_mapping,run_experiment}.py`; tests: `test_external_risk_computability.py`, `test_external_kaggle_eval.py`.
Modified: `backend/risk_engine/{metrics/concentration.py,metrics/__init__.py,registry.py,sensitivity.py,contracts.py}`, `backend/agents/tools/{financial,registry}.py`, `backend/tests/golden/{seed,stress_seed}_100{1..5}.json`, `docs/01_architecture/risk-engine.md`, `docs/external-evaluation/external-financial-dataset-evaluation.md` (banner), `backend/agents/nodes/orchestration.py`, `backend/agents/graph.py`, `backend/ml_engine/features.py` (empty input), `backend/ml_engine/models.py` (94), `backend/ml_engine/hist_gradient_boosting.py` (result keys/versions), `backend/tests/unit/test_hgb_inference.py`, `backend/tests/agents/test_hgb_basic.py`, `docs/ml-engine/{feature-compatibility,hgb-inference}.md`.
Created: `backend/tests/agents/test_ml_anomaly_node.py` (29 tests), `backend/external_data/hgb_uci_pipeline.py` + `backend/tests/unit/test_hgb_uci_pipeline.py`, `data/models/hgb_uci/*`, `data/processed/uci-bankruptcy/phase_c_model_comparison.json`, `docs/ml-engine/model-comparison.md`.
Untouched: the simulation engine, database, API, and the engine's other metrics and weights.
Agents used: ml-researcher (supervised work, reported Sonnet 5.5), project-explorer (engine inventory, reported Haiku 5.5, not verifiable). No model settings changed.

## Phase D - LangGraph orchestration (complete, `56f3788`)
Reproduced first on the real graph (`.tmp/phaseD_probe.py`), then fixed. Phase A-C commit `83164e7` is the baseline.

### Fixed
| Defect (reproduced) | Fix | Files |
|---|---|---|
| The numeric verifier failed every real scenario run (8 false mismatches from `MIT-DSCR-002`, `dscr_below_1_2`, version `1.1.0`, and the "12 KPI deltas" / "2 breach(es)" counts), yet the run ended `completed`. | The tokenizer extracts only standalone claims; digits inside identifiers, rule names and dotted versions are ignored. The result pack now includes the delta, breach and mitigation counts the report states. The mismatch text is readable (`number 0.5% not found ...`). | `nodes/numeric_verifier.py` |
| A failed verification was never escalated (`MAX_REGEN_ATTEMPTS` unused, no `status` write). | Any failed or impossible verification (mismatch, no report, empty pack) sets `needs_review`, and `finalize` preserves it. No regeneration loop: the report node is deterministic, so regenerating would reproduce the same text. This is documented in the module; the loop becomes meaningful only with an LLM report. | `nodes/numeric_verifier.py`, `nodes/deterministic.py` |
| `report.result_pack_ref` was `str(id(pack))`, a memory address. | `sha256:` over the canonical JSON of the pack (stable across runs, changes with any value). | `nodes/report.py` |
| The edge after `guardrail_scenario_bounds` read a non-existent `interrupt` key and mapped both outcomes to `stress_engine`, so a bounds `block` was not enforced. | `route_after_bounds`: a `scenario_bounds`/`block` verdict skips `stress_engine` and `mitigation` and goes to `report` (which discloses the missing stress results). | `nodes/scenario.py`, `graph.py` |
| Duplicate `stress_engine -> mitigation` edge; graph docstrings claimed that runs without a scenario still pass through the M5 nodes, and that the interrupt was "not wired". | Duplicate removed. Docstrings and comments now describe the actual routing (a run without a scenario goes gate -> finalize; the interrupt lives inside the translator). | `graph.py` |
| The drawn graph (`get_graph()`) stopped at `supervisor_gate` and showed a false `supervisor_gate -> END` edge, because the gate's `Command` targets were undeclared. The M2 "no fan-out" test passed only because of that truncation. | `destinations=` declared (drawing only; routing unchanged). The topology test now counts only unconditional edges toward fan-out and asserts that the conditional sources are exactly the gate and the bounds router. | `graph.py`, `test_m2_orchestration.py` |
| The checkpointer deserialized state types with no allowlist. LangGraph warns this "will be blocked in a future version", which would break resume. | `MemorySaver` now uses a serializer with an explicit allowlist of the `backend.agents.state` models. Resume verified with `LANGGRAPH_STRICT_MSGPACK=true`. | `graph.py` |

Tests: the 3 strict xfails are now passing tests. New tests cover the tokenizer (ids, versions, units, currency, counts), escalation paths, the stable pack reference, a failed verification ending the run `needs_review`, a bounds block skipping stress and mitigation, the full drawn topology, and `finalize` preserving terminal statuses. Full suite (`.tmp/phaseD1_pytest.txt`): **1013 passed, 0 failed, 0 xfailed; coverage 89%** (8276 statements, 881 missed). Agent tests re-run after the last change: 258 passed. Ruff and Mypy clean.

### Interrupt / resume - resolved with your decisions ("confirm echoes params", "paused outcome + resume fn")
- **Defect (reproduced):** LangGraph re-executes `scenario_translator` from the top on resume, so the model was called again. The committed scenario could differ from the one the human confirmed: in the probe, the paused candidate differed from the committed `ai shock 7`, -35%. The interrupt payload was just the string `"scenario_confirm"`, so the human never saw the candidate. The C3 tests missed it because their fake model always returns the same answer.
- **Fix** (`nodes/scenario.py`, no contract change):
  - The interrupt payload now shows the validated candidate: `{type: "scenario_confirm", params, provenance, mapping_notes, clamped}`.
  - The resume value must be `"cancel"` / `{"decision": "cancel"}`, or `{"decision": "confirm", "params": <the params shown>, "mapping_notes"?: [...]}`. A bare `"confirm"` is rejected (`ValueError`) because it doesn't say which scenario was confirmed.
  - The confirmed params are revalidated deterministically (`validate_params` + engine `confirm`) and committed with provenance `ai`.
  - The audit trail records `scenario_confirm`/`confirmed`, noting when the confirmed params differ from the translated candidate. Out-of-bounds confirmed params give `scenario_confirm`/`block` and commit nothing.
  - **Resume behaviour (corrected 2026-12-03):** the translator reuses the candidate it presented, so the model is not called again on resume. As first delivered it was re-called, and a failure there dropped the confirmed scenario; see "Confirmed-scenario resume fix (2026-12-03)" at the end of this document.
- **Runner** (`runner.py`):
  - `run_graph_compact` no longer crashes on a paused run. It returns `status="awaiting_confirmation"` (a runner-only outcome; `RiskState` statuses are unchanged), `pending_confirmation` holding the payload, and the in-flight state (`running`, no scenario).
  - New `resume_graph_compact(graph, ids, config, decision)` resumes on the same thread. It raises `RUN_STATE_INVALID` when no confirmation is pending (before, a resume on such a thread started an empty run). Other interrupts are refused, also with `RUN_STATE_INVALID`.
- **Tests:** new `test_scenario_confirm_resume.py` (24 tests) uses a model whose translation changes on every call. It covers:
  - the shown scenario is committed (since 2026-12-03 the model is verifiably called only once);
  - echoed notes, cancel, out-of-bounds confirm blocked, bare confirm rejected, provider down on resume (since 2026-12-03 the scenario is kept);
  - resume with nothing pending, or after completion, raises;
  - parser accept/reject cases, payload shape;
  - checkpointer allowlist and the paused state's round-trip.

  The C3 tests in `test_m4_scenario.py` were moved to the new contract: the payload is asserted field by field and confirm echoes the shown params.

### Phase D status after the interrupt fix (`.tmp/phaseD2_*.txt`)
**1037 passed, 0 failed, 0 xfailed; coverage 90%** (8336 statements, 867 missed). `ruff check backend scripts` clean; Mypy clean over 190 files. Nothing committed yet.

Against the Phase D acceptance criteria:
- **Normal run works:** yes. No scenario goes gate -> finalize.
- **Scenario runs work end to end:** yes, for params, for text with confirm or cancel, and for a bounds block.
- **M5 is genuinely exercised:** yes, with real graph runs asserting node order, channels, verification and escalation.
- **Numeric outputs are verified:** yes. Real runs pass, and mismatches give `needs_review`.
- **No unexplained routing:** yes. The full topology is drawn and asserted.
- **Existing functionality intact:** yes (full suite).

Not done in Phase D (candidates for later):
- `agents.md` (frozen) still draws the interrupt after the bounds node, while the code pauses inside the translator. The difference is recorded here rather than by editing the frozen document.
- No API endpoint uses `resume_graph_compact` yet (Phase E).

## Phase E - FastAPI backend (core workflow; committed and pushed, `ee613b4`)
Your decisions:
- **Scope:** core workflow first.
- **Storage:** a run snapshot plus the key tables.
- **Execution:** in-process background tasks.
- **Companies:** minimal alignment.

Everything was inspected before building: the API had 9 routes (health, auth, company CRUD) and only an `analyses` skeleton table for runs.

### E1 - contract alignment and data ingestion
- **One error envelope for every error** (`backend/app/errors.py`), with the api.md §1 code -> HTTP status table, covering `AppError`, `HTTPException` (headers such as `WWW-Authenticate` kept), request validation, and unexpected errors (500 `INTERNAL_ERROR` with a correlation id; the exception is logged, never returned).
  - Before, 404s and 422s came back as `{detail}`.
  - Validation errors no longer echo the submitted `input`, which for `/auth/register` could include the password.
  - 405 maps to `NOT_FOUND` (no documented code).
- **Company list** returns `{total, items}` with `limit` (1-200, default 50) and `offset`. This is a breaking change from the bare list; the Postman collection only covers auth, so it needed no update.
- **Data ingestion.**
  - A `synthetic` company created with a `generator_config` gets its periods generated (deterministic per seed) and stored through `save_company` (validation and coverage gate) in one transaction. Its sector and currency must match the company's.
  - `POST /companies/{id}/financials` appends `manual` periods through the new `storage.append_periods`. The combined dataset must pass validation and the coverage gate before anything is written. Duplicate `(period_end, source)` is rejected; low coverage gives 409 `DATA_COVERAGE_LOW`.
  - `generator_config` is accepted only for `synthetic` companies.
  - Once periods exist, `sector`, `currency`, `data_origin` and `generator_config` can no longer change (422), because they describe the stored data.
- **Company responses** add `period_count` and `coverage_report` (the api.md shape).
- **Delete:** deleting a company now deletes its analyses and their runs, events and scenarios first. `analyses.company_id` has no `ON DELETE CASCADE`, so on PostgreSQL the delete would otherwise fail.

### E2 - analyses, results, scenario confirmation
- **Migration `0003`** adds `scenarios`, `agent_runs` (holding the validated final `RiskState` JSON), `guardrail_events` and `audit_log`, using the frozen names and columns. Child FKs use `ON DELETE CASCADE`; the downgrade drops only these four tables. **Deviation:** `guardrail_events.action` has no CHECK, because the graph's actions (`executed`, `denied`, `confirmed`, ...) are wider than the frozen `allow|clamp|degrade|block|human_review` list; they are stored unchanged.
- **Runner** (`backend/app/services/analyses.py`):
  - `POST /companies/{id}/analyses` validates the request and returns 202 `pending`; the Phase D graph then runs as a FastAPI background task: `pending -> running -> completed|failed|needs_review`.
  - `params` and `preset` scenarios are validated before the run (out of bounds gives 422 `SCENARIO_OUT_OF_BOUNDS`) and stored as `validated` scenarios.
  - A `text` scenario pauses: the translated candidate is stored as an `awaiting_confirmation` scenario, the analysis stays `running` with `pending_scenario_id`, and the compiled graph is kept in an in-process registry.
  - `/scenarios/{id}/confirm` revalidates the stored (shown) params and resumes with exactly those params; `/cancel` resumes without a scenario.
  - Graph crashes end the analysis as `failed` with `INTERNAL_ERROR` and a correlation id (details are not leaked). A company with no periods gets 409 `DATA_COVERAGE_LOW` up front.
  - At startup, `pending`/`running` analyses left by a previous process are marked `failed` with `RUN_STATE_INVALID` (frozen: no cross-restart resume). The design is single-process only.
- **Endpoints:**
  - `GET /analyses/{id}` (status, composite score, severity, versions, error, `pending_scenario_id`);
  - `/risks` (dimension and metric scores, composite with weights used, contributions and sensitivity; severity from the engine's `get_severity_label`);
  - `/anomalies` (Isolation Forest findings when `include_ml`);
  - `/mitigations` (`verified_numbers` = the numeric verification result);
  - `/report` (report, verification and stress summary; 404 for runs without a scenario, which produce no report);
  - `/trace` (node steps and guardrail events);
  - `POST /analyses/{id}/cancel` (while `pending` or awaiting confirmation);
  - `GET /companies/{id}/analyses`;
  - `GET /scenarios/presets`, `POST /scenarios/{id}/confirm|cancel`.
- **Ownership:** another user's company, analysis or scenario is reported as 404.
- **Audit:** `analysis.create`/`cancel`, `scenario.confirm`/`cancel`, `weights.create`/`version`.

### E3 - weights and audit
- `GET/POST /weights` and `PUT /weights/{id}`.
  - Weights must cover exactly the 7 dimensions, each 0..1, summing to 1 (±1e-6).
  - `PUT` writes a new version row and keeps the old one for past analyses.
  - Visibility: a user sees their own sets plus shared defaults; only the creator or an admin may version a set.
- **Weights in analyses:** custom weights are now applied. `weights_id` was previously never used by the graph; the aggregator now passes `custom_weights` to the engine and labels them `weights:<id>`. Analyses can use only weights the user can see (another user's set gives 404).
- `GET /audit`: admins see all entries; analysts see only their own. Filtered by `object_type`/`object_id`, paginated.

### Deviations from the frozen api.md (justified, documented here)
| Item | Frozen | Implemented | Why |
|---|---|---|---|
| Company create body | `{origin, generator}` / `{origin, financials}` | existing flat body + `generator_config`; manual periods via `POST /companies/{id}/financials` | your decision: keep the M8 endpoint, add ingestion |
| Company `PUT`/`DELETE` | not in api.md | kept (pre-existing) | existing functionality |
| Added endpoints | none | `GET /companies/{id}/analyses`, `/analyses/{id}/anomalies`, `/analyses/{id}/report`, `POST /companies/{id}/financials` | needed for the listed workflows (listing runs, ML results, reports, manual ingestion); api.md has no equivalent |
| Scenario and stress history (Stage 4A) | none | `GET /analyses/{id}/scenarios` and `GET /analyses/{id}/stress-tests` (read-only, newest first, `limit`/`offset`) | the website kept this history in browser storage because the API could not list it; the rows already existed (`scenarios`, `stress_comparisons`), so no migration; the list also exposes a paused run's translated parameters for review before confirmation |
| `pending_scenario_id` on analysis status | none | added | tells a client which scenario to confirm (api.md's `POST /analyses/{id}/scenarios` flow is deferred) |
| Analysis cancel | while pending or running (cooperative) | while pending or awaiting confirmation; 409 otherwise | the graph has no cooperative-cancel hook; runs finish in seconds |
| `/trace` `llm_calls` | per-call records | **RESOLVED in M8 P1 step 6**: per-call records from `llm_calls`, plus additive `seq` and `status` | — |
| `/trace` steps | agent, summaries, tool calls, latency | **RESOLVED in M8 P1 step 6**: from `agent_steps`, plus additive `error`; `tool_calls` is always `[]` | no tools are wired into the graph's nodes yet, so there is nothing to record |
| `/trace` `usage` (step 6) | not in api.md | additive object: step and call counts, failed counts, `calls_without_usage`, token sums over calls that reported usage, LLM latency, `instrumented` | per-run usage summary (FR9); token totals never include estimates |
| `llm_calls.status`, `llm_calls.error_type` (step 6) | not in database.md | added | a failed provider request is recorded as a call (`error`, exception class name only) |
| `agent_steps`/`llm_calls` `(agent_run_id, seq)` (step 6) | INDEX | UNIQUE index | a step or call is written exactly once; a resumed run continues the sequence |
| `llm_calls.cost_estimate` (step 6) | NUMERIC(10,6) | always NULL | no pricing source is configured; a cost is never invented |
| `/explanations` counterfactual and narrative layers (step 7) | four layers (master spec §22) | always listed, `payload.status: unavailable` with a reason; never stored | deferred by the approved M8 P1 scope; the spec's degraded modes already describe narrative layers as unavailable |
| `/explanations` payload fields (step 7) | `payload: {...}` (shape not fixed) | every payload has `status` and `generator_version`; layer contents documented under M8 P1 step 7 | api.md leaves the payload open |
| `/explanations` SHAP layer detail (step 7) | TreeSHAP with a permutation-importance cross-check | the run's stored attributions only; a caveat states that the explainer kind, feature values and cross-check are not recorded | the frozen `ml` state keeps only feature and attribution; recomputing would need a second model fit |
| Mitigation `confidence` | database.md `mitigations.confidence`: low/medium/high | float 0..1 (api.md fixes no type) | the engine's library scores; the `mitigations` table is deferred |
| `band_source` | named in api.md, never defined | `anchors` (frozen band anchors) or `edge_case` (frozen edge-case score) | the engine's two scoring paths |
| `/risks.detail_available` | not in api.md | added (boolean) | marks the fallback explicitly: when false, metric `value`/`band_source` are null and `factors`/`per_weight` are empty because they are unknown, not absent |
| `/risks` `sensitivity.score_range` | api.md shape has only `per_weight`; risk-engine.md §1 / spec §434 require the composite range | added | required by the frozen method; always available from the run |
| **Dimension-rank stability: RESOLVED by D1 (M8 P1 step 1)** | risk-engine.md §1 and spec §434/RQ4 require it; the api.md `/risks` shape has no field for it | contribution-based method, four separate measures, reported as the additive `composite.sensitivity.rank_stability` object; registry version 1.2.0 | the score-based measure was always 1.0; see "M8 P1 step 1" below |
| `/risks` `per_weight` entries and `score_range` under D1 | `per_weight: [{dimension, minus20, plus20}]`; no rule for zero or concentrated weights | zero-weight dimensions have no entry; a direction that cannot be renormalized is `null` (a dimension with neither direction has no entry); `score_range` covers only evaluated scenarios | D1 excludes non-renormalizable scenarios instead of scoring them with stale weights; see "API-visible effects of D1" in M8 P1 step 1 |

**Deferred (agreed scope):**
- SSE `/events`;
- `/metrics` (needs the `prometheus_client` dependency);
- `POST /analyses/{id}/scenarios`, `/scenarios/{id}/simulate`, `/stress-tests`, `/simulations`; **later:** `POST /analyses/{id}/scenarios` implemented in M8 P1 step 4 and `/stress-tests` in step 5; `/scenarios/{id}/simulate` and `/simulations` remain deferred;
- `/explanations` (SHAP layers) - **implemented in M8 P1 step 7** (deterministic and SHAP layers);
- `edgar-import`;
- the normalized result tables (`risk_assessments`, `risk_factors`, `mitigations`, `simulation_runs`, `stress_comparisons`) - derivable later from `agent_runs.final_state`. **Later:** `risk_assessments`/`risk_factors` were added in the P0 follow-up (migration 0003) and `simulation_runs`/`stress_comparisons` in M8 P1 step 2 (migration 0004); `mitigations` remains deferred.

The supervised HGB model gets no endpoint: it is research-only and not validated on application data (Phase C). *(Status note 2026-12-02: still true today, no endpoint exists. As a standing direction "research-only" is superseded by decision 15, and any supervised endpoint needs specification and `api.md` change control first.)*

### Verification
- **Tests:** full suite (`.tmp/phaseE1_pytest.txt`) **1091 passed, 0 failed; coverage 90%** (9195 statements, 906 missed). New app code is covered at 92-100%. Ruff (`backend scripts`) and Mypy (200 files) are clean.
- **New tests (54):**
  - `test_api_companies_data.py` (17): envelope, pagination, synthetic and manual ingestion, coverage gate, ownership;
  - `test_api_analyses.py` (25): plain, ML, params, preset and text+confirm/cancel runs; results; trace; validation; crash handling; ownership; restart recovery; audit; cascade delete;
  - `test_api_weights_audit.py` (8);
  - `test_api_openapi.py` (4): the exact operation list, bearer auth on every protected route, and every 4xx/5xx documented as the envelope (FastAPI's unused `{detail}` validation schema is gone).
- **PostgreSQL 18.3** (throwaway cluster under `.tmp`, loopback port 55432, fresh scratch database dropped afterwards; `.tmp/pg_phaseE_check.py` -> **11/11**):
  - migration to head;
  - synthetic ingestion;
  - plain run with ML;
  - params scenario with a verified report;
  - text scenario pause, then confirm;
  - persisted runs, events, scenarios and audit rows;
  - FK-safe company delete;
  - `0003` downgrade/upgrade.

  Offline DDL for 0003 (`.tmp/pg_offline_0003.sql`) uses JSONB, BIGSERIAL and the cascades.

### P0 contract gaps closed after the M1-M8 audit (`docs/audits/M1-M8_PHASE_E_AUDIT.md`)
- **`/risks` now matches api.md.**
  - Metrics carry `{formula_id, value, score, band_source}` (+ `contribution`).
  - The composite sensitivity is `{per_weight: [{dimension, minus20, plus20}]}`: the composite with that dimension's weight at -20% / +20%. The vacuous rank-stability value is no longer exposed.
  - `factors` lists every scored metric, riskiest first (dimension, factor, formula_id, value, score, severity, explanation).
- **Persistence:** these come from two frozen database.md tables added to the still-unreleased migration `0003`: `risk_assessments` (per dimension; metric details and weight sensitivity in `metric_scores`) and `risk_factors`.
  - They are written when a run finishes, by re-evaluating the deterministic engine on the same input.
  - Written only when the stored dataset still matches `input_snapshot.dataset_sha256` **and** the re-evaluation reproduces the run's composite exactly; otherwise nothing is written (logged), and `/risks` falls back to the run state (`value`/`band_source` null, no factors, empty `per_weight`). Both paths are tested.
- **`GET /companies/{id}`** now returns the stored `periods` list (period metadata, oldest first) as api.md specifies, alongside `period_count` and `coverage_report`.
- **Audit (FR9):** every mutating action now writes an `audit_log` row: `user.register`, `company.create` / `update` / `delete`, `company.financials.add`, plus the existing analysis, scenario and weights actions. Payloads hold no personal data or financial values. Rejected requests write nothing. `record_audit` moved to `backend/app/services/audit.py`.
- **Remaining recorded deviations:** see the table above (trace steps, mitigation confidence type, `band_source` definition).

### P0 verification follow-up (F1-F6, after a read-only review)
- **F1 (blocking bug fixed).** Saving a finished run ran outside the error handling. A failure while saving left the analysis `running` forever: no error, `/risks` and `cancel` both answered 409 (reproduced). Now:
  - the risk-detail writer builds every row before writing anything, and any exception there is logged and simply leaves the detail unstored (`detail_available: false`), without affecting the run's result;
  - any other failure while saving marks the analysis `failed` with `INTERNAL_ERROR` and a correlation id (no internals leaked).
- **F2.** `input_snapshot.dataset_sha256` used to be hashed when the request arrived, but the background run loads the data later. If data was appended in between, the snapshot described data the run never used. The snapshot is now replaced at run start with the dataset actually handed to the graph; a different request-time hash is kept as `requested_dataset_sha256`.
- **F3.** `/risks.detail_available` makes the fallback explicit (see the deviation table).
- **F4.** Before storing detail, the re-evaluation must match the run exactly (tolerance 1e-9) on the composite, the set of scored dimensions and every dimension score, and in each dimension the set of scored metrics and every metric score. Before, only the composite was compared.
- **F5.** New tests for every safeguard path:
  - composite mismatch, a single-metric mismatch with an equal composite, and a crash in the re-evaluation (each: nothing stored, run still `completed`, explicit fallback);
  - weights missing at save time;
  - a save failure (analysis ends `failed`, not stuck);
  - data appended between the request and the run start (the snapshot records the real input, keeps the requested hash, and the detail matches).
- **F6.** Rank stability is recorded above as an explicit **DEFERRED** deviation (decision #1 open); the required composite `score_range` is now reported.
- **Verification:**
  - `test_api_p0_contract.py` has 22 tests (it includes a unit test that drives every consistency check of the writer).
  - Full suite (`.tmp/phaseE_f2_pytest.txt`): **1113 passed, 0 failed; coverage 90%** (9378 statements, 908 missed); `services/analyses.py` 93%.
  - Ruff and Mypy (202 files) are clean.
  - PostgreSQL re-check **12/12** (`.tmp/pg_phaseE_f_check.out`).
- **Tests:** new `test_api_p0_contract.py` (10); the E3 audit test was updated for the registration row. Full suite (`.tmp/phaseE_p0_pytest.txt`): **1101 passed, 0 failed; coverage 90%** (9333 statements, 913 missed). Ruff and Mypy (202 files) clean. PostgreSQL re-check **12/12** (`.tmp/pg_phaseE_p0_check.out`, includes the `/risks` detail and FK-safe delete of the new tables).

## M8 P1 (complete, `029109f` to `3e56a0e`)
Approved plan: D1 rank stability; D2 scope (essential: stress tests, breach-policy CRUD,
scenarios on existing analyses, deterministic and SHAP explanations, agent-step and LLM-call
instrumentation, full Postman coverage). Deferred: standalone simulations, SSE (FR10 stays an
outstanding Must requirement), `/metrics`, EDGAR import, counterfactual and narrative
explanations, stress dimension deltas. *(Status after the 2026-12-01 decisions: SSE and `/metrics` approved for Stage 3, not implemented; simulations and EDGAR import formally deferred.)* Single-worker, in-process execution is kept (no queue).

### Step 1 - D1 rank stability (committed, `029109f`)
- **Method** (`backend/risk_engine/sensitivity.py`): each available dimension with weight > 0
  is perturbed x1.2 and x0.8, one at a time, other weights renormalized; non-renormalizable
  scenarios are excluded and counted (the old code silently kept stale weights). Rankings use
  weighted contributions. Ties are scale-relative (|a-b| <= 1e-9 x max(|a|,|b|)), grouped
  deterministically, with average ranks.
- **Four independent measures** (never combined): mean and minimum Spearman correlation,
  top-driver consistency (same top tie group), severity-band consistency. Each is `null` when
  undefined; all four are `null` with fewer than two available dimensions.
- **Storage:** the frozen state keeps sensitivity as `dict[str, float]`; an undefined measure is
  an omitted key; `scenarios_evaluated`/`scenarios_excluded` are always present and mark the
  new method.
- **API:** additive `composite.sensitivity.rank_stability` on `/risks` (method, perturbation,
  counts, the four measures, `top_drivers_baseline`, caveats); `null` for runs stored before D1.
- **API-visible effects of D1 on existing `/risks` fields** (response shapes unchanged; these
  follow from the approved method, not from a methodology change):
  - **Zero-weight dimensions are not perturbed** (x1.2 or x0.8 of zero changes nothing), so they
    have no `per_weight` entry. Before D1 they had one whose two values equalled the baseline.
    Unavailable dimensions had no entry before either.
  - **A direction that cannot be renormalized is `null`** in `per_weight` (`minus20` or
    `plus20`) and is counted in `scenarios_excluded`. This happens with concentrated custom
    weights: `+20%` when the dimension's weight is at least 5/6 (it would reach 100%), and both
    directions when every other weight is zero; a dimension with both directions excluded has
    no entry.
  - **`score_range` can differ from the old value for such weights.** It now spans only the
    baseline and the evaluated scenarios. Before D1 a non-renormalizable scenario was still
    scored: the other weights were left unchanged, so the weights passed to the composite no
    longer summed to 1, and the composite then rescaled them across the available dimensions.
    That score entered the range. For weights where every scenario renormalizes, including the
    default weights, `score_range` is unchanged.
- **Registry version 1.1.0 -> 1.2.0.** Spec conflict found and resolved by your decision:
  testing.md §4 (frozen) requires a registry/twin version bump for any golden change, while
  risk-engine.md ties the bump to formula/band changes; D1 changes neither, but regenerates
  goldens, so the golden policy was applied. Runs stored earlier keep 1.1.0.
- **Goldens regenerated and reviewed** (entry in `docs/development-log.md`): seed goldens change
  only in the sensitivity block and `registry_version`; stress goldens only in
  `registry_version` and their `result_hash` (the hash covers the versions). No score,
  contribution or stress value changed.
- **Verification:** 1130 passed, 0 failed; coverage 90%; Ruff and Mypy clean. New
  `test_sensitivity_d1.py` (14 tests: SciPy agreement on 200 tie cases, scale invariance,
  null/exclusion/zero-weight cases, a band flip at composite 49.8, real companies vary) and
  three `/risks` tests.

### Step 2 - migration 0004 (committed, `029109f`)
`backend/database/migrations/versions/0004_stress_policies.py`, models in `backend/database/models.py`.
- **New tables:**
  - `breach_policies`: user-owned, versioned through `previous_id` (a plain version chain, no
    FK), soft delete through `deleted_at` (**extension**, not in database.md).
  - `simulation_runs`: database.md columns plus `created_at`.
  - `stress_comparisons`: database.md columns plus the documented extensions
    (`breach_policy_id`, `policy_snapshot`, `below_bridge`, `interaction_residual`,
    `dimension_deltas_note`, `scenario_name`, `dataset_sha256`, `versions`, `result_hash`,
    `created_by`, `created_at`).
- **Existing tables:**
  - `scenarios.origin` (`run`/`standalone`, NOT NULL, default `run`, CHECK; existing rows ->
    `run`);
  - `created_at` added to `agent_runs`, `guardrail_events`, `risk_assessments` and
    `risk_factors` (closes the database.md §1 gap found in Phase E). Existing rows are
    backfilled from the parent's real timestamps (`started_at`; the parent run's
    `started_at`; the analysis's `finished_at`, else `created_at`), with `CURRENT_TIMESTAMP`
    only when none exists. Then NOT NULL with `DEFAULT CURRENT_TIMESTAMP`; the ORM also sets
    it. SQLite uses batch mode (table copy); PostgreSQL uses ALTER COLUMN.
- **Foreign keys** (each indexed):
  - `breach_policies.created_by` -> users CASCADE;
  - `simulation_runs.analysis_id`/`scenario_id` CASCADE;
  - `stress_comparisons.analysis_id`/`scenario_id`/`created_by` CASCADE;
  - `baseline_run_id`/`stressed_run_id` **NO ACTION** (checked at statement end, so an
    analysis cascade removes the comparison and both runs together);
  - `breach_policy_id` SET NULL.
- **Company deletion of the new tables: completed in step 5.** `delete_company_analyses`
  explicitly removes `stress_comparisons`, then `simulation_runs`, before scenarios (SQLite
  here does not enforce FKs; PostgreSQL also cascades). Tested in step 5 on SQLite and live
  PostgreSQL.
- **Verification:**
  - SQLite migration tests (6, three new): backfill values, the fallback, NOT NULL plus the
    server default, the origin CHECK, data kept through downgrade and re-upgrade, every new
    FK indexed with the expected delete rule.
  - Offline PostgreSQL DDL: `.tmp/pg_offline_0004.sql`.
  - Live PostgreSQL 18.3: **16/16** (`.tmp/pg_m8_0004_check.out`), including NO ACTION
    blocking a lone run delete, SET NULL keeping the history row, and the one-statement
    analysis cascade.
  - Full suite: 1133 passed, 0 failed; coverage 90%; Ruff and Mypy clean.

### Step 3 - breach-policy API (committed, `029109f`)
Files: `backend/app/{api,schemas,services}/breach_policies.py`; router registered in
`backend/app/main.py`. **Extension:** api.md and database.md have no breach-policy contract.
- **Endpoints:**
  - `GET /api/v1/breach-policies` (current versions, `{total, items}`, limit/offset);
  - `POST` (201);
  - `GET /{id}` (any non-deleted version the user owns, so history can be read);
  - `PUT /{id}` (201: writes a new version row with `previous_id`; old rows are never edited);
  - `DELETE /{id}` (204: soft delete of the latest version).
- **Rules:**
  - user-owned: another user's or a deleted policy gives 404;
  - only the latest version can be versioned or deleted, otherwise 409 `RUN_STATE_INVALID`
    (no branching chains);
  - deleting the latest version removes the whole policy: an older version never becomes
    "latest" again;
  - stored threshold values are never rewritten.
- **Validation:**
  - `name` 1-120 characters, not blank;
  - `runway_months` 0-36, `dscr` and `interest_coverage` 0-10 (inclusive), each finite;
  - booleans rejected;
  - at least one threshold set;
  - unknown fields rejected (cash buffer, funding gap and the current-ratio proxy are not
    configurable).

  `resolved` shows the thresholds the engine would apply, with the frozen simulation.md §5
  defaults (6 months, 1.2, 1.5) for null fields.
- **Audit:** `breach_policy.create`, `breach_policy.version`, `breach_policy.delete`; rejected
  requests write nothing.
- **Bug found and fixed:** API timestamps were not consistently ISO-8601 UTC (api.md §1). On
  SQLite a row serialized with `+00:00` right after creation and without an offset when read
  back (PostgreSQL was unaffected). New `backend/app/timestamps.py` (`iso_utc`) is now used by
  every timestamp the API returns (companies, analyses, weights, audit, breach policies).
  Regression test in `test_api_companies_data.py`.
- **Verification:**
  - `test_api_breach_policies.py` (21 tests): defaults in `resolved`, 10 invalid bodies, non-finite
    values, inclusive bounds, versioning and history, latest-only versioning and deletion, soft
    delete without resurrecting older versions, ownership, pagination, audit trail;
  - the OpenAPI operation list includes the 5 new operations;
  - full suite **1155 passed, 0 failed; coverage 91%**; Ruff and Mypy clean.

### Step 4 - scenarios on an existing analysis; safe confirm/cancel (committed, `029109f`)
- **`POST /api/v1/analyses/{id}/scenarios`** (api.md shapes; `text` or `params` only, so `preset`
  is not accepted):
  - `params`: validated now; 201 `{scenario_id, validated_params, clamped}`.
  - `text`: translated with the graph's own bounded retries, through the new
    `agents.nodes.scenario.translate_text`, but **without a graph or interrupt**; stored
    `awaiting_confirmation`; 201 `{scenario_id, translated_params, mapping_notes, status}`.
  - Allowed only for `completed`/`needs_review` analyses (409 otherwise).
  - Stored with `origin = 'standalone'`. **Nothing is re-run:** the analysis row, its run
    snapshot, guardrail events, risk rows and run scenarios are byte-identical before and after
    (tested).
  - **api.md ambiguity X10 resolved as planned:** "params ... (runs per FD-3)" is read as
    "validated directly, no confirmation"; a stress test is a separate request (step 5).
- **Errors:**
  - text with no LLM configured: 409 with a clear message;
  - translation unavailable (provider down, or malformed output after retries): 409;
  - translation rejected by the engine: 422 with the engine's own code (e.g.
    `SCENARIO_OUT_OF_BOUNDS`, now carried as a structured field instead of inside a message);
  - out-of-bounds params: 422, no row written.

  There is no 503 in the frozen error table, so "unavailable" uses 409; this is recorded here.
- **Confirm/cancel for both origins:**
  - A standalone scenario is validated or cancelled in place and **resumes nothing**.
  - A run-origin scenario resumes its paused run as before.
  - Status changes are now **one conditional UPDATE**
    (`... WHERE id = :id AND status = 'awaiting_confirmation'`); a request that matches no row
    gets 409 and writes no audit row. **This fixes a Phase E race:** the old code checked the
    status, then wrote, so two concurrent confirms could both pass.
  - The runner tags its pause scenario `origin = 'run'`.
  - Analysis cancel only cancels the run's own pending scenario (also a conditional UPDATE),
    never standalone ones.
- **Audit:** `scenario.create` (with mode); `scenario.confirm`/`cancel` now record the origin.
- **Verification:**
  - `test_api_scenarios_standalone.py` (15 tests): shapes; the analysis left untouched for
    params and for text + confirm; cancel; no-LLM; rejected translation; mode validation; no row
    on rejection; only finished analyses; ownership;
  - a **stale request** that read the scenario before another request confirmed it loses at
    the UPDATE (409, no second audit row);
  - a repeated run-origin confirm gives 200 then 409, a late cancel 409, exactly one resume;
  - analysis cancel leaves standalone scenarios alone.

  Full suite **1170 passed, 0 failed; coverage 91%**; Ruff and Mypy clean.

### Step 5 - stress-test API (committed, `029109f`)
Files: `backend/app/{api,schemas,services}/stress_tests.py`; routes registered in `main.py`;
`delete_company_analyses` extended.
- **Endpoints:**
  - `POST /api/v1/analyses/{id}/stress-tests` with `{scenario_id, breach_policy_id?}`
    returns **200** with the full result (approved deviation X2: synchronous, so not
    `202 {stress_test_id}`; `breach_policy_id` is extension X3);
  - `GET /api/v1/stress-tests/{id}` returns the same object.
- **One engine:** the API calls `simulation.stress.run_stress`; nothing is recomputed
  elsewhere. The stored scenario params are revalidated through the engine (and confirmed for
  AI scenarios), which also yields the provenance hash. For the same scenario, the breaches
  match the in-graph stress run (tested).
- **Guards** (all before any write):
  - analysis owned and `completed`/`needs_review`;
  - scenario of this analysis (otherwise 404) and `validated`
    (`awaiting_confirmation` gives 409 `SCENARIO_PENDING_CONFIRM`; cancelled gives 409);
  - policy is the user's latest version (another user's gives 404, a superseded one 409);
  - **the stored company data still hashes to the analysis's input snapshot** (otherwise 409).
- **Persistence:** one transaction writes exactly two `simulation_runs` (baseline:
  `is_baseline`, no scenario; stressed: the scenario) and one `stress_comparisons` row that owns
  them.
  - Runs store all engine months, the summary, and the rest of the run in
    `params_snapshot.run_meta`.
  - The comparison stores the full KPI comparison, breaches, waterfall, below-EBITDA bridge,
    residual, the dimension-delta note, a **copy of the applied thresholds**, the dataset
    hash, and in `versions` the engine versions, validated-params hash and engine notes.
  - The response is rebuilt from these three rows only; the engine's `StressTestResult` can be
    rebuilt exactly and its `result_hash` recomputed (tested on SQLite and PostgreSQL).
- **Outputs (simulation.md §5):**
  - monthly trajectories for both runs (revenue, gross profit, EBITDA, EBIT, net income, cash,
    debt, receivables, inventory, payables, DSCR, interest coverage, runway; ratios `null` when
    undefined);
  - KPI comparison at trough and end, breaches with status, waterfall and bridge;
  - `dimension_deltas: null` plus the engine note (deferred D-6-7); the current-ratio proxy
    rule is reported `unevaluable`.
- **Defect fixed in passing** (`agents/nodes/stress_engine.py`): the graph's stress node did
  `float(month.dscr.value)` (also for interest coverage and runway). An undefined ratio has
  `value = None`, which would crash the graph with `TypeError`. It now keeps `None`.
- **Audit:** `stress_test.create`.
- **Verification:**
  - `test_api_stress_tests.py` (13 tests): every §5 output; waterfall closes within 0.5%;
    GET equals POST; rebuild plus hash; an independent `run_stress` reproduces the hash; same
    inputs give the same hash; agreement with the graph run; policies move breached months in
    the expected direction and their thresholds reach the engine; versioning or deleting a
    policy leaves a stored result unchanged; pending and cancelled scenarios; scenario of
    another analysis; changed company data; ownership; audit; company deletion.
  - Note from testing: under the -10% revenue shock the stressed DSCR is negative (EBITDA goes
    below zero), so even a 0.01 threshold still breaches; policies change **which months**
    breach.
  - Live PostgreSQL **9/9** (`.tmp/pg_m8_s5_check.out`).
  - Full suite **1183 passed, 0 failed; coverage 91%**; Ruff and Mypy clean.
- **Review follow-up (before the steps 1-5 commit):**
  - removed the unused `StressTestService.list_for_analysis` (no route uses it; api.md has no
    list endpoint);
  - new tests:
    - a confirmed AI scenario is stress-tested through the engine's confirm step, and its hash
      reproduces;
    - an unfinished analysis (`running`, `failed`) gives 409 with nothing written;
    - an unknown or malformed stress-test id gives 404;
    - a text scenario whose LLM provider fails gives 409 with no row written
      (`test_api_scenarios_standalone.py`);
    - the graph stress node keeps undefined ratios as `null` (`test_m5_stress.py`; fails
      against the old `float(value)` code);
  - D1's API-visible effects documented under step 1 and in the deviation table;
  - full suite **1190 passed, 0 failed; coverage 91%**; `services/stress_tests.py` 100%;
    Ruff and Mypy clean (213 files).

### Step 6 - migration 0005 and run instrumentation (committed, `e31c3a9`)
Files: `backend/observability/run_trace.py` (new); migration `0005_instrumentation.py`;
`models.py` (`AgentStep`, `LLMCall`, `Explanation`); `agents/llm.py` (usage-aware adapter);
`agents/graph.py` (optional `recorder`); `agents/nodes/scenario.py` (one line, below);
`services/analyses.py` (runner, `save_trace`, `build_trace`, company deletion);
`api/analyses.py` and `schemas/analyses.py` (`/trace`).
- **Migration 0005** adds only new tables; existing tables and rows are untouched, and the
  downgrade drops just the three tables:
  - `agent_steps` and `llm_calls`: database.md §4 columns plus `created_at`; BIGINT identity
    ids; run FK `ON DELETE CASCADE`; `(agent_run_id, seq)` UNIQUE; `status` CHECKs;
  - `explanations`: database.md §3 columns plus `created_at`; analysis FK cascades; `layer`
    CHECK; index `(analysis_id, layer)`. Persistence foundation only (API in step 7).
  - `delete_company_analyses` deletes rows from all three explicitly (SQLite does not
    enforce FKs).
- **Per-run collector** (`RunRecorder`): `AnalysisRunner.start` creates one recorder, one
  instrumented chat model and one compiled graph per run and keeps the recorder with the paused
  run. Nothing is global, thread-local or shared, so concurrent runs cannot mix records
  (tested with two runs forced to interleave).
- **Steps:** with a recorder, every orchestration node is wrapped; each execution is one step
  (`ok`, `error` with exception type and error code only, or `interrupted` at the
  `scenario_confirm` pause). Summaries hold names and counts only (state status, number of
  events, keys written, routing target, LLM calls in the step), never values. Without a
  recorder the graph is unchanged.
- **LLM calls:** the OpenAI-compatible adapter gained `complete_with_usage`, which reads
  `usage.prompt_tokens`/`completion_tokens` and keeps only non-negative integers (otherwise
  `None`). `InstrumentedChatModel` records provider, model, purpose (the calling node), SHA-256
  hashes of the prompt and the response, tokens, latency and `ok`/`error` (exception class name
  only); provider errors are re-raised unchanged. Prompts, responses, scenario text, keys and
  endpoints are never stored (tested by scanning every stored row and the `/trace` body).
  `scenario.py` now names the model class through `model_label`, so scenario provenance still
  records the real model class, not the wrapper.
- **Counters:** after each node, the run's totals (`llm_calls`, `retries` = further attempts
  inside one node execution, `tokens_in`/`tokens_out` over calls that reported usage) are
  written to `counters`; `replans` and `tool_calls` are kept. Previously only `replans` was ever
  set. The final state is otherwise identical with and without instrumentation (tested).
- **Pause/resume:** at each save point (pause, end, failure) only records not yet saved are
  inserted, in the same transaction as the run's state. The recorder lives in `_PausedRun`, so
  sequences continue after confirmation: rows saved at the pause are never rewritten, and the
  translator appears twice (`interrupted`, then `ok`) because LangGraph re-executes it on
  resume, which really calls the model again (both calls recorded).
- **Failure path:** a crashing node is recorded as an `error` step before the exception
  propagates. `_fail` commits the analysis failure first and saves the partial trace second
  (best effort), so a trace write can never leave a run `running` (tested by making the trace
  write fail).
- **`/trace`** reads the stored rows behind the same ownership check (another user's analysis,
  an unknown or a malformed id: 404; no token: 401). Additive fields: step `error`, call `seq`
  and `status`, and `usage`. Runs stored before 0005 fall back to steps derived from their
  lifecycle events (`usage.instrumented: false`).
- **Not recorded / limitations:**
  - standalone text-scenario translations (`POST /analyses/{id}/scenarios`) are not recorded:
    they belong to no `agent_run`;
  - `cost_estimate` is always NULL (no pricing source);
  - `tool_calls` is always `[]`: no tools are wired into the graph's nodes;
  - token budgets (`RUN_BUDGET_TOKENS`) are not enforced (out of scope);
  - a process restart still loses a paused run, but its trace up to the pause is already saved.
- **Verification:**
  - new tests: `test_run_trace.py` (unit: usage parsing, adapter, recorder, wrappers, no prompt
    or key stored), `test_instrumented_graph.py` (steps match node executions, counters,
    unchanged behaviour, pause/resume, concurrency, crash), `test_api_trace.py` (persisted
    trace, missing usage, no LLM, provider errors, pause/resume continuity, crash, trace-write
    failure, privacy scan with the real adapter, ownership, legacy runs, company deletion),
    and three 0005 tests in `test_migrations.py` (data kept, downgrade, constraints, FK
    indexes and cascades);
  - live PostgreSQL **10/10** (`.tmp/pg_m8_s6_check.out`; offline DDL in
    `.tmp/pg_offline_0005.sql`);
  - full suite **1245 passed, 0 failed; coverage 91%** (10239 statements, 899 missed);
    `observability/run_trace.py` 98%, `agents/graph.py` 100%; Ruff and Mypy clean
    (218 files).

### Step 7 - explanations (committed, `9d77759`)
Files: `backend/app/services/explanations.py`, `backend/app/schemas/explanations.py`,
`backend/app/api/explanations.py` (new); router registered in `main.py`; the runner's final
save calls `write_explanations`. No schema change: migration 0005's `explanations` table is
used as is.
- **Endpoint:** `GET /api/v1/analyses/{id}/explanations` returns
  `{layers: [{layer, payload, caveats}]}` (api.md), always the four layers in the frozen
  order (master spec §22): `deterministic`, `shap`, `counterfactual`, `narrative`. Every
  payload has `status` (`available`/`unavailable`, with a `reason`) and `generator_version`.
- **Guards:** owner only (another user's, unknown or malformed id: 404; no token: 401). The
  analysis must be `completed` or `needs_review`; otherwise 409 `RUN_STATE_INVALID` with the
  status (stricter than `/risks`, which also serves a paused run's interim state). No LLM call,
  no write.
- **L1 `deterministic`** (from the run's stored `composite` and `dimension_scores`, plus the
  stored `risk_assessments` detail): composite score and severity, registry and weights
  versions; per dimension the score, configured weight, effective weight (contribution /
  score), contribution, share of the composite and every metric's contribution to the
  dimension and to the composite (dimension contribution x metric share; exact because the
  aggregation is additive); missing dimensions; an additivity check (residual 0 within 1e-9,
  tested). Metric values, units, statuses and band sources come only from the stored detail;
  when it was not stored they are `null` with a caveat. Caveat: contributions describe the
  scoring model, not the business cause.
- **L2 `shap`** (from the run's stored `ml` findings): per flagged period the score and the
  ranked drivers (feature, attribution, direction from the sign, as in `ml_engine.explain`).
  Caveats: the engine's causality and anomaly disclaimers, a note that the run does not record
  the explainer kind, feature values or a permutation cross-check, and the ML node's
  imputation/partial notes. `unavailable` with a reason when ML was not requested or the ML
  node skipped (its own reason); `available` with zero anomalies when nothing was flagged.
- **L3/L4:** listed as `unavailable` (deferred in M8 P1), never stored.
- **Persistence:** the two implemented layers are written once, in the transaction that
  saves the run's terminal status (`completed`/`needs_review`), after the risk detail. A
  build failure writes nothing, is logged and never affects the run. A paused run writes
  nothing until it finishes. `GET` never writes: an analysis without stored layers (finished
  before step 7, or whose build failed) gets them derived on read from the same stored state,
  with a caveat saying so. Company deletion removes the rows (step 6).
- **Verification:**
  - `test_explanations.py` (12 unit tests: exact decomposition of a real run, custom weights,
    missing and zero-score dimensions, stored detail attached not recomputed, no composite;
    SHAP from stored and real ML findings, not requested, skipped, nothing flagged; deferred
    layers);
  - `test_api_explanations.py` (13 API tests: stored at run end and served unchanged,
    agreement with `/risks` and `/anomalies`, no ML, repeated reads write nothing, text
    scenario after confirmation, missing risk detail, legacy derive-on-read, build failure,
    `needs_review`, pending/paused/failed 409, ownership, company deletion);
  - `test_api_openapi.py` operation list updated;
  - live PostgreSQL **8/8** (`.tmp/pg_m8_s7_check.out`);
  - full suite **1270 passed, 0 failed; coverage 91%** (10376 statements, 899 missed); the
    three new modules 100%; Ruff and Mypy clean (223 files).

### Step 8 - Postman and HTTP integration tests (committed, `028b38b`)
Files (11; no API, business-logic, schema or migration change):
- modified: `docs/postman/AI_Business_Risk_M8.postman_collection.json` and
  `docs/postman/AI_Business_Risk_M8.postman_environment.json` (rewritten; they held 2 untested
  auth requests with a placeholder password), `README.md` (§12.4 and §13.1 now describe the
  implemented API), this document;
- new: `docs/postman/README.md` (guide; the held-back `POSTMAN_TESTING_GUIDE.md` is untouched),
  `scripts/build_postman_collection.py`, `scripts/run_postman.ps1`,
  `scripts/fake_llm_server.py`, `backend/tests/integration/test_postman_collection.py`,
  `backend/tests/unit/test_fake_llm_server.py`,
  `backend/tests/unit/test_run_postman_safeguards.py`.
- **Collection:** 14 ordered folders, 115 requests, 281 assertions, covering all 35 registered
  operations (checked against the app's OpenAPI by a test): setup and auth, companies, weights,
  analyses (202 then polling), pause/confirm/cancel, risk results, breach policies, scenarios,
  stress tests, trace, explanations, audit, cleanup. It registers throw-away users with
  generated credentials, passes ids through environment variables, never stores tokens,
  passwords or database ids, and deletes its data at the end. Key invariants asserted over
  HTTP: composite = sum of contributions; waterfall closes within 0.5%; GET stress test equals
  POST; deterministic explanation layer equals `/risks` (residual < 1e-9); SHAP layer equals
  `/anomalies`; trace usage equals the listed calls; the translator is `interrupted` then `ok`
  across a confirmation; ownership (404), missing/invalid token (401), unfinished state (409),
  validation (422).
- **Builder:** the JSON is generated, so it is reproducible; a test fails if the committed files
  differ from the builder, if an operation is not exercised, if a request has no assertion, or
  if a JWT, credential or non-zero UUID appears.
- **Runner** (`scripts/run_postman.ps1`, Windows PowerShell):
  - **Port check first:** before creating any run folder, database or process it checks that
    127.0.0.1:8765 (API) and 127.0.0.1:8766 (fake LLM) are free; if either is in use it aborts
    with an error naming the port and the owning PID, and starts, stops or changes nothing.
  - **Database isolation:** scratch SQLite under `.tmp\postman_run\` or a scratch database on the
    throwaway PostgreSQL cluster (127.0.0.1:55432); any other URL is refused and port 5432 is
    never used. It migrates with the scratch URL passed to Alembic explicitly.
  - **Own-process verification:** it starts the fake LLM and uvicorn on 127.0.0.1 with a random
    JWT secret, fails at once if either exits during startup, and after the health check
    verifies that the exact processes it started are alive and are the only listeners on their
    ports (checked against each started process and its child, because the venv `python.exe`
    is a launcher). A healthy HTTP answer alone is not accepted.
  - **Newman** 6.2.1 via `npx` (npm cache in `.tmp`; no `package.json`, no project dependency).
  - **Report redaction:** after the run, generated passwords, JWTs/access tokens and
    `Authorization` values are replaced by `[REDACTED]` in `newman.json`, including inside the
    saved response bodies, and the file is re-checked (the run fails if anything remains); test
    names, assertions, status codes and statistics are kept. Newman's run itself is unchanged.
  - **Cleanup:** it stops only the processes it started and drops the PostgreSQL scratch
    database.
  - Dot-sourcing the script only defines its functions; the safeguard tests use this.
- **TEST-ONLY fake LLM** (`scripts/fake_llm_server.py`): standard library, loopback only,
  fixed answers per prompt kind (scenario candidate revenue -12%), deterministic `usage`
  (characters / 4), no request logging; wired through the existing `ollama` setting, so
  `/trace` shows provider `ollama`/model `llama3.1` for its calls. Documented as never for use
  outside local tests; no application code references it.
- **Results** (final runs, with all safeguards):
  - Newman on SQLite: 133 requests executed (115 + polling repeats, which vary with machine
    load), **281/281 assertions passed**, 0 failed; ports verified free and owned; report
    redacted (`.tmp/newman_sqlite.out`);
  - Newman on PostgreSQL 18.3: 134 requests, **281/281 passed**, 0 failed; ports verified free
    and owned; report redacted; no scratch database left; cluster stopped afterwards
    (`.tmp/newman_postgres.out`);
  - an independent check of both saved reports found no JWT, no unredacted token, password or
    `Authorization` value (including decoded response bodies), with all 281 assertions, the 115
    request names and the statistics kept;
  - new pytest tests: 4 collection checks, 4 fake-LLM tests (including a round trip through
    the production adapter), 8 runner-safeguard tests (Windows only, skipped elsewhere: free
    and occupied ports, port 5432 refused, the real runner aborting on an occupied port without
    creating anything, own listener accepted, exited process and foreign listener rejected,
    redaction of a representative report);
  - two defects found and fixed during validation:
    - the fake server answered an unknown path before reading the request body, which on
      Windows resets the connection (the client saw `ReadError` instead of 404; it failed once
      in the full suite). It now reads the body first;
    - the first runner did not check its ports, so it could have tested a server it had not
      started; the port check and own-process verification above close this;
  - full suite **1286 passed, 0 failed; coverage 91%** (10376 statements, 899 missed); Ruff
    and Mypy clean (226 files).
- **Limitations:**
  - `failed`/`needs_review` analyses and crashing runs cannot be produced over HTTP on demand
    (covered by pytest); a successful manual financials upload is not exercised (validation
    is);
  - not implemented and therefore not in the collection: SSE, `/metrics`, simulations, EDGAR
    import, L3/L4 explanations, a stress-test list and a report-by-id endpoint;
  - the runner is Windows PowerShell only;
  - the four reports from runs made before redaction existed
    (`.tmp/postman_run/20261201_195058_sqlite`, `..._200236_postgres`, `..._200922_sqlite`,
    `..._201001_postgres`) still contain those runs' throwaway credentials. `.tmp/` is
    git-ignored, each run's JWT secret was random and never saved, and the databases were
    scratch databases; they were left untouched.

### Step 9 - documentation and final audit (committed, `3e56a0e`)
Files: `README.md` (targeted corrections), this document, and the new
`docs/audits/M8_P1_FINAL_AUDIT.md`. No code, test, schema, migration, frozen-specification,
phase-report, earlier-audit or development-log change.
- **Final audit** (`docs/audits/M8_P1_FINAL_AUDIT.md`): M8 P1 steps 1-9 with evidence; M1-M8
  status; the eight-phase roadmap; the A-H plan (kept as three separate structures); API
  coverage; test and database evidence; deployment and CI limits; deferred work and open
  decisions. Evidence is labelled [code], [run], [log] (machine-local `.tmp/`, not
  version-controlled) or [record].
- **Measured during this step (2026-12-01):**
  - api.md coverage, computed from the frozen document and the registered OpenAPI operations:
    **21 of 26** api.md operations implemented, **14** extensions, **35** registered. Not
    implemented: SSE `/analyses/{id}/events`, `/metrics`, `/scenarios/{id}/simulate`,
    `/simulations/{id}`, `/companies/{id}/edgar-import`. (The read-only Step 9 inspection had
    estimated 21/25 by omitting `GET /metrics`, which is outside `/api/v1`.)
  - full suite **1286 passed, 0 failed; coverage 91%** (re-run during this step); `ruff check
    backend scripts` clean; Mypy clean (226 files);
  - `ruff format --check backend scripts` (ruff 0.16.8, check only): **not clean, 69 files would
    be reformatted** (168 already formatted). Nothing was reformatted; README section 11.2 had
    recorded 11 files on 2026-10-11;
  - database: 21 ORM tables (plus `alembic_version`), migration chain `0001` -> `0005`;
    PostgreSQL 18.3 verified locally on the throwaway cluster (machine-local logs); the compose
    file's PostgreSQL 16 is unverified (no Docker on this machine); no CI (`.github/` absent);
  - XGBoost is not installed; HGB is used only by the offline pipeline
    (`backend/external_data/hgb_uci_pipeline.py`); `backend/agents/tools/` is not imported by any
    production module; no run-budget enforcement, guardrail 11 or provider retry exists.
- **README corrections:** badges; sections 1.4-1.8 and the section 2 table (orchestration, domain
  API, ML integration, database and end-to-end rows); section 3.3 heading; the Phase 9 entry in
  section 4; the model-status table in section 5; sections 10.1-10.2; section 11.2 test figures;
  section 13.2; limitations in section 14; milestones in section 15; the index in section 16.
  Spec phase numbers (0-14) are kept and cross-referenced to execution phases D/E and M8 P1, not
  renamed.

## Approved decisions after the post-M8 P1 reassessment (2026-12-01)
Approved by you after the project-wide M1-M8 reassessment. These record **approved scope, not
completed work**: nothing below is implemented unless its status says so. The four planning
structures stay separate (M1-M8 milestones, the A-H plan, the original eight-phase roadmap, the
README spec phases 0-14); each decision lists what it affects.

| # | Decision | Status | Affects |
|---|---|---|---|
| 1 | **D3 tool wiring - minimal.** Wire the five implemented tools to the agents the frozen permission matrix assigns them (table below), and add only the three tools the operational and macro specialists need: `compute_efficiency_metrics`, `get_operations_profile`, `get_macro_series`. Document the remaining tools as unimplemented; do not wire all 15. Runtime data dependency below. | Approved - not yet implemented (Stage 2) | M2, M3; eight-phase 3; spec Phase 9 |
| 2 | **Narrative.** Deterministic templates stay the authoritative source of every number in mitigations and the report. Add an optional short LLM summary that must pass the existing numeric verifier (regeneration, then `needs_review`). Without an LLM the template is the final output. | Approved - not yet implemented (Stage 2) | M5; eight-phase 3; spec Phase 9 |
| 3 | **Guardrails 11 and 13** (master spec section 24). Guardrail 11 at the spec's thresholds: human review when the composite is > 85, at least 3 guardrail events, coverage < 70%, or agents disagree on a dimension's direction. Guardrail 13: see "Guardrail 13 scope" below. No thresholds invented or changed. | Approved - not yet implemented (Stage 2); guardrail 13 cost ceiling unresolved | M4; eight-phase 3; spec Phase 9 |
| 4 | **SSE (FR10, Must).** Simple in-process Server-Sent Events: an event buffer per run, replay with `Last-Event-ID` from stored event rows, single worker; the restart limitation documented. Replay dependency below. | Approved - not yet implemented (Stage 3) | M8; eight-phase 5; A-H E/F; spec Phase 10 |
| 5 | **Optional APIs.** `/metrics` with `prometheus_client`: **in scope** (the dependency is added only when Stage 3 is approved). Standalone simulations: **formally deferred**. EDGAR import (FR12, Should): **formally deferred**. Multi-scenario matrix (FR14, Could): **formally deferred**. Deferred means not cancelled; the requirement priorities are unchanged. | `/metrics` in scope - not yet implemented (Stage 3); three items formally deferred | M8; eight-phase 5; spec Phases 10, 12 |
| 6 | **PARTLY SUPERSEDED 2026-12-02 by decision 15** *(original text kept for the record).* **M7 closed as a documented research outcome.** HGB stays offline research/benchmark work: the 94 UCI 572 features cannot be mapped to the application's 27 features (`docs/ml-engine/feature-compatibility.md`), and the Kaggle datasets have no labels. XGBoost is not installed. Supervised prediction is not integrated and is not claimed. | Partly superseded (decision 15): the "M7 closed" and "HGB stays offline" parts; "XGBoost is not installed" still applies, now as out of scope | M7; eight-phase 4; A-H C |
| 7 | **REAFFIRMED 2026-12-02 (decision 15)** *(original text kept for the record).* **`include_ml` stays opt-in** (default `False`), with the baseline caveat shown (PR-AUC 0.5250 vs 0.8304 for the rule baseline on the pinned fixture). No default or scoring change. | Reaffirmed: the default stays `False`; any change needs a separate decision after integration and acceptance testing (decision 15); caveat display not yet implemented | M6, M7; eight-phase 4 |
| 8 | **Frontend: React + Vite + TypeScript**, seven MVP views: companies; analysis progress; risks; explanations; scenario lab; stress testing; trace/audit. | Approved - not yet implemented (Stage 4) | A-H F; eight-phase 6; spec Phase 11 |
| 9 | **Runtime: Docker Desktop** for the local demo. Compose is verified only after you confirm installation; cloud hosting optional. | User action required (install); pending verification (Stage 7) | A-H H; eight-phase 8; spec Phases 12-14 |
| 10 | **CI: GitHub Actions** running pytest, Ruff and Mypy. The 69-file formatting change is its own format-only commit. | Approved - not yet implemented (Stage 1) | M6; A-H G; eight-phase 7; NFR7 |
| 11 | **Live LLM:** one GLM key for a recorded smoke test. You add the key to the local `.env` yourself; it is never requested in chat, printed, logged, committed or included in reports. | User action required (key); pending verification (Stage 2) | M2, M6; NFR9 |
| 12 | **Single-worker execution** kept for the initial demo; limitations documented, especially that a paused run is lost on process restart. | Approved - documentation only | M8; eight-phase 5 and 8 |
| 13 | **Existing blockers kept as they are:** engine imputations documented only (no score change, no registry bump); current Concentration interpretation retained; migration 0002 design retained; the throwaway PostgreSQL cluster (`.tmp/pg_throwaway_data`) preserved until the end of the project. | Approved - documentation only | M1-M8 engine scope; A-H B, C |
| 14 | **Evaluation:** measure B1, B2 and B3 (B3 with an automatically measured hallucination metric); B4 only if time permits. | Approved - not yet implemented (Stage 6) | M6; spec Phase 13 |
| 15 | **Two-model ML strategy (added 2026-12-02).** Two models only: **Isolation Forest** (unsupervised, existing) and **HistGradientBoosting** (supervised, to be prepared for eventual integration). Each reports separate findings to the assessment; the deterministic engine stays authoritative. **XGBoost is out of the current implementation scope.** `include_ml` stays `False`. Details, superseded wording, verified facts and unresolved issues in "Revision 2026-12-02" below. | Approved strategy - not implemented; no model is production-ready; HGB's training dataset, label and feature schema are unresolved (a gate, not a decision) | M7 (reopened for HGB), M6, M8; eight-phase 4; A-H C; spec Phase 5 and 13 |

**Tool ownership (frozen permission matrix, `backend/agents/tools/registry.py`)**

| Tool | Agent | Status |
|---|---|---|
| `get_financials` | financial specialist | implemented, not wired |
| `compute_ratios` | financial specialist | implemented, not wired |
| `compute_altman_z` | financial specialist | implemented, not wired |
| `get_run_status` | supervisor | implemented, not wired |
| `list_presets` | scenario translator | implemented, not wired |
| `compute_efficiency_metrics` | operational specialist | approved addition, not implemented |
| `get_operations_profile` | operational specialist | approved addition, not implemented |
| `get_macro_series` | macro specialist | approved addition, not implemented |

**Runtime data dependency (decision 1).** Macro and market series exist in the repository only as
test fixtures (`backend/tests/fixtures/fred_series.csv`, `stooq.csv`, `world_bank.json`). At runtime
these tools read from the `macro_cache` and `market_cache` tables, which must be populated before
`get_macro_series` (and any market tool) can return meaningful results. Test fixtures are not
sufficient for the demo runtime. How the caches are populated offline, and runtime verification,
are to be inspected and planned in Stage 2; nothing here is implemented.

**Guardrail 13 scope (decision 3)**
1. *Approved controls:* a 200,000-token run budget and the run timeout from the existing
   `RUN_TIMEOUT_SECONDS` setting (600 s default), stopping with a structured error.
2. *Unresolved gap:* the specification also requires a cost ceiling. No pricing source exists
   (`llm_calls.cost_estimate` is always NULL), so no monetary threshold or pricing calculation is
   approved or assumed. Guardrail 13 will not be called fully implemented while this gap remains.
3. *Future work:* implement and test the two approved controls in Stage 2; resolving the cost
   ceiling needs a separate decision (a pricing source and a threshold).

**SSE replay dependency (decision 4).** Today agent steps and guardrail events are persisted only
when a run pauses, completes or fails. Reliable replay with `Last-Event-ID` needs these events
persisted while the run is progressing; implementing that persistence is a Stage 3 requirement.
SSE and its replay are not implemented.

**Implementation stages (each needs its own explicit approval)**

| Stage | Scope |
|---|---|
| 0 | Decision recording and baseline (this section) |
| 1 | GitHub Actions CI and the separate format-only commit (decision 10) |
| 2 | Agent completion: tool wiring (decision 1), the verified narrative summary (decision 2) and guardrails 11 and 13 (decision 3); the live smoke test needs decision 11's key |
| 3 | SSE, including event persistence during a run (decision 4), and `/metrics` (decision 5) |
| 4 | Frontend MVP (decision 8) |
| 5 | Integration and acceptance: acceptance matrix, end-to-end tests, NFR4 |
| 6 | B1, B2 and B3 evaluation (decision 14) |
| 7 | Docker Compose demo, deployment and final documentation (needs decision 9's installation) |

Approving this record authorises none of Stages 1-7, and approving one stage does not authorise the
next. Installing Docker Desktop and configuring the GLM key remain your actions.

## Revision 2026-12-02 - two-model ML strategy (Isolation Forest + HGB)
After the 2026-12-01 record you decided to simplify the ML strategy to **two models only**. This
replaces an earlier 2026-12-02 wording ("Option A": benchmark HGB against XGBoost and select a
winner), which was never committed and is withdrawn. The revision is **approved strategy, not
implemented work**. It authorises no stage, no dataset download, no package installation, no model
training and no code or artifact change. Nothing has passed production acceptance. The section above
("Approved decisions ...") is kept as written except that its rows 6 and 7 are marked (partly superseded, reaffirmed) and a
new row 15 is added.

**Decision 15 - target ML architecture**
1. **Two models only.** **Isolation Forest (IF)**, unsupervised, and **HistGradientBoosting (HGB)**,
   supervised.
2. **Architecture.** Business financial and operational data feeds two independent models: IF
   identifies unusual patterns and anomalies; HGB estimates a business-risk outcome by supervised
   learning. Each provides its own findings to the AI Business Risk assessment. Outputs are **not
   averaged and not blended**, and neither replaces the composite score: the **deterministic risk
   engine stays authoritative**, and model findings are presented separately, alongside the
   deterministic calculations, explanations, scenarios and existing safeguards.
3. **Isolation Forest** is retained by your decision; its implementation and research are kept. Its
   evaluation and integration are to be inspected and improved where necessary (a held-out
   evaluation is missing; see "Unresolved"). The original specification's condition (retained only
   if it beats the rule baseline) is not removed or overridden: it is to be addressed through WP-3,
   the proposed held-out evaluation, which is not yet approved or run. No production-performance
   claim is made.
4. **HGB** is retained as the supervised risk-prediction model and is to be prepared for eventual
   production integration. It is **not production-ready** until the dataset, label, feature schema,
   training, evaluation and integration requirements below are resolved and accepted.
5. **XGBoost is out of the current implementation scope:** not installed, not benchmarked, not
   integrated, no further implementation time. Existing mentions and research files are preserved
   and no history is rewritten. Revisiting it needs a new decision.
6. **`include_ml` stays `False`** (decision 7). Any change needs a separate decision after
   integration and acceptance testing. Neither model has passed production acceptance.
7. **Fallback preserved:** when a model artifact is missing or invalid the pipeline reports
   `unavailable` / `insufficient_features` with no fabricated value, as it does today.
8. **Specification change control** (section 13, D4, FR4, section 18; `api.md`; the agent state
   contract) is required before production integration of HGB.

**Superseded, revised and reaffirmed wording**

| Earlier wording | Status | Replacement |
|---|---|---|
| "Option A": benchmark HGB and XGBoost, select the winner (first 2026-12-02 draft, never committed) | **Withdrawn** | Decision 15: two models; XGBoost out of scope; no winner selection. |
| Decision 6: M7 closed as a research outcome; HGB stays offline; XGBoost not installed; supervised prediction not integrated | **Partly superseded** | "M7 closed" and "HGB stays offline research" are superseded: HGB is retained for eventual integration. Still true today and still stated: HGB is not integrated, no supervised prediction is claimed, XGBoost is not installed (now because it is out of scope). The decision-6 evidence (94 UCI features vs 27 application features; unlabelled Kaggle files) is not withdrawn; it is the set of blockers below. |
| Decision 7: `include_ml` stays opt-in (default `False`) with the baseline caveat | **Reaffirmed** | Unchanged: default `False`; any change is a separate decision after integration and acceptance testing. The caveat stays: IF PR-AUC 0.5250 vs 0.8304 for the rule baseline on the pinned synthetic fixture (an anomaly metric, unrelated to HGB's UCI average precision 0.5238). |
| Blocker 6 (XGBoost: do not install) | **Reaffirmed in effect** | XGBoost is out of scope; not installed. |
| Blocker 7 (supervised model direction) | **Superseded** | The direction is chosen (HGB); the labelled, application-compatible dataset is not. |
| `docs/ml-engine/*`, the audits, and this document's Phase C sections 3-5 and Phase E note: "HGB research-only; do not wire" | **Superseded as current direction by decision 15; kept as historical evidence** | Findings, results and dated conclusions are unchanged. Historical status notes were added only in this document (Phase C sections 3-5 and the Phase E note); the README index entries for `model-comparison.md` and `hgb-inference.md` also received their own separate status annotations. `docs/ml-engine/*`, the audits and `data/models/hgb_uci/README.md` are not edited here and are listed under "Unresolved" for a separate decision. |
| Decision 14 (B1, B2, B3 evaluation) | **Unchanged**; one question opened | B2 ("standalone ML") is defined in the specification as Isolation Forest. Whether HGB takes part in B2 or B3 is not decided. |

**Facts verified from repository evidence (2026-12-02)**

| Item | Verified fact | Evidence |
|---|---|---|
| UCI 572 file | 6,819 rows x 96 columns; 220 positives (3.2263%); 94 usable features after dropping the constant ` Net Income Flag`; 0 missing cells; 0 duplicate rows; 70 of 94 features inside [0, 1] and 24 with maximum above 1e6; no company-identifier or date column; the zip holds only `data.csv`; SHA-256 `67bf2e7c...fa14d8` | Recomputed from `data/raw/uci/data.csv`; agrees with `benchmark_results.json` and `phase_c_model_comparison.json`. The raw file is git-ignored. |
| UCI 572 licence | CC BY 4.0 (DOI 10.24432/C5004D), read from the UCI page on 2026-10-10 | `docs/external-evaluation/ground-truth-feasibility.md`; not re-verified now (no network use) |
| Recorded HGB experiments (two protocols, never combined) | Single stratified 80/20 split, seed 42 (train 5,455 rows / 176 positives; test 1,364 / 44): HGB AP 0.5238, ROC-AUC 0.9540. Repeated stratified 5x5 CV (25 folds): HGB default AP 0.4876, ROC-AUC 0.9392, F1 0.4809. Context models: random forest 0.4955 / 0.9528 (single split) and 0.4239 (CV AP); logistic regression 0.319 / 0.9171 and 0.342. **These results do not establish production readiness.** | `data/processed/uci-bankruptcy/benchmark_results.json`; `data/processed/uci-bankruptcy/phase_c_model_comparison.json`; `docs/ml-engine/model-comparison.md` |
| XGBoost | Never evaluated: no result exists. Not installed (import fails) and not in `pyproject.toml`. Mentioned in research text, in one code comment (`backend/external_data/uci_benchmark.py`), and in the recorded Phase C evidence: the `not_evaluated` note in `data/processed/uci-bankruptcy/phase_c_model_comparison.json`, the script `docs/evidence/phases-a-c/supervised-cv/aggregate.py` that writes it, and that script's `phase_c_out.json` output. The tracked copy of that output is `docs/evidence/phases-a-c/supervised-cv/phase_c_out.json`; the script itself writes `.tmp/phase_c/phase_c_out.json`, a git-ignored scratch path. The tracked copy differs from the data JSON in one unrelated note string, and the `not_evaluated` note is identical in both. All are preserved unchanged; XGBoost is out of the current scope. | `.venv`; `pyproject.toml`; the files named; `docs/ml-engine/model-comparison.md` |
| HGB artifact and callers | `data/models/hgb_uci/`: metadata tracked, `.joblib` git-ignored; 94 feature names; schema `uci572-94-v1`; threshold 0.041514; seed 42. The inference module exists, but only the research pipeline and tests reference it: no graph node, API route or agent uses it. | `hist_gradient_boosting_metadata.json`; reference search over `backend/` |
| HGB 95 vs 94 and schema-version mismatch (investigated; no change made) | **Code:** `HIST_GRADIENT_BOOSTING_N_FEATURES = 94` (95 is the raw column count including the constant column; corrected in Phase C; a test asserts 94). Inference results take `feature_schema_version` and `model_version` from the artifact metadata (`uci572-94-v1`, `1.0.0`). The literal `"1.0.0"` appears only when no artifact metadata exists (an `unavailable` result), and that string equals the 27-feature Phase 5 schema constant, so such a result can mislabel its schema (low severity). `ModelMetadata.feature_schema_version` also defaults to that Phase 5 value if omitted. Inference checks feature names, not the schema version. **Documentation:** `docs/ml-engine/hgb-inference.md` still says 95 features (section 1) and schema `1.0.0` (sections 4.2 and 5) while its own section 3 says 94: stale text, not a code defect. | `backend/ml_engine/models.py`; `hist_gradient_boosting.py`; `contracts.py`; `docs/ml-engine/hgb-inference.md` |
| Application schema | 27 features (14 ratios, cash conversion cycle, 6 deltas, 6 rolling volatilities); rolling features need 8 observations | `backend/ml_engine/features.py`; `docs/ml-engine/feature-compatibility.md` |
| Schema compatibility | The 94-feature UCI schema and the 27-feature application schema are **not compatible**: 0 of 94 UCI columns are established as equivalent to an application quantity (definitions and scaling undocumented; columns visibly rescaled). No mapping is validated. | `docs/ml-engine/feature-compatibility.md`; `model-comparison.md` section 1 |
| Isolation Forest integration | Node `ml_anomaly` runs only when `include_ml` is true (default `False` in `agents/state.py` and the API schema). It builds the 27 features, **fits a new Isolation Forest per run on that company's own complete rows** (200 trees, seed 42, median/IQR scaling) and flags periods at a fixed expected rate of 4/24 of the training decisions. It skips below 10 complete rows (annual series cannot qualify). It writes only the `ml` state field (anomalies with SHAP drivers), never the composite score. Served by `GET /analyses/{id}/anomalies` and the explanation SHAP layer. | `backend/agents/nodes/orchestration.py`; `backend/ml_engine/models.py` |
| Isolation Forest training data | There is none in production: no pretrained artifact and no external training dataset (`ml_engine/train.py` persistence exists but the node does not use it). External runs on the Kaggle files are descriptive only (no labels). | same; `data/processed/kaggle/*/provenance.json` |
| Isolation Forest evidence | On the pinned 24-period synthetic fixture the rule baseline scores higher (PR-AUC 0.8304 vs 0.5250; verdict `baseline_wins_or_tie`); the evaluation is in-sample on one synthetic company. **No held-out evaluation exists**, so removal is not supported either. | `docs/05_ml_engine/phase-report.md` |
| Kaggle files | `Bankruptcy.csv`: 5,000 x 65 (`ID` + `Attr1`-`Attr64`), no label column, content-equal to an upstream test file, licence unverified. `Financial Statements.csv`: 161 x 23, 12 companies, 2009-2023, no target column, licence declared ODbL and unverified. Neither can train a supervised model. | the raw files; `provenance.json`; `audit.json` |
| Synthetic generator | Labels injected anomalies, not bankruptcy or distress, so it cannot supply supervised distress labels; it is the only labelled source for anomaly evaluation. | `docs/05_ml_engine/phase-report.md`; specification section 18 |
| Frozen specification | Section 13 lists "training models beyond the focused anomaly detector" as out of scope; D4, FR4 and section 18 define Isolation Forest as the one model, retained only if it beats the rule baseline. `api.md` has no bankruptcy or supervised-prediction endpoint. The agent state `ml` field is anomaly-only (`MLFindings`, extra fields forbidden). | `docs/master-project-specification.md`; `docs/01_architecture/api.md`; `backend/agents/state.py` |

**Unresolved issues (nothing here is decided or assumed)**
1. **HGB feature-count inconsistency (95 vs 94):** investigated above; a documentation inconsistency
   in `hgb-inference.md` plus a low-severity fallback label in code. Not corrected here
   (`hgb-inference.md` is outside the authorised files; code is out of scope).
2. **Dataset provenance conflict (three positions; unresolved):** (a) `ground-truth-feasibility.md`
   section 5.1 calls UCI 572 the "origin lineage" of the 64-attribute Kaggle file (its section 6
   calls the Kaggle rows the "Taiwan anonymized set", and `external-financial-dataset-evaluation.md`
   says "Taiwanese lineage" in section 5.1 and its limitations), but gives no source for it. (b)
   `dataset-provenance-and-licensing.md` section 2.3 identifies Polish EMIS data as the source and
   says UCI 572 is not the source; that rests on a secondary source (a university course readme, no
   licence stated), so it is secondary evidence, not proof. (c) The UCI benchmark plan, report and
   audit record (`benchmark_results.json`) and the README treat the two as independent and never
   joined, which describes the method, not the origin. A read-only comparison on 2026-12-02 found
   different feature counts (64 vs 95), no shared column names and different value ranges; that does
   not establish an origin. No lineage is declared here and the datasets are not combined.
3. **Older research-only recommendations** remain in `docs/ml-engine/`, the audits
   (`M1-M8_PHASE_E_AUDIT.md`, `POST_PHASE_E_M1-M8_REASSESSMENT.md`, `M8_P1_FINAL_AUDIT.md`),
   `data/models/hgb_uci/README.md` and, as dated historical text, this document's Phase C sections
   3-5 and Phase E note (now marked with status notes). They are superseded as current direction by
   decision 15; their findings, experiment results and dated conclusions remain valid evidence. The
   files outside the two authorised documents still need a separate decision on how to label them.
4. **Isolation Forest has no held-out evaluation.** A plan is proposed in work package WP-3 below;
   no thresholds or seeds are set here, and the specification's "retained only if it beats the rule
   baseline" rule still applies unless changed through change control.
5. **No shared training dataset is approved for HGB.** Examined: UCI 572 (labelled, CC BY 4.0, but
   not computable from application data and with no company or time structure); its Kaggle mirror
   (same data, licence unverified); the Florida-UCLA-LoPucki database (blocked: access terms,
   all-positive); no other candidate identified. The feasibility survey was targeted, not
   exhaustive.
6. **No verified application-compatible feature mapping exists.** (a) Train on the 94 UCI columns:
   valid as research, but the model could not score an application company. (b) Map UCI columns to
   application quantities: needs UCI definitions and scaling this repository does not have. (c) Train
   on application-computable features: needs a labelled dataset of firm-period financials with those
   fields; none is identified. Without (b) or (c) HGB cannot be integrated honestly.
7. **The HGB target is undefined for the application.** The UCI label is bankruptcy under Taiwan Stock
   Exchange rules with no stated horizon; "business-risk outcome" needs an explicit definition and
   horizon. Entity and temporal leakage cannot be excluded or measured (no identifiers, no dates).
8. **Specification and API change control:** see decision 15, item 8. The specification was not
   edited. A supervised endpoint and a supervised state field also need change control.
9. **HGB acceptance criteria are not set.** They must be written down and approved before the HGB
   training and evaluation run; any further dataset's licence is unverified.

**Requirements before HGB integration (all unmet today)**
- **Dataset and label:** one approved labelled dataset, recorded with its source, verified licence,
  SHA-256, label definition, horizon and class counts.
- **Feature schema:** one frozen feature list with definitions and units, each computable from
  application data with the same definition and tested; no zero-filling, no synthetic features, no
  arbitrary imputation (the standing rules of `feature-compatibility.md`).
- **Training and leakage control:** seeded, stratified splits (entity-grouped and out-of-time wherever
  identifiers or dates exist, and the limitation stated where they do not); preprocessing, thresholds,
  calibration and any hyperparameters chosen inside training folds only; target and identifiers never
  in the features; duplicates checked across splits; the held-out set scored once.
- **Evaluation:** average precision as the primary metric, with ROC-AUC, precision, recall and F1 at a
  training-chosen threshold, Brier score and calibration error; repeated cross-validation with
  corrected confidence intervals; no-skill baseline and existing comparators for context; results
  stated with the dataset-prevalence caveat; acceptance criteria approved in advance.
- **Integration (separate from research):** versioned artifact with metadata and hash (joblib files are
  loaded only from trusted local paths) and a schema-version check on input; a separate output field;
  no change to deterministic goldens or the composite; fallback and human-review safeguards unchanged
  and tested; specification, `api.md` and state-contract change control approved.

**Proposed ML work packages (2026-12-02; NOT approved)**
The approved Stage 0-7 table above is **unchanged and not renumbered**. An earlier draft of this
proposal inserted ML stages and renumbered the table to 0-11; it was never approved and is withdrawn.
Instead the ML work is proposed as a separate list of work packages (WP-1 to WP-6) that attach to the
approved stages without changing their numbers or scope. The four planning structures (M1-M8, A-H,
the eight-phase roadmap, the README spec phases 0-14) are not merged or renumbered. Approving this
list authorises nothing until each package is approved on its own.

| WP | Scope (research and integration kept apart) | Depends on / blocked by | Placement against the approved stages |
|---|---|---|---|
| WP-1 | **Documentation reconciliation:** correct `hgb-inference.md` (95 vs 94, schema `1.0.0`); label the outdated research-only recommendations in `docs/ml-engine/` and the audits; settle the dataset-lineage wording. Documentation only. | none; needs your approval to edit those files | Any time; fits beside Stage 1 |
| WP-2 | **HGB dataset, label and feature-schema gate:** choose and verify the training dataset (source, licence, hash, label, horizon); freeze application-computable features with definitions and tests; write the HGB evaluation protocol and acceptance criteria; open the specification change-control entry. Analysis and documentation; no training. | Your decisions on the unresolved items 5-7 and 9; approval for any new dataset access | Independent of Stages 1-3; blocks WP-4 |
| WP-3 | **Isolation Forest held-out evaluation:** write the plan, then run it as research: score held-out synthetic series (different seeds from any fitting data) against the rule baseline with the specification's anomaly metrics; no change to the production node unless separately approved. | Plan approved by you; independent of WP-2 | Can run in parallel with Stages 1-2; informs WP-5 and acceptance |
| WP-4 | **HGB training and evaluation (research):** train and evaluate HGB only, on the WP-2 dataset and features, under the WP-2 protocol; record results and produce a candidate artifact; no integration. | WP-2 approved; **blocked until a compatible dataset and feature schema exist** | After WP-2; before WP-5 |
| WP-5 | **Model-output validation and integration:** change control approved; artifact management and trust rules; a supervised graph node writing a separate field next to IF's `ml`; persistence (a migration only if needed); read-only API exposure with `api.md` change control; deterministic fallback; tests proving the composite and goldens are unchanged and that IF and HGB findings stay separate. | WP-4 accepted by you; WP-2 change control; Stage 2 (verifier and guardrails must know the new field) | Must precede the Stage 4 display of ML findings and the Stage 5 acceptance run; if Stage 3 is done first, WP-5 adds the node's events to SSE |
| WP-6 | **ML acceptance and evaluation decisions:** ML acceptance criteria (fallback, no composite change, human-review safeguards, `include_ml` default decision) added to the Stage 5 acceptance matrix; decide whether HGB takes part in B2 or B3 at Stage 6. | WP-5; Stages 4-5 | Folded into Stages 5 and 6; no new stage |

**Proposed annotations to the approved stages (none applied; need your approval):** Stage 4 shows IF
and HGB findings separately once WP-5 is complete; Stage 5 includes the WP-6 ML criteria; Stage 6
settles HGB's role in B2/B3. These would be documentation-only notes recording the dependency on
WP-5 and WP-6; they do not change the approved scope of any stage. Stage 7 is not annotated: any
handling of model artifacts (`.joblib` files stay git-ignored and are loaded only from trusted
paths) would be decided under WP-5 and approved separately. Stages 1, 2, 3 and 7 carry no annotation
and keep their approved scope; the API, SSE, `/metrics`, frontend, acceptance, evaluation and Docker
work already approved is preserved.

**Dependencies and blockers in one line each:** WP-4 and everything after it are blocked by the
missing dataset, label definition and feature schema (WP-2); WP-5 is also blocked by specification
change control and Stage 2; WP-3 and WP-1 are not blocked. If no dataset passes WP-2, HGB cannot be
integrated and you decide how to continue (for example, keep HGB as documented research).

## Stage 4A - persistent scenario and stress history (implemented locally; not committed)
- **API:** `GET /analyses/{id}/scenarios` (every stored scenario: both origins, every status, with its
  parameters, clamped fields, mapping notes and source text) and `GET /analyses/{id}/stress-tests`
  (summaries: scenario, horizon, policy, breached rules, result hash). Newest first, `limit`/`offset`,
  owner-only (`404` otherwise). Reuses the existing tables: no migration, no change to any calculation.
- **Website:** the Scenario Lab and Stress pages read the history from the API; the browser-storage
  workaround (`frontend/src/lib/stored.ts`) is removed. A paused run's translated parameters are now shown
  before confirmation. A preset or params scenario sent with the analysis can now be stress-tested.
- **Tests:** `backend/tests/integration/test_api_history.py` (30), frontend tests in `App.test.tsx`
  (history, pending preview, empty/error states, stress history), 9 new Postman requests (syntax-checked;
  not run with Newman in this stage because Newman is not installed and installing it was not authorised).

## Stage 4B - guardrail 11 (human review) and guardrail 13 (run limits) (implemented locally; not committed)
- **Guardrail 13:** `RUN_BUDGET_TOKENS` (200,000) and `RUN_TIMEOUT_SECONDS` (600) are read when an
  analysis is created, stored in its run config (`budgets`) and enforced by the run recorder. A new LLM
  call is refused once the tokens the provider reported reach the budget; no node and no LLM call starts
  after the execution deadline (the wait for a scenario confirmation does not use the deadline). Both
  stops fail the run with a structured `GUARDRAIL_BLOCKED` error (`details.rule` is `token_budget` or
  `run_timeout`), keep the partial trace and usage, and add a `block` guardrail event. No money ceiling.
  Limits: usage is never estimated, so a provider that reports no tokens is never stopped by the budget;
  one call may overshoot the budget; an in-flight provider request is not interrupted (the 30 s HTTP
  timeout still bounds it).
- **Guardrail 11:** the orchestration graph's `finalize` node (both the scenario and the no-scenario
  path) sets `needs_review` and records one `human_review` event when the composite is above 85, three or
  more applicable guardrail events exist (`degrade`/`block`, never `node_execution`, never counted twice,
  and the stress/mitigation/report events that only follow from a missing scenario count once, with the
  scenario-stage event), or coverage is below 70%. A `failed` run stays `failed`. Agent disagreement is
  reported as not evaluable. No score or topology changes.
- **Tests:** `test_run_limits.py`, `test_human_review.py`, `test_api_guardrails.py`, config validation.

## Blockers needing your decision
1. ~~**Rank-stability score is vacuous**~~ - **decided (D1, Option A extended) and implemented** in M8 P1 step 1.
2. **Other agent-reported engine issues (not verified, not changed):** silent imputations without a MISSING status (quick-ratio inventory -> 0, DSCR interest/short-term debt -> 0, missing operating cash flow scored "not constrained", empty commodity exposure -> 0), and the graph aggregator passing no market inputs so market/equity/rate metrics are never scored. Fixing them changes scores and goldens (another registry bump). - **decided 2026-12-01 (decision 13):** documented as a known limitation; no engine change.
3. **Concentration spec ambiguity:** keep customers/suppliers in the Concentration `hhi` average (current, literal section 7) or exclude them (literal "no double counting" in sections 5-6)? - **decided 2026-12-01 (decision 13):** keep the current interpretation.
4. ~~Regenerate the stale Kaggle evaluation artifacts~~ and ~~the hard-coded cross-dataset matrix~~ - both done (section 2b).
5. **`include_ml` default:** currently `False`. Leave it, or enable automatically when a series is eligible (monthly, >= 17 periods)? - **decided 2026-12-01 (decision 7), reaffirmed 2026-12-02 (decision 15):** the default stays `False`; any change is a separate decision after integration and acceptance testing.
6. **XGBoost:** recommendation is not to install it (see Phase C section 4). - **decided 2026-12-01 (decision 6), reaffirmed in effect 2026-12-02 (decision 15):** XGBoost is out of the current implementation scope; it is not installed and existing research mentions are preserved.
7. **Supervised model direction:** a labelled, application-compatible dataset is needed; choosing/downloading one needs your approval. - **decided 2026-12-01 (decision 6), superseded 2026-12-02 (decision 15):** the direction is now HGB as the supervised model alongside Isolation Forest; the labelled, application-compatible dataset is still unresolved.
8. **Legacy owner design for migration 0002:** placeholder-owner backfill is in place; the alternative is refusing to migrate populated databases. - **decided 2026-12-01 (decision 13):** keep the current design.
9. **Permission to delete** `.tmp/pg_throwaway_data` (82 MB throwaway PostgreSQL cluster created by me). - **decided 2026-12-01 (decision 13):** keep the cluster until the end of the project.

## Checkpoint preparation (Phases A-C) - local changes only, nothing staged or committed
Git state when prepared: branch `main`, 3 commits ahead of `origin/main`, 0 behind, nothing staged. The operations below were approved one by one.

- **Hash discrepancy (spec vs code), investigated.** The specification (section 28) says "bcrypt/argon2 via passlib". The code uses stdlib salted scrypt.
  - `passlib` 1.7.4 with the installed `bcrypt` 5.0.0 fails even for a short password (`AttributeError` on `__about__`, then `ValueError` from its 72-byte self-test).
  - bcrypt 5 rejects passwords over 72 bytes, while the API schema allows 128.
  - `bcrypt`, `passlib` and `python-jose` are installed but undeclared, unimported and required by nothing.
  - Kept scrypt. Noted the deviation in the specification and in `docs/SECURITY_AND_DATABASE_NOTES.md`.
  - `backend/tests/integration/test_models.py` still stores a fake `"argon2id$..."` string as an opaque hash. Left unchanged by decision.
- **JWT and `.env.example`, verified** (read-only script).
  - Startup is refused with a 0- or 31-character secret and succeeds with 32 or 48.
  - Copying `.env.example` unchanged gives a refused startup (empty secret), as intended.
  - Every key in `.env.example` maps to a `Settings` field; the only exception is the commented `ABR_ADMIN_PASSWORD`, used only by `scripts/create_admin.py`. Every security field is documented.
  - The secret is masked in `repr`. `.env` is ignored and `.env.example` is tracked.
- **Compose gap fixed.** `JWT_ACCESS_TOKEN_EXPIRE_MINUTES`, `PASSWORD_SCRYPT_LOG_N`, `LOGIN_MAX_ATTEMPTS` and `LOGIN_WINDOW_SECONDS` were not passed to the backend container. They are now mapped with the same defaults as `Settings` (60, 16, 5, 900). The YAML parses; `docker compose config` was not run because Docker is not installed here.
- **`.gitignore` additions:** `/.tmp/`, `/.claude/`, `/data/models/hgb_uci/*.joblib` (scoped, not a global `*.joblib`), `/log.txt`, `/test_results.txt`, plus the Kaggle row-level outputs (`/data/processed/kaggle/*/features.csv`, `/data/processed/kaggle/*/anomaly_scores.csv`, `/data/processed/kaggle/financial-statements/risk_reports.json`). Checked with `git ls-files -ci --exclude-standard`:
  - 0 of the 259 tracked files are matched.
  - The intended files are hidden.
  - `.env.example`, the HGB metadata, `risk_mapping.json`, the goldens and the evidence folder stay visible.
  - Exception: the pre-existing `*.log` rule hides `docs/evidence/phases-a-c/supervised-cv/cv.log`. It needs `git add -f` if it should be committed.
- **Evidence folder** `docs/evidence/phases-a-c/` (29 files, about 507 KB, plus a README): milestone test, Ruff and Mypy outputs, the Isolation Forest experiments, the PostgreSQL check (27/27), and the supervised cross-validation and artifact validation.
  - Copied from `.tmp/`; the originals are untouched.
  - All files were scanned before copying; no secrets and no dataset rows were found.
  - Redactions in the copies only: the Windows account folder becomes `<user>` (1), the pytest temp-folder user becomes `<user>` (4), and the absolute repository path becomes `<repo>` (49 in 12 files). The folder README lists every one.
- **HGB model binary.** The `.joblib` (a pickle) is excluded from Git. The metadata JSON and the pipeline stay tracked. `data/models/hgb_uci/README.md` explains how to regenerate it (`python -m backend.external_data.hgb_uci_pipeline`, needs the UCI CSV) and that it is research-only.
- **Held back from the checkpoint** (left on disk, not staged):
  - `audit_script.py`, `verify_tables.py`, `write_report.py`, `python.ipynb`, `setup_db.sql`, `log.txt`, `test_results.txt`: scratch, or one-off scripts outside the project structure.
  - `docs/PROJECT_AUDIT_REPORT.md`, `docs/PROJECT_EXECUTIVE_SUMMARY.md`, `docs/AI_BUSINESS_RISK_FULL_PROJECT_REPORT.md`: stale or contradicted claims.
  - The 4 Kaggle CSVs and `risk_reports.json`: Kaggle-derived row-level data, licence unverified ("redistribution not recommended").
  - The HGB `.joblib`.
- **Rerun after these changes** (`.tmp/ckpt2_*.txt`):
  - pytest: 986 collected, **983 passed, 0 failed, 3 xfailed**; coverage 90% (8248 statements, 866 missed).
  - `ruff check backend scripts`: 0 findings. Mypy: 0 errors over 189 files.
  - A whole-tree `ruff check .` reports 59 findings, all in notebooks and the held-back `verify_tables.py` / `write_report.py`. They pre-exist, are outside the documented lint scope, and are not in the checkpoint.
- **Proposed staging, explicit paths only:** 49 modified tracked files and 86 new files (optionally `cv.log` with `-f`). 8 untracked files are held back. Nothing is staged until approved.

## Next recommended actions
(Updated 2026-12-01 after the post-M8 P1 reassessment; the Step 9 list is superseded.)
1. Approve Stage 1 (GitHub Actions CI and the separate format-only commit) when ready.
2. User actions that unblock later stages: install Docker Desktop (decision 9) and add a GLM key
   to the local `.env` (decision 11).
3. Review the 2026-12-02 two-model revision: the unresolved dataset, label, feature-schema and
   Isolation Forest evaluation items, the specification change-control point, and the proposed
   ML work packages WP-1 to WP-6 (decision 15; the Stage 0-7 table is unchanged).
4. Then follow the implementation stages in "Approved decisions after the post-M8 P1
   reassessment", one approved stage at a time.

## Phase 1 verification and documentation overhaul (2026-12-02)

**Phase 1: final verification.** Re-ran on the working tree (HEAD `f22a1a0`, nothing committed): backend suite
on SQLite, the integration suite on PostgreSQL 18.3 (disposable cluster), the migration chain `0001` to `0006` on
PostgreSQL (upgrade, downgrade, re-upgrade; 17 of 17 checks), frontend tests, TypeScript, ESLint, a production
build, Ruff and mypy, and a browser pass over registration, dashboard, companies, analysis, explanations,
scenario lab, stress history, trace, audit and live progress on a disposable database. Protected areas
(`risk_engine`, `simulation`, `ml_engine`, `external_data`, `data_engine`, datasets, frozen protocols) show no
changes against HEAD.

**Defect found and fixed.** `recover_orphaned_analyses` had, since Stage 4C-2, cancelled the run-origin scenario in a
separate transaction from failing the analysis. A failure between the two left a failed analysis with a scenario
still awaiting confirmation (reproduced on a scratch database). The scenario cancellation now happens in the same
per-analysis transaction as the failure and its journal event; the startup sweep remains as a safety net and its
failure no longer changes the recovered count. New file `backend/tests/integration/test_recovery_atomic.py` (4 tests,
including failure injection at the scenario step).

**Results after the fix:** backend suite on SQLite 1588 passed; integration suite on PostgreSQL 18.3 433 passed;
frontend 94 passed; Ruff and mypy clean (241 files).

**Phase 2: documentation.** The root `README.md` was rewritten (the previous 1496-line phase report is archived
unchanged in `docs/development/README_archive_2026-12-02.md`). New: `PROJECT_GUIDE.md`,
`ARCHITECTURE_WALKTHROUGH.md`, `DEVELOPMENT_STATUS.md`, `TROUBLESHOOTING.md`, `DOCUMENTATION_INDEX.md`.
Dated status notes and corrections were added to `01_architecture/api.md`, `architecture.md`, `agents.md`,
`testing.md`, `requirements.md`, `database.md`, `SECURITY_AND_DATABASE_NOTES.md` and `postman/README.md`.
Historical records, research documents and frozen protocols were not edited.

## Confirmed-scenario resume fix (2026-12-03)

**Defect (reproduced).** Resuming a paused text scenario re-ran `scenario_translator`, which called the model again.
If that call failed (provider unavailable, malformed or out-of-bounds output after retries), the confirmed scenario
was dropped and the run completed without stress comparison or mitigations. If the first translation had used up the
token budget, the resume failed the run.

**Fix** (`backend/agents/nodes/scenario.py`). While a run is paused, the translator keeps the candidate it presented
and reuses it on resume, with no further model call. Confirmed parameters are still revalidated deterministically, and
out-of-bounds edits remain blocked. Graph structure, state contract, database schema and API are unchanged. Confirmed
and cancelled runs now record one model call fewer.

**Tests affected:** `test_scenario_confirm_resume.py` (expectations updated, regression tests added),
`test_instrumented_graph.py` and `test_api_trace.py` (call counts), `test_api_analyses.py` (one new test).

**Verification:**
- Full backend suite: 1614 passed (run before the final typing-only test edit).
- Resume test file: 31 passed after the typing-only edit.
- mypy: clean across 243 files.
- Ruff: clean on `backend` and `scripts`; whole-repository errors remain in unchanged files.

**Remaining limitations:**
- The candidate is held in server memory, like the paused run itself, so a backend restart can still lose paused runs.
- A token budget used up before a candidate exists still fails the run before it pauses.

This entry records one fix only. It does not mark any roadmap stage or the project as complete.

## Stage 2 completion work: data engineering and dataset governance (2026-12-03)

**Status: PARTIAL** (open items below). Nothing was staged or committed. No database, schema, dependency, model,
risk-engine or protocol change; no dataset was downloaded; no experiment was run.

**Done:**
- [Dataset register](DATASET_REGISTER.md) for all seven data sources, and
  [ingestion status and strategy](DATA_INGESTION_STATUS.md).
- Integrity: SHA-256 of datasets 1-4 equal the recorded values; the four V4FinBench protocol and record files are
  unchanged. Both Kaggle `audit.json` files equal what the current code produces.
- Manual financial input: invalid periods are rejected without writes, suspicious ones are stored unchanged and
  disclosed; optional `currency` and `unit` confirmations ([API](01_architecture/api.md)).
- Tests that need local research files skip with the file named when it is absent.
- Tests no longer read provider keys from `.env`. Before this fix a configured key made two tests fail and, most
  likely, sent a real provider request containing test text.
- Removed the unproven "byte-identical" claim about the bankruptcy file from two code comments, one result message
  and the two result files that carry it (text only; nothing was rerun).

**Verification:** backend suite 1691 passed (outbound requests blocked by an unreachable proxy); fresh copy without
`.env` or ignored data 1672 passed, 19 skipped for absent research files;
Ruff clean on `backend` and `scripts`; mypy clean on 245 files. Frontend not changed and not run.

**Update (2026-12-03):** the project owner verified that the Kaggle Data Card of dataset 2 displays
[DbCL v1.0](https://opendatacommons.org/licenses/dbcl/1-0/), which requires compliance with [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). This updates the first item below for
dataset 2: the displayed licence is known; redistribution and compliance review is pending.

**Update (2026-12-03), provenance consistency:** the [Kaggle Data Card](https://www.kaggle.com/datasets/lupitaastari/bankruptcy) of dataset 1 displays the licence
"Unknown", so no permission is established. The dataset 2 generator and `provenance.json` now record DbCL 1.0, the
ODbL 1.0 requirement, the owner's verification and "pending review"; only the artifact's `source` block changed and no
experiment was rerun. Checks: focused provenance tests, Ruff and mypy; the full suite was not rerun. Stage 2 remains
**PARTIAL**.

**Open, so Stage 2 is not marked complete:**
- Licences of datasets 1 and 2 are unverified, the original publisher of dataset 2 is unconfirmed, and tracked
  `explanations.json` files carry some of their row values.
- V4FinBench: EMIS terms, identifier redistribution statements, country codes and label cases are unresolved;
  there is no processing code and execution is not authorized.
- Real-data ingestion is not connected; the strategy is a proposal.

## Publication audit of tracked dataset artifacts (2026-12-03)

**Earlier exposure.** The GitHub repository was public and its `main` branch (`c01022a`) held values from the two
Kaggle datasets: 25 values equal to raw cells in each `explanations.json`; the whole Share Holder Equity column in
the published Financial Statements `audit.json`; revenue, net income and EBITDA plots for 12 companies in
`financial-trends.png`; and further derived content in other tracked artifacts.

**Current status.** The owner made the repository private. Anonymous checks of the repository page, API and the four
files then returned 404 (one cached link a few minutes later, by 09:44 GMT). Copies, forks or downloads made earlier
cannot be recalled.

No file was modified, deleted or redacted, no history was rewritten, and nothing was committed. Details, assessments
and the audit's limitations: [dataset register](DATASET_REGISTER.md#publication-audit-2026-12-03).

**Stage 2 remains PARTIAL.** Additional open item: licence review and any cleanup of the published values.

## Stage 2 gate decisions D1-D3 (2026-12-03)

The owner decided:
- **D1: yes, with qualification.** The Kaggle distributor is the known acquisition source for datasets 1 and 2. The
  original publisher or source stays marked unestablished. No ownership, licensing or redistribution permission is
  implied.
- **D2: no.** The frozen V4FinBench protocol alone is not a reproducible processing procedure. A Python
  implementation of Draft 5 is required, with methodology, inputs and frozen documents unchanged. First a plan with
  the minimum script and validation tests; creating or executing it needs separate approval. PF-8 and the experiment
  are not authorized.
- **D3: live external integration deferred.** The existing adapters, normalization and related code must still be
  inspected and verified with deterministic test responses and documented. Live ingestion is not implemented.

**Mandatory items still open:**
1. V4FinBench reproducible processing implementation (D2).
2. Recorded verification of feature engineering, normalization, adapters and caching.
3. Full backend suite and fresh-copy run on the current code (last full run predates the provenance changes).

**Not decided:** what to do with the published values and Git history, and approval for the full test run.
Licensing permission and public-release readiness are separate from this technical completion and remain open.

**Stage 2 remains PARTIAL.** Stage 3 has not started.

## Stage 2 verification of ingestion, normalization, caching and features (2026-12-03)

Offline only: 146 existing targeted tests passed with sockets blocked; new adapter tests: 3 passed and 7 strict
expected failures. Seven adapter defects are confirmed and **not fixed**, including EDGAR reporting a year-to-date
value as a quarter. Currency conversion and the adapters remain unused; live ingestion is not implemented. No
application code was changed. Details: [ingestion status](DATA_INGESTION_STATUS.md#offline-verification-2026-12-03).

The verification is recorded; **fixing or formally deferring the defects is open.** Also still open: the V4FinBench
processing implementation (D2) and the full test run. **Stage 2 remains PARTIAL.**

## Stage 2 adapter defect fixes (2026-12-03)

Owner approved fixing all seven defects (A1-A7) from the verification above. Changed `data_engine/ingest/edgar.py`,
`edgar_map.py` (mapping version `us-gaap-map-2`), `stooq.py`, `yahoo.py` and
`backend/tests/unit/test_external_adapter_gaps.py`. Behaviour is listed in [data ingestion status](DATA_INGESTION_STATUS.md).

- Targeted tests with sockets blocked: 160 passed. Ruff and mypy (246 files) clean. Full suite not run.
- The adapters are still not called by the application; live ingestion is not implemented. No provider was contacted.
- Open: EDGAR stale-cache warning observation; V4FinBench processing implementation (D2); full-suite and fresh-copy run.
- Stage 2 remains **PARTIAL**. Nothing staged or committed.

## V4FinBench processing plan (2026-12-03)

Plan for decision D2 written: [V4FinBench processing plan](V4FINBENCH_PROCESSING_PLAN.md). Proposal only: no script or
test was written, the Parquet files were not opened, and PF-8 stays unauthorized. Writing the code, and running it on
the data, each need approval. Stage 2 remains **PARTIAL**.

## V4FinBench processing implementation and verification run (2026-12-03)

Decision D2, steps A to C of the [processing plan](V4FINBENCH_PROCESSING_PLAN.md), each approved separately.
Added `scripts/v4finbench_hgb_distress.py` and `backend/tests/unit/test_v4finbench_processing.py`; a pre-run check
led to two fixes (status written after every step; expected values recorded beside actual ones). One run on the real
files returned `VERIFIED`: all 10 stop checks and 8 comparison figures match, and the input hashes were unchanged.
Details and limits are in the [dataset register](DATASET_REGISTER.md#4-v4finbench). Earlier entries saying that no
processing code exists describe the state before this work.

- No model was fitted or scored; PF-8 stays unauthorized. Draft 5 and its freeze record are unchanged.
- Open for Stage 2: full backend suite and fresh-copy run, then the completion audit. Separately undecided: the
  published raw values and Git history; licence reviews. EDGAR stale-cache warning observation also open.
- Stage 2 remains **PARTIAL**. Nothing staged or committed.

## Stage 2 full-suite and fresh-copy run (2026-12-03)

Run on the current working files, with non-loopback connections blocked in the test process:

- Working tree: **1741 passed, 2 skipped** (V4FinBench tests needing `pyarrow` or the protocol interpreter; both
  pass under that interpreter). Ruff and mypy (247 files) clean.
- Fresh copy of the tracked and untracked, non-ignored files (no `.env`, no local datasets): **1722 passed,
  21 skipped** (19 for absent research files, the same 2 V4FinBench tests). Ruff and mypy clean.
- The fresh copy used the existing project environment; installing dependencies from scratch was not tested. It is
  not a Git clone, because the work is not committed.
- The suite includes tests that fit small models. A test rewrote `data/processed/uci-bankruptcy/benchmark_results.json`
  with identical content (its timestamp changed, its hash did not).
- Stage 2 remains **PARTIAL** until the completion audit. Nothing staged or committed.

## Stage 2 technical completion audit: PASS (2026-12-03)

A read-only audit returned **PASS: technical completion**, and the owner accepted it. This entry supersedes the
**PARTIAL** status in the Stage 2 entries above, which are kept as history.

**Gate evaluated (roadmap wording):** "Every dataset used by the project has a known source, purpose, limitations and
reproducible processing procedure."

| Dataset | Outcome | Basis and qualification |
|---|---|---|
| Kaggle Bankruptcy | Met | Kaggle distributor accepted as acquisition source (D1); original source unestablished |
| Kaggle Financial Statements | Met | Kaggle distributor accepted (D1); original publisher unestablished |
| UCI Taiwanese Bankruptcy | Met | UCI 572; research only |
| V4FinBench | Met | Frozen protocol with a verified preparation script (D2) |
| Synthetic companies | Met | Seeded generator; used by the application |
| Manually supplied periods | Met | Validated on write; source and accuracy not verified; used by the application |
| Golden files and fixtures | Met, minor gap | Version-controlled test files; how the fixture values were written is not recorded |

**Owner decisions that informed it:** D1, the Kaggle distributor is the known acquisition source of datasets 1 and 2,
with no ownership or permission implied. D2, a processing implementation of Draft 5 was required, not the document
alone. D3, live external integration is deferred; adapters and related code are verified offline only.

**Evidence:**
- Full backend suite: **1741 passed, 2 skipped**. Fresh copy: **1722 passed, 21 skipped**. Ruff and mypy clean.
- V4FinBench preparation run: **VERIFIED**, 10 of 10 stop checks and 8 of 8 comparison figures.
- The audit reran no tests and no V4FinBench run; it relied on those logs, and it was not independent of the work.

**Qualifications on this PASS:**
- Reproduction requires the approved datasets and the appropriate Python environment to be available (for V4FinBench,
  the protocol's interpreter, package versions and machine).
- Reproducibility from a fresh clone and installation of dependencies from scratch are **not established**. The fresh
  copy was a copy of the working files and used the existing environment.
- Unresolved separately, outside this gate: licensing and redistribution (datasets 1, 2 and 4), the publication
  history of raw values, and the EDGAR stale-cache warning (not reproduced).

No licence or publication clearance is claimed. PF-8 stays unauthorized and Stage 3 has not started. Nothing staged or
committed.

## Stage 1 gate audit: PASS (2026-12-03)

**Gate (roadmap wording):** "A user can log in, create a company, execute an actual analysis and view the persisted
result."

**Applies to the working files, not to Git.** The last commit (`05ae2c6`) has no website and not all of the backend used
here. This audit was done after Stage 2 was completed, and it was not independent of the work.

**Evidence:**
- Targeted backend tests: 270 passed. Last full backend suite: 1741 passed, 2 skipped.
- Frontend tests: 94 passed. Ruff, mypy, `pip check`, TypeScript and ESLint clean.
- Real-browser walk-through on the current code, SQLite demo database: register, sign out, sign in, create a synthetic
  company, analysis with a preset scenario and Isolation Forest (completed; composite 47.3, Moderate; no LLM calls),
  stress test, dashboard, history and audit.
- After a restart of both servers the same analysis, stress test and audit entries were read back.

**Not covered:** plain-English scenarios (they call Gemini), manual financial input (no screen; tests only),
submitting a custom scenario form, installation from scratch, and PostgreSQL, which is recorded at revision `0002`
while the code needs `0006`.

This verdict does not complete any other stage. Nothing was staged or committed.

## Local commits and documentation refresh (2026-12-03)

After the two audits above, the work was committed locally in milestones: Stage 2 (`05ae2c6`), a dependency
declaration fix (`4944f82`), the backend (`a023bfd`) and the website with the demo script (`b516fe8`). Nothing was
pushed. This supersedes "nothing staged or committed" and the statement that the last commit has no website.

Before the backend commit, a copy of the committed files plus that milestone passed 1722 backend tests with 21
skipped for absent local data or tools. The documentation was then updated to match; no tests were run for the text
changes.

## Stage 3 (ML engine): milestones M1 to M7 step 3 (2026-12-03)

This entry supersedes "Stage 3 has not started" in the entries above, which are kept as history. The Stage 3
completion gate has **not passed**.

- M1 (`9a177fa`): Isolation Forest run metadata; a failure inside the step no longer fails the analysis.
- M2 (`b269203`): attribution methods named `shap_permutation` and `permutation_importance`; direction only for SHAP.
- M3 (`76b74fb`): rolling Z-score and IQR rule checked against hand calculations; rule unchanged.
- M4 (`ecfe625`, `bc3e9e7`, `3b3c98b`): protocol frozen, then run once on synthetic data. Protocol verdict: Isolation
  Forest better. Not evidence about real companies.
- M5 (`89c54fb`): HGB integration blocker, accepted by the owner. HGB stays research only.
- M6 (`d5d4294`): XGBoost exclusion record; never installed or evaluated.
- M7 step 1: backend 1833 passed, 2 skipped, 2 deselected; frontend 97 passed; TypeScript, ESLint, Ruff and mypy clean.
  PostgreSQL not verified.
- M7 step 2 (`d5f1057`): [Stage 3 evaluation report](05_ml_engine/stage3-ml-evaluation-report.md).
- M7 step 3: status documents updated. Steps 4 (company page caveat) and 5 (gate audit) were pending at this point.

The Stage 3 commits have not been pushed. Isolation Forest stays experimental and off by default. PF-8 stays
unauthorised.

## Stage 3 M7 steps 4 and 5: caveat and gate audit, NOT PASSED (2026-12-03)

- Step 4: the company page caveat about Isolation Forest now reflects both synthetic results. Text only.
- Step 5: [Stage 3 gate audit](audits/STAGE3_GATE_AUDIT.md), verdict **NOT PASSED**. SHAP attributions differ when
  computed concurrently (found in the audit, not fixed); SHAP values have no independent check; "validated outputs"
  is not verified for either production component.
- Checks: 229 targeted ML tests and 38 related frontend tests passed; TypeScript and ESLint clean.

Nothing from steps 3 to 5 was staged or committed at the time of this entry.

## SHAP concurrency fix (2026-12-03)

With the owner's approval, `backend/ml_engine/explain.py` now holds a lock while it seeds NumPy's global generator
and explains, which fixes the defect found by the [Stage 3 gate audit](audits/STAGE3_GATE_AUDIT.md). One-at-a-time
attributions are unchanged. A regression test was added; it failed before the fix. 1,059 affected backend tests,
Ruff and mypy passed; the full suite was not rerun. The Stage 3 gate remains **NOT PASSED**. Not committed.

## SHAP value check and the "validated outputs" decision (2026-12-03)

- The owner decided that tested computation plus synthetic evaluation counts as "validated outputs", only while
  Isolation Forest stays experimental and off by default. It claims nothing about real companies.
- An independent check of the SHAP values was run once. All 50 compared months were within the approved limits
  (largest difference 3.0% against a limit of 25%). Its verdict is **FAIL** because one of 18 series was skipped by
  the application (9 complete rows, 10 needed) and the protocol, as written, counts that as an error. Not rerun.
- The Stage 3 gate remains **NOT PASSED** pending the owner's decision on that outcome. Not committed.

## Phase 1: core functionality and stability (2026-12-03)

Not committed. This completes no roadmap stage; the Stage 3 gate remains **NOT PASSED**.

- **Manual financial data entry.** The website can create a manual company and enter monthly periods (26 figures),
  with checks mirroring the backend rules, a review step and a units confirmation. The synthetic workflow is
  unchanged. No new API fields or endpoints.
- **LLM reliability.** Transient failures are retried twice (waits 2 s and 8 s, the frozen policy), permanent ones
  are not, and the timeout, retry count and first wait are configurable. A failed call still produces no scenario
  parameters and no figures. The model identifier is unchanged.
- **Integration defects fixed.** Unsupported sector or currency on a manual company (500); scenario or stress test
  on data too thin for the digital twin (failed analysis, 500); data-rule errors shown as "invalid" in the website.
- **Tests run.** Backend targeted files: 447 passed; agent tests: 339 passed; after the retry-wait change, LLM,
  config and scenario files: 76 passed. These sets overlap. Frontend: all 115 tests, type check and lint passed.
  Ruff and mypy passed. The full backend suite was not run. No live LLM call was made.
- **Browser check.** Manual company, 12 months entered, saved, analysed and stress-tested against a temporary
  SQLite database with no LLM configured.
- **Not done.** Live Gemini check of the retries; PostgreSQL run; Postman collection; entry of customer, supplier,
  exposure and debt-schedule details; editing or removing stored periods; the twin still treats non-monthly periods
  entered through the API as months.

## Phase 2: intelligent analysis and what-if simulation (2026-12-03)

Not committed. This completes no roadmap stage and no gate audit was run; the Stage 3 gate remains **NOT PASSED**.

- **Specialists.** Each records the risk engine's values for its dimensions, its weaknesses, what is
  unavailable and any assumption. Market and macro state that no external series is connected. AI commentary
  is optional and withheld if ungrounded. The supervisor, graph order, trace and state contract are unchanged.
- **AI explanation.** On request, from verified facts only; an unusable answer or no provider gives
  application-written text with the reason.
- **What-if and minimum change.** Over the existing digital twin with four bounded levers; baseline preserved;
  nothing stored. The search is exhaustive over a coarse grid and is not claimed to be optimal.
- **Interface and API.** Explanations and stress pages extended; five operations added (44 in total); Postman
  collection regenerated (146 requests, 361 assertions).
- **Unchanged.** Formulas, weights, thresholds, scoring, models, datasets and the frozen M4 files.
- **Found.** Several ratios use one period's flows without annualising, which distorts them on monthly data
  ([known defects](DEVELOPMENT_STATUS.md#known-defects-and-risks)). Not changed; a warning is shown.
- **Tests run.** Targeted backend files: 1127 passed; frontend: 122 passed; type check, lint, Ruff and mypy
  passed. New: 17 specialist, 18 API, 18 what-if and 7 frontend tests. The LLM was mocked or absent.
- **Browser check.** Explanations and what-if pages against a temporary SQLite database with no LLM. Final
  label changes were verified by tests only.
- **Not done.** Live Gemini; full backend suite; PostgreSQL; Newman; rebuilding the demo frontend.

## Phase 3: final testing, integration and academic completion (2026-12-03)

Last implementation phase of the three. Nothing was staged, committed or pushed. No dataset, model, formula,
weight, threshold or frozen protocol was changed, no package installed and no live API called.

**Fixed**

- The period-length warning named eight metrics; it now names all eleven, and the risk and explanations pages
  show a notice for monthly and quarterly data. Unbuilt explanation layers no longer show API paths.
- The dimensions table says which dimensions had no data and why contributions exceed score times weight.
- The stress table shows "No cash burn" instead of 999 months, with no change computed from that marker.

**Decided**

- The agent tool layer stays unconnected and is recorded as an open Stage 6 limitation.

**Verified**

- Backend 1943 passed, 2 skipped, 2 deselected; frontend 126 passed; TypeScript, ESLint, build, Ruff, mypy and
  `pip check` clean; SQLite migration round trip.
- Browser journey on an empty temporary SQLite database: registration, manual entry, analysis, findings,
  fallback explanation, what-if, minimum change, stress test, history, trace, audit.
- The Postman collection lists all 44 operations (146 requests, 361 assertions); it was not executed.

**Open**

- `alembic check` reports drift on `guardrail_events.detail`.
- PostgreSQL, Newman, live Gemini and Docker were not verified.
- Stage 3 gate NOT PASSED (SHAP check verdict FAIL); not rerun.
- Stage assessment: see [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md#roadmap-gates).

**Documents**

- New: `docs/academic/` (report, presentation outline, viva notes). Updated: README, status register, project
  guide, startup guide, documentation index.

## 2026-12-06: supervised ML research closed; Stage 3 gate passed

**Done**

- Supervised bankruptcy research finished as research only; nothing integrated
  ([record](ml-engine/final-ml-completion/README.md)). One independent test remains, from June 2027.
- Second SHAP check on new synthetic companies, chosen by the owner, rules written first: 54 of 54
  months within limits, PASS. The first check's FAIL stands.
- Stage 3 re-audit: **PASS** ([audit](audits/STAGE3_GATE_AUDIT.md)).

**Verified**

- Backend 2,038 passed, 2 skipped; frontend 142 passed; TypeScript, ESLint, production build (temporary
  folder), Ruff on `backend` and `scripts`, mypy.

**Open**

- Stage 3 completion commit awaits approval; all work since `d5f1057` is uncommitted.
- Stage 4 not started. The period-length (annualisation) defect affects its ratio verification and needs
  an owner decision.
- PostgreSQL, Newman, live Gemini and Docker not verified.


## 2026-12-06: Stage 4 period-aware risk calculations (D1 to D6)

**Done**

- New layer `backend/risk_engine/period_basis.py`; registry 2.0.0; calculators unchanged
  ([rules](01_architecture/risk-engine.md)).
- Digital twin and stress testing refuse anything but 12 consecutive months.
- Missing-history coverage stored, returned by the API and shown on the website.
- Reference files regenerated: five composite files changed; stress files changed only in version
  string and result hash; twin and anomaly reference files unchanged
  ([before and after](04_quantitative-risk/stage4-reference-comparison.md)).

**Verified**

- Backend 2,125 passed, 2 skipped; frontend 146 passed; TypeScript, ESLint, production build
  (temporary folder), Ruff check on `backend` and `scripts`, mypy.

**Open**

- Stage 4 gate **not audited**; Stage 4 stays in progress. Not committed.
- Inflation pass-through still counts periods rather than months (no macro series is connected).
- Not checked in a real browser.

## 2026-12-06: Stage 4 gate audit: not ready to pass

- [Audit](audits/STAGE4_GATE_AUDIT.md) with baseline simulations on synthetic companies and a browser check.
- Reproducibility gate met. Open: three High defects (cash runway, missing inputs scored as low risk), a
  phone-width layout defect, and owner decisions M1 to M3. Nothing was fixed; Stage 4 stays in progress.
- The earlier note about paused runs mixing engine versions was wrong: a restart fails them.

## 2026-12-06: Stage 4 high-severity corrections (registry 3.0.0)

- Cash runway uses the latest six months (two quarters, one year); results resting on amounts never entered
  are left out and listed ([rules](01_architecture/risk-engine.md), section 1b).
- Engine 2.0.0 preserved as a snapshot; stored analyses unchanged.
- Re-audit: previously failed items pass with limits. Backend 2,157 passed, 2 skipped; frontend 147.
- Supervised ML integration not started: awaiting the owner's review.

## 2026-12-06: Stage 4 follow-up points and ML feasibility review

- Twin 1.1.0: simulated runway over the latest six months. Omission effect on composites measured and
  warned; owner decision open. Research baseline: engines 1.2.0 and 2.0.0 reproduce it, 3.0.0 does not.
- [ML feasibility review](ml-engine/integration-feasibility-review.md): do not integrate.
- Stage 4 not closed.

## 2026-12-06: Option B, possible range for incomplete scores

- Range derived from each run's coverage; no category when it spans several; partial scores not ranked or
  compared. Scores and registry version unchanged. Backend 2,173 passed, 2 skipped; frontend 154.
- Research data and models backed up outside Git. No model trained or integrated.
- Stage 4 awaits the owner's acceptance decisions ([audit](audits/STAGE4_GATE_AUDIT.md)). Not committed.

## 2026-12-06: Stage 4 closed by the owner

- Closed with recorded limitations ([closure](audits/STAGE4_GATE_AUDIT.md), section "Closure"). Synthetic
  data only; no independent review. Not committed. Stage 5 not started.

## 2026-12-06: experimental bankruptcy models integrated at the owner's instruction

- Four application-compatible models behind their own endpoint and screen card, against the research
  recommendation; risk score and Isolation Forest unchanged ([record](ml-engine/supervised-integration.md)).
- Not committed. Stage 3 not re-audited for this addition.
