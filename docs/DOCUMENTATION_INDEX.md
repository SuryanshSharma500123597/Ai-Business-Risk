# Documentation index and inventory

> Some documents listed here (older audit and summary reports, an empty Postman guide and the frozen
> V4FinBench records) are kept local and are not in the public repository, so those links do not open.

*Every project Markdown file, classified on 2026-12-02 and updated on 2026-12-03. The documentation overhaul updated only the
documents marked "updated"; historical records, research reports and frozen protocols were preserved
unchanged.*

## Contents

- [Where to start](#where-to-start)
- [Classification key](#classification-key)
- [Inventory](#inventory)
- [Not project documentation](#not-project-documentation)
- [Documentation consistency audit](#documentation-consistency-audit)
- [Final classification](#final-classification-2026-12-03)

## Where to start

| If you want to... | Read |
|---|---|
| Understand what the project is and run it | [../README.md](../README.md) |
| Start the demo on Windows (verified commands) | [STARTUP_GUIDE_WINDOWS.md](STARTUP_GUIDE_WINDOWS.md) |
| Build, install and connect the Android app | [../mobile/README.md](../mobile/README.md) |
| Understand how everything works, step by step | [PROJECT_GUIDE.md](PROJECT_GUIDE.md) |
| See diagrams and flows | [ARCHITECTURE_WALKTHROUGH.md](ARCHITECTURE_WALKTHROUGH.md) |
| Know what is finished and what is not | [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) |
| Fix a problem | [TROUBLESHOOTING.md](TROUBLESHOOTING.md) |
| Use the API | [01_architecture/api.md](01_architecture/api.md), or `/docs` on a running backend |
| Read security notes | [SECURITY_AND_DATABASE_NOTES.md](SECURITY_AND_DATABASE_NOTES.md) |
| See the history | [PROJECT_DEVELOPMENT_PROGRESS.md](PROJECT_DEVELOPMENT_PROGRESS.md), [development-log.md](development-log.md) |

## Classification key

| # | Class | Meaning |
|---|---|---|
| 1 | Current and accurate | Matches the code as verified on 2026-12-02 |
| 2 | Needs updating | Still useful but contains statements that no longer match |
| 3 | Outdated or contradictory | Contradicts the current system; kept for the record |
| 4 | Historical reference | A dated report or log; accurate for its date, not for today |
| 5 | Frozen research / specification | An original specification or research record, deliberately not rewritten |
| 6 | Duplicate or redundant | Overlaps another document |

"Updated" means a dated status note or correction was added on 2026-12-02 without removing the original text.

## Inventory

### Root and entry points

| File | Class | Notes |
|---|---|---|
| [../README.md](../README.md) | 1 | Rewritten 2026-12-02 |
| [development/README_archive_2026-12-02.md](development/README_archive_2026-12-02.md) | 4 | Verbatim copy of the previous 1496-line README; contains outdated claims (marked at its top) |

### New documents (2026-12-02)

| File | Class | Purpose |
|---|---|---|
| [PROJECT_GUIDE.md](PROJECT_GUIDE.md) | 1 | Plain-language system guide |
| [ARCHITECTURE_WALKTHROUGH.md](ARCHITECTURE_WALKTHROUGH.md) | 1 | Diagrams and flows |
| [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) | 1 | Status register |
| [TROUBLESHOOTING.md](TROUBLESHOOTING.md) | 1 | Problems and fixes |
| [DOCUMENTATION_INDEX.md](DOCUMENTATION_INDEX.md) | 1 | This file |

### Data governance (added 2026-12-03)

| File | Class | Purpose |
|---|---|---|
| [DATASET_REGISTER.md](DATASET_REGISTER.md) | 1 | All datasets: source, licence status, integrity, use and limitations |
| [DATA_INGESTION_STATUS.md](DATA_INGESTION_STATUS.md) | 1 | Connected and unused ingestion code; proposed strategy (not approved work) |
| [STARTUP_GUIDE_WINDOWS.md](STARTUP_GUIDE_WINDOWS.md) | 1 | Windows start-up guide, demo checklist, working-today table (2026-12-03) |
| [V4FINBENCH_PROCESSING_PLAN.md](V4FINBENCH_PROCESSING_PLAN.md) | 4 | Dated plan for the V4FinBench preparation script; later implemented (see the progress log) |

### Academic material and research (added 2026-12-03)

| File | Class | Purpose |
|---|---|---|
| [academic/FINAL_PROJECT_REPORT.md](academic/FINAL_PROJECT_REPORT.md) | 1 | Final project report and 13-stage completion status |
| [academic/PRESENTATION_OUTLINE.md](academic/PRESENTATION_OUTLINE.md) | 1 | Slide outline and demonstration sequence |
| [academic/VIVA_PREPARATION.md](academic/VIVA_PREPARATION.md) | 1 | Likely questions with answers |
| [research/period-length-impact-study.md](research/period-length-impact-study.md), [research/period_length_study.py](research/period_length_study.py) | 4 | Diagnostic study of the period-length defect and its script; authorises no change |

### Architecture and contracts (`docs/01_architecture/`)

| File | Class | Notes |
|---|---|---|
| [api.md](01_architecture/api.md) | 1 (updated) | Frozen text plus corrections: 44 operations, deferred endpoints, stress-test status code, progress and SSE sections |
| [database.md](01_architecture/database.md) | 1 (updated) | Implementation notes added: 22 tables, migrations to 0006, status semantics |
| [architecture.md](01_architecture/architecture.md) | 5 (updated) | Status note: DB-backed SSE, frontend stack, single process, never-run Docker files |
| [agents.md](01_architecture/agents.md) | 5 (updated) | Status note: tools unconnected, fixed order, guardrails 11 and 13 |
| [testing.md](01_architecture/testing.md) | 5 (updated) | Verified test status added; "does not exist yet" items corrected |
| [requirements.md](01_architecture/requirements.md) | 5 (updated) | Verified status table appended |
| [risk-engine.md](01_architecture/risk-engine.md) | 5 (updated) | Status note: registry version is 3.0.0; §1a period basis, §1b cash runway and absent inputs |
| [simulation.md](01_architecture/simulation.md) | 5 (updated 2026-12-03) | Verified against `backend/simulation/`; partially outdated on two points (fixed 6% base rate, unused 200 bp funding premium), now noted at its end |
| [data.md](01_architecture/data.md) | 5 (updated 2026-12-03) | Verified against `backend/data_engine/`; partially outdated: source adapters are never called by the app, EDGAR import deferred, generator default 24 periods, ML minimum is 10 rows; noted at its end |
| [project-overview.md](01_architecture/project-overview.md) | 5 | Phase 1 overview; superseded by the README for current status |

### Security, operations, process

| File | Class | Notes |
|---|---|---|
| [SECURITY_AND_DATABASE_NOTES.md](SECURITY_AND_DATABASE_NOTES.md) | 1 (updated) | Admin statement corrected; Stage 4B/4C and audit findings added |
| [postman/README.md](postman/README.md) | 1 (updated) | Counts and execution status corrected |
| [postman/POSTMAN_TESTING_GUIDE.md](postman/POSTMAN_TESTING_GUIDE.md) | 6 | **Held-back file, empty (0 bytes), left untouched** |
| [development/project-artifact-protocol.md](development/project-artifact-protocol.md) | 4 | Accurate but historical working rules; commands, paths, ignore rules and referenced files checked 2026-12-03. The SHA-256 table of the raw datasets was **not** re-checked (datasets were deliberately not accessed) |

### Stage 3 machine-learning records (added 2026-12-03)

| Document | Class | Notes |
|---|---|---|
| [05_ml_engine/stage3-ml-evaluation-report.md](05_ml_engine/stage3-ml-evaluation-report.md) | 4 | Consolidated Stage 3 evidence, written before the gate audit |
| [05_ml_engine/m4-anomaly-evaluation-protocol.md](05_ml_engine/m4-anomaly-evaluation-protocol.md), [m4-protocol-freeze-record.md](05_ml_engine/m4-protocol-freeze-record.md) | 5 | Frozen evaluation protocol and its record |
| [05_ml_engine/m4-evaluation-report.md](05_ml_engine/m4-evaluation-report.md), [m4-post-hoc-notes.md](05_ml_engine/m4-post-hoc-notes.md) | 4 | Results of the single run, and notes written afterwards |
| [ml-engine/hgb-integration-blocker.md](ml-engine/hgb-integration-blocker.md), [ml-engine/xgboost-exclusion.md](ml-engine/xgboost-exclusion.md) | 1 | Accepted HGB blocker and XGBoost exclusion |
| [05_ml_engine/shap-check-protocol.md](05_ml_engine/shap-check-protocol.md), [shap-check-results.json](05_ml_engine/shap-check-results.json) | 5 | Check of the SHAP values: protocol fixed before the run, and its results |
| [05_ml_engine/shap-check-2-protocol.md](05_ml_engine/shap-check-2-protocol.md), [shap-check-2-results.json](05_ml_engine/shap-check-2-results.json) | 5 | Second SHAP check on new data, 2026-12-06: passed |
| [audits/STAGE3_GATE_AUDIT.md](audits/STAGE3_GATE_AUDIT.md) | 4 | Stage 3 gate audit: not passed 2026-12-03, passed on re-audit 2026-12-06 |

### Progress, audits and reports

| File | Class | Notes |
|---|---|---|
| [PROJECT_DEVELOPMENT_PROGRESS.md](PROJECT_DEVELOPMENT_PROGRESS.md) | 4 (updated) | Append-only dated log; reading note at the top and a final 2026-12-02 section; earlier entries intentionally unchanged |
| [development-log.md](development-log.md) | 4 | Original development log |
| [audits/M1-M8_PHASE_E_AUDIT.md](audits/M1-M8_PHASE_E_AUDIT.md), [audits/M8_P1_FINAL_AUDIT.md](audits/M8_P1_FINAL_AUDIT.md), [audits/POST_PHASE_E_M1-M8_REASSESSMENT.md](audits/POST_PHASE_E_M1-M8_REASSESSMENT.md) | 4 | Dated audits |
| [evidence/phases-a-c/README.md](evidence/phases-a-c/README.md) | 4 | Evidence for Phases A to C |
| [02_foundation](02_foundation/phase-report.md), [03_data-engineering](03_data-engineering/phase-report.md), [04_quantitative-risk](04_quantitative-risk/phase-report.md), [05_ml_engine](05_ml_engine/phase-report.md), [06_digital_twin](06_digital_twin/phase-report.md), [07_scenario_engine](07_scenario_engine/phase-report.md), [08_stress_testing](08_stress_testing/phase-report.md) (each `phase-report.md`) | 4 | Phase completion reports |
| [AI_BUSINESS_RISK_FULL_PROJECT_REPORT.md](AI_BUSINESS_RISK_FULL_PROJECT_REPORT.md), [PROJECT_AUDIT_REPORT.md](PROJECT_AUDIT_REPORT.md), [PROJECT_EXECUTIVE_SUMMARY.md](PROJECT_EXECUTIVE_SUMMARY.md) | 3 and 6 | **Held-back files, untouched.** Snapshots dated 2026-11-30 that overlap the README and contain claims that are now false (for example 756 tests with 11 failing, "no frontend", only health, auth and company endpoints, 2 migrations, 9 tables) plus machine-specific `file:///` links; **historical snapshots, do not rely on them** |

### Specifications and research (frozen)

| File | Class | Notes |
|---|---|---|
| [master-project-specification.md](master-project-specification.md) | 5 | Original specification; describes the intended design, including items later deferred |
| [00_research/phase-0-research.md](00_research/phase-0-research.md) | 5 | Phase 0 research |
| [ml-engine/model-comparison.md](ml-engine/model-comparison.md), [ml-engine/hgb-inference.md](ml-engine/hgb-inference.md), [ml-engine/feature-compatibility.md](ml-engine/feature-compatibility.md) | 5 | HGB is research only; checked against the imports (not used by the app or workflow) |
| [external-evaluation/](external-evaluation/external-financial-dataset-evaluation.md): evaluation, provenance and licensing, anomaly stability, ground truth, digital-twin validation, UCI benchmark plan and report | 5 | Research reports |
| [external-evaluation/WP2_V4FinBench_Protocol_Freeze_Proposal_draft5.md](external-evaluation/WP2_V4FinBench_Protocol_Freeze_Proposal_draft5.md), [external-evaluation/WP2_V4FinBench_Protocol_FREEZE_RECORD_draft5.md](external-evaluation/WP2_V4FinBench_Protocol_FREEZE_RECORD_draft5.md) | 5 | **Current frozen protocol (Draft 5, 2026-12-03)** and its freeze record, which supersedes the "NOT FROZEN" wording inside the protocol. Execution (PF-8) is not authorised |
| [external-evaluation/WP2_V4FinBench_Protocol_Freeze_Proposal_draft4.md](external-evaluation/WP2_V4FinBench_Protocol_Freeze_Proposal_draft4.md), [external-evaluation/WP2_V4FinBench_Protocol_FREEZE_RECORD.md](external-evaluation/WP2_V4FinBench_Protocol_FREEZE_RECORD.md) | 5 | **Historical:** Draft 4 (frozen 2026-12-02), preserved unchanged; superseded by Draft 5 for future execution |
| [assets/external-evaluation/README.md](assets/external-evaluation/README.md) | 5 | Figure notes |
| [../data/models/hgb_uci/README.md](../data/models/hgb_uci/README.md) | 5 | Research-only model artifact note |

**V4FinBench datasets and evidence are local only.** The two input files are in `data/raw/v4finbench/`, and the
preserved research evidence is in `data/raw/v4finbench/evidence/`, with its `README.md` and `MANIFEST.md`. All of
it is ignored by Git (which is why these paths are not linked here). **A fresh clone does not contain these files
and cannot reproduce the experiment.** Licensing and redistribution are **not cleared**: CC BY 4.0 is the licence
recorded by the research and was not re-checked, EMIS terms are unresolved, and the statements about
redistributing EMIS identifiers are inconsistent. See `data/raw/v4finbench/README.md` and section 15 of the
Draft 5 protocol.

## Not project documentation

Markdown files under `.claude/`, `.zcode/`, `Skills/`, `__agent__/`, `graphify-out/`, `.pytest_cache/` and
dependency folders belong to assistant tooling, caches or third-party packages. They are git-ignored or generated
and are not part of the project's documentation.

## Documentation consistency audit

Run on 2026-12-02 after the overhaul; method and results are in the final report of the documentation task. In short:
every relative link in the new and updated documents was checked by script; the endpoint list in the README and
`api.md` was compared with the generated OpenAPI document (39 operations); model, guardrail, explanation-layer and
scenario statements were checked against source; test counts are the figures re-run on that day; protected research
files were verified unchanged.

### Phase 3 verification (2026-12-03)

The Phase 2 gaps were closed: `simulation.md`, `data.md` and `project-artifact-protocol.md` were checked against the
source, the setup commands were executed against a disposable database, and every relative link, image reference and
anchor was re-checked. Two factual gaps were found: live runs supply no market
or macro data (at least 8 of 40 metrics unevaluable; documented, not fixed), and `pyproject.toml` omitted `email-validator`
(fixed on 2026-12-03 in Phase 4A). See
[DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md#known-defects-and-risks).

## Final classification (2026-12-03)

| Category | Files |
|---|---|
| **Current and verified** | `README.md`, `docs/STARTUP_GUIDE_WINDOWS.md`, `docs/PROJECT_GUIDE.md`, `docs/ARCHITECTURE_WALKTHROUGH.md`, `docs/DEVELOPMENT_STATUS.md`, `docs/TROUBLESHOOTING.md`, `docs/DOCUMENTATION_INDEX.md`, `docs/01_architecture/api.md`, `docs/01_architecture/database.md`, `docs/DATASET_REGISTER.md` (licences not re-checked online), `docs/DATA_INGESTION_STATUS.md` |
| **Current with limitations** | `docs/SECURITY_AND_DATABASE_NOTES.md` (no dependency scan or penetration test), `docs/postman/README.md` (newest requests never run), `docs/development/project-artifact-protocol.md` (dataset hashes not re-checked) |
| **Historical reference** | `docs/PROJECT_DEVELOPMENT_PROGRESS.md`, `docs/development-log.md`, `docs/development/README_archive_2026-12-02.md`, `docs/V4FINBENCH_PROCESSING_PLAN.md`, `docs/audits/M1-M8_PHASE_E_AUDIT.md`, `docs/audits/M8_P1_FINAL_AUDIT.md`, `docs/audits/POST_PHASE_E_M1-M8_REASSESSMENT.md`, `docs/evidence/phases-a-c/README.md`, `docs/02_foundation/phase-report.md`, `docs/03_data-engineering/phase-report.md`, `docs/04_quantitative-risk/phase-report.md`, `docs/05_ml_engine/phase-report.md`, `docs/06_digital_twin/phase-report.md`, `docs/07_scenario_engine/phase-report.md`, `docs/08_stress_testing/phase-report.md` |
| **Frozen specification or research** | `docs/master-project-specification.md`, `docs/00_research/phase-0-research.md`, `docs/01_architecture/architecture.md`, `agents.md`, `requirements.md`, `risk-engine.md`, `simulation.md`, `data.md`, `testing.md`, `project-overview.md`, `docs/ml-engine/` (3 files), `docs/external-evaluation/` (11 files, including the V4FinBench Draft 5 protocol and freeze record, current, and the Draft 4 pair, historical), `docs/assets/external-evaluation/README.md`, `data/models/hgb_uci/README.md` |
| **Deferred or incomplete** | No whole document. Deferred items are marked inside `docs/01_architecture/api.md` (`edgar-import`, `/scenarios/{id}/simulate`, `/simulations/{id}`, `/metrics`) and `docs/DEVELOPMENT_STATUS.md` |
| **Held back (untouched)** | `docs/AI_BUSINESS_RISK_FULL_PROJECT_REPORT.md`, `docs/PROJECT_AUDIT_REPORT.md`, `docs/PROJECT_EXECUTIVE_SUMMARY.md`, `docs/postman/POSTMAN_TESTING_GUIDE.md` (empty), and the non-Markdown files `audit_script.py`, `python.ipynb`, `setup_db.sql`, `verify_tables.py`, `write_report.py` |
