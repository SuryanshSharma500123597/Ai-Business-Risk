# Stage 3 (ML engine) completion-gate audit

## Re-audit, 2026-12-06: **PASSED**

**This section replaces the verdict below.** The text that follows is the 2026-12-03 audit, kept as
written. The re-audit was again done by the assistant that did the work, so it is **not independent**.

The one open item was SHAP verification. On 2026-12-06 the project owner chose a second check on new
synthetic companies. Its [rules](../05_ml_engine/shap-check-2-protocol.md) were written before the run,
and say that the closeness of the first run's values was already known.

| Check | First run (2026-12-03) | Second run (2026-12-06) |
|---|---|---|
| Seeds | 40001-40009 | 50001-50009 |
| Flagged months compared | 50 | 54 (minimum 40) |
| Months within all three limits | 50 of 50 | 54 of 54 |
| Largest difference (limit 25%) | 3.0% | 3.6% |
| Series skipped by the application | 1, counted as an error | none |
| Other errors | none | none |
| **Verdict by its own protocol** | **FAIL** (stands) | **PASS** |

The second run was made once: `python -m scripts.check_shap_attributions_v2 --run`
([results](../05_ml_engine/shap-check-2-results.json)). The SHAP code, model, features and generator are
the ones the first run used (fingerprints equal after normalising line endings).

| Gate item | Result on 2026-12-06 |
|---|---|
| SHAP: validated outputs | **PASS** (additivity, plus the second check) |
| Isolation Forest: all four rows | PASS: anomaly scoring functions, model, features and generator unchanged since the M4 evaluation |
| Condition of the "validated outputs" decision (section 2c) | still holds: detector off by default (`include_ml = False`; website box unticked) and described as experimental |
| HGB | accepted blocker unchanged; the later supervised bankruptcy research is [not integrated](../ml-engine/final-ml-completion/integration-decision.md) and a test checks that the application imports none of it |
| XGBoost | still excluded |
| Backend, full suite | 2,038 passed, 2 skipped (LightGBM not installed; one V4FinBench test needs its own interpreter), none deselected |
| Frontend | 142 passed; type check, lint and a production build (to a temporary folder) passed |
| Ruff (`backend`, `scripts`), mypy (283 files) | passed |
| Tracked results rewritten by the two UCI benchmark tests | no change |

**What this PASS does not mean.** The lenient reading of "validated outputs" claims nothing about real
companies. Both SHAP runs use synthetic data. A named driver can still be only rounding
([post-hoc notes](../05_ml_engine/m4-post-hoc-notes.md)). PostgreSQL was not verified. The open points
in section 8 remain. The audited working tree holds uncommitted changes, so the Stage 3 completion
commit is still to be made, on the owner's approval.

---

## Audit of 2026-12-03

Date: 2026-12-03 (M7 step 5). Code audited: commit `d5f1057` plus the uncommitted changes of M7 steps 3 and 4
(status documents and the company page caveat; no backend code). The audit was done by the same assistant that
did the work, so it is **not independent**.

**Updated the same day** after the owner approved a fix for the defect found in section 2. Only the rows that the
fix affects were reassessed; they describe the code with that fix, which is not committed.

**Updated again the same day** with the owner's two decisions: to run an independent check of the SHAP values
(section 2b), and what "validated outputs" requires (section 2c).

## Verdict: NOT PASSED

**Gate (roadmap wording):** "Every production ML component has reproducible inference, validated outputs, tests
and documented limitations."

The production ML components are the **Isolation Forest** and its **SHAP attribution**. The rolling rule is used
for evaluation only, HGB is not integrated, and XGBoost is excluded.

| # | What stops the gate | Result |
|---|---|---|
| 1 | SHAP calculations: the independent check's verdict is FAIL, although every month it compared was within its limits (section 2b). This leaves "Verify SHAP calculations" and SHAP's "validated outputs" open | NOT VERIFIED |

The audit first also recorded a **FAIL**: SHAP attributions were not reproducible when two were computed at the
same time. That is fixed (section 2).

Results use three values. **PASS:** direct evidence supports the requirement. **FAIL:** direct evidence shows it
is not met. **NOT VERIFIED:** there is not enough evidence either way, or the work was not done.

## 1. Gate criteria by production component

| Requirement | Evidence | Result | Remaining gap |
|---|---|---|---|
| Isolation Forest: reproducible inference | [test_ml_models.py](../../backend/tests/unit/test_ml_models.py) repeat fit; [test_ml_run_metadata.py](../../backend/tests/agents/test_ml_run_metadata.py) same input, same findings and fingerprint; [golden test](../../backend/tests/golden/test_ml_goldens.py); this audit: 24 concurrent fit-and-score calls identical to the serial result | PASS | Checked on one machine and environment only. Attributions are the separate row below |
| Isolation Forest: validated outputs | Score bounds, threshold share and golden outputs are tested; [M4](../05_ml_engine/m4-evaluation-report.md) measured detection on synthetic data | PASS | By the owner's decision (section 2c). No validation on real company data; holds only while the detector is experimental and off by default |
| Isolation Forest: tests | Unit, property, golden, agent and API tests (section 6) | PASS | No PostgreSQL run |
| Isolation Forest: documented limitations | [Stage 3 report §1, §4](../05_ml_engine/stage3-ml-evaluation-report.md), [phase report §8](../05_ml_engine/phase-report.md) | PASS | Some older statements are out of date (section 8) |
| SHAP: reproducible inference | Serial repeats and, after the fix, concurrent calls are identical (section 2); [regression test](../../backend/tests/unit/test_ml_explain.py) | PASS | FAIL before the fix. Checked on one machine, within one process |
| SHAP: validated outputs | Additivity to the model output within 1e-6; independent check (section 2b) | NOT VERIFIED | The check did not pass. Synthetic companies can also show drivers that are only rounding ([post-hoc notes](../05_ml_engine/m4-post-hoc-notes.md)) |
| SHAP: tests | [test_ml_explain.py](../../backend/tests/unit/test_ml_explain.py), [test_ml_explanations_m2.py](../../backend/tests/agents/test_ml_explanations_m2.py), [test_api_explanations.py](../../backend/tests/integration/test_api_explanations.py) | PASS | |
| SHAP: documented limitations | [Stage 3 report §2](../05_ml_engine/stage3-ml-evaluation-report.md), [status register](../DEVELOPMENT_STATUS.md) | PASS | The Stage 3 report was written before the concurrency finding |

## 2. The concurrency finding

**Found by this audit, then fixed.** As audited, [explain.py](../../backend/ml_engine/explain.py) saved NumPy's
global random state, seeded it, ran `PermutationExplainer`, which draws from that global generator, and restored
the state. Nothing stopped another thread doing the same in between. The application runs analyses as background
tasks, which execute on a thread pool, so two analyses with ML on could reach this code at once.

### Before the fix

Measured on the test suite's synthetic company, calling the application's `attribute_row`:

| Condition | Attributions that differ from the serial result |
|---|---|
| Serial repeat | 0 |
| One worker thread | 0 |
| Four threads taking turns under a lock | 0 |
| Two threads, and four threads | every call (48 of 48 each) |

In two runs the largest difference in one attribution was 3.7e-4, and the five largest drivers changed order or
membership in 4 to 7 of 48 calls. All calls still reported `shap_permutation`, so nothing signals the change.
From the code, flags and scores do not depend on the explainer; Isolation Forest fit and scoring stayed identical
under concurrency. **Not measured:** the effect through two simultaneous HTTP requests.

### The fix

A module-level lock now covers saving, seeding, explaining and restoring the generator. No seed, setting or
method changed.

| Check after the fix | Result |
|---|---|
| New test `test_concurrent_attributions_match_the_serial_ones` | Failed before the lock; passed five times in a row after it |
| The reproduction below, with 1, 2 and 4 threads | 0 of 48 differ in each |
| One-at-a-time attributions for 17 rows, before and after | Identical |
| Golden test | Unchanged, passes |

**Consequences and limits.** Explanations in one process now run one at a time (about 0.5 s per flagged period on
this machine), so concurrent analyses can wait for each other. The lock does not protect against other code using
NumPy's global generator; none was found in `backend/` or `scripts/`. Analyses stored while two ran at once may
hold attributions that a rerun would not reproduce exactly; stored results were not examined or changed.

### Reproduction

Before the fix every concurrent call differed. To run the comparison, save this as a file and pipe it to `python -B -` from the repository root:

```python
from concurrent.futures import ThreadPoolExecutor

from backend.agents.nodes import orchestration
from backend.ml_engine.explain import attribute_row
from backend.ml_engine.features import build_feature_frame
from backend.ml_engine.models import fit_isolation_forest
from backend.tests.agents.test_ml_anomaly_node import _dataset

periods = _dataset().periods
frame, _ = orchestration._impute_undefined_leverage(build_feature_frame(periods), periods)
scored = frame.dropna().reset_index(drop=True)
model = fit_isolation_forest(frame)
rows = list(range(6))
serial = {r: attribute_row(model, scored, r).values for r in rows}
for workers in (1, 2, 4):
    with ThreadPoolExecutor(max_workers=workers) as pool:
        got = list(pool.map(lambda r: (r, attribute_row(model, scored, r).values), rows * 8))
    print(workers, "threads:", sum(v != serial[r] for r, v in got), "of", len(got), "differ")
```

## 2b. Independent check of the SHAP values

The owner approved running it with three pass limits. The [protocol](../05_ml_engine/shap-check-protocol.md) was
written before the run; the reference estimator ([script](../../scripts/check_shap_attributions.py)) uses no SHAP
code and was first tested against exact values. Run once; [results](../05_ml_engine/shap-check-results.json).

| Measure | Result |
|---|---|
| Series | 18 (9 synthetic companies, with and without an injection) |
| Flagged months compared | 50 |
| Months within all three limits | 50 of 50 |
| Largest difference, as a share of the month's largest reference value | 3.0% (limit 25%); median 1.2% |
| Same five top features; same order too | 48 of 50; 41 of 50 |
| Reference's largest standard error, same share | 0.19% |
| Series with an error | 1: seed 40009 without injection, detection skipped |
| **Verdict by the protocol** | **FAIL** |

**Why it failed.** That company (services and software, stressed) has no `debt_to_equity` value in 9 of its 24
periods, which leaves 9 complete rows. The application needs 10, so it skipped detection, as designed, and there
were no attributions to compare.

**How to read it.** No compared value was outside any limit. The verdict is still FAIL: the protocol says an error
in any series means the check does not pass, and the script treats a skipped series as an error. That rule was
added when the protocol was written. It was **not** among the three limits in the wording the owner approved, and
it did not allow for a legitimate skip. It has not been changed, and the check has not been rerun.

It shows agreement with the model on synthetic data. It does not show that a driver is meaningful: a difference
that is only rounding can still be named. The run used commit `d5f1057` with the protocol, script and `explain.py`
uncommitted; their SHA-256 values are in the results file.

## 2c. Owner decision on "validated outputs"

Decided by the owner on 2026-12-03, in these words: "Tested computation plus the synthetic evaluation counts, only
while Isolation Forest stays experimental and off by default. Recorded as your decision. It is a lenient reading
and claims nothing about real companies."

Applied to the Isolation Forest row in section 1. If the detector stops being experimental or is on by default,
that row must be assessed again. SHAP's outputs depend on its computation being verified, so that row follows
section 2b. The decision does not make any synthetic result a production validation.

## 3. Roadmap tasks

### 3.1 Isolation Forest

| Requirement | Evidence | Result | Remaining gap |
|---|---|---|---|
| Verify model loading and inference | [test_ml_train.py](../../backend/tests/unit/test_ml_train.py) save and load round trip, schema mismatch rejected; node, API and golden tests for inference | PASS | The application loads no saved model: it fits per run. The offline loader does not check the file's checksum |
| Verify feature preparation | [test_ml_features.py](../../backend/tests/unit/test_ml_features.py), golden test | PASS | |
| Verify anomaly scores and threshold behaviour | [test_ml_models.py](../../backend/tests/unit/test_ml_models.py) bounds, rank consistency, flag share, rate range; golden test | PASS | Scores depend on the batch; they are not probabilities |
| Verify missing-feature handling | [test_ml_anomaly_node.py](../../backend/tests/agents/test_ml_anomaly_node.py): too few rows, missing debt, substituted leverage | PASS | |
| Verify model metadata and versioning | [test_ml_run_metadata.py](../../backend/tests/agents/test_ml_run_metadata.py) (M1, `9a177fa`) | PASS | Model version is a constant changed by hand |
| Verify reproducibility | Repeat-fit, same-input and golden tests; concurrency check above | PASS | Flags, scores and, after the fix, attributions. Other machines not checked |
| Verify integration with the main risk-analysis workflow | [test_api_analyses.py](../../backend/tests/integration/test_api_analyses.py): completed, skipped and failed runs; ML on or off leaves the composite unchanged ([test](../../backend/tests/unit/test_xgboost_not_in_application.py)); browser walk-through in the Stage 1 audit | PASS | SQLite only |

### 3.2 SHAP explainability

| Requirement | Evidence | Result | Remaining gap |
|---|---|---|---|
| Verify SHAP calculations | Additivity per flagged row, estimator type, stable after other random-number use; independent check (section 2b): 50 of 50 months within limits | **NOT VERIFIED** | The check's verdict is FAIL because one series had no attributions. Needs the owner's decision (section 9) |
| Connect anomaly explanations to actual model outputs | Base value plus attributions equals the model's decision value for each flagged row | PASS | |
| Display important contributing features | Overview "Top drivers" and Explanations table; M2 browser check recorded in the [post-hoc notes](../05_ml_engine/m4-post-hoc-notes.md); [startup guide](../STARTUP_GUIDE_WINDOWS.md) observation | PASS | No automated test asserts driver names on screen; not viewed again in this audit |
| Ensure explanations correspond to the correct prediction | Each period carries its own row's drivers; API explanation layer matches the anomaly list | PASS | Concurrent calls are covered by the fix in section 2 |
| Handle unsupported or unavailable explanations honestly | Fallback without direction, failed explanation keeps the flag, stored results without a method, [anomalies.test.tsx](../../frontend/src/anomalies.test.tsx) | PASS | Failed and fallback screens never seen in a browser. Rounding-only drivers are not flagged to the user |

### 3.3 Statistical baselines

| Requirement | Evidence | Result | Remaining gap |
|---|---|---|---|
| Verify rolling Z-score | [test_ml_rule_baseline.py](../../backend/tests/unit/test_ml_rule_baseline.py), hand calculations (M3, `76b74fb`) | PASS | |
| Verify IQR-based anomaly detection | Same file, both limits | PASS | |
| Compare baseline results with Isolation Forest | [M4 report](../05_ml_engine/m4-evaluation-report.md), [raw results](../05_ml_engine/m4-results.json) | PASS | Synthetic data only; Isolation Forest saw later periods and the rule did not |
| Document the evaluation methodology and limitations | [Frozen protocol](../05_ml_engine/m4-anomaly-evaluation-protocol.md), [freeze record](../05_ml_engine/m4-protocol-freeze-record.md), [Stage 3 report §4](../05_ml_engine/stage3-ml-evaluation-report.md) | PASS | The post-hoc diagnostic script is not in the repository |

### 3.4 HGB integration

The deliverable allows "HGB integration or a documented, explicitly approved blocker". The owner accepted the
[blocker](../ml-engine/hgb-integration-blocker.md) on 2026-12-03 (`89c54fb`). The integration tasks it replaces
are listed as not done; they do not block the gate, and nothing here resolves them.

| Requirement | Evidence | Result | Remaining gap |
|---|---|---|---|
| Audit the existing HGB research artifact | Blocker record, [feature compatibility](../ml-engine/feature-compatibility.md), [model comparison](../ml-engine/model-comparison.md) | PASS | A documentary audit; the artifact was not loaded here |
| Resolve the 94-feature research schema versus the application's 27-feature schema | Not done | NOT VERIFIED | Covered by the accepted blocker |
| Establish a legitimate feature mapping or an approved retraining methodology | Not done | NOT VERIFIED | Covered by the accepted blocker |
| Obtain approval before changing the frozen research protocol | No change was made | PASS | PF-8 stays unauthorised |
| Implement the approved inference and integration approach | Not done | NOT VERIFIED | Covered by the accepted blocker |
| Add model metadata, persistence and tests | Not done for application use | NOT VERIFIED | Covered by the accepted blocker |
| Verify real inference through the main analysis workflow | Not done | NOT VERIFIED | Covered by the accepted blocker |
| Never zero-fill missing features, fabricate mappings or silently modify the research methodology | [test_hgb_not_in_application.py](../../backend/tests/unit/test_hgb_not_in_application.py): the application never calls HGB | PASS | Limits of the test are in the blocker record |

### 3.5 XGBoost

| Requirement | Evidence | Result | Remaining gap |
|---|---|---|---|
| Keep existing XGBoost research and comparison results documented | [Exclusion record](../ml-engine/xgboost-exclusion.md) (`d5d4294`); earlier research text kept | PASS | The roadmap wording assumes results exist. **None do:** XGBoost was never installed or evaluated |
| Do not add XGBoost to the production analysis graph | [test_xgboost_not_in_application.py](../../backend/tests/unit/test_xgboost_not_in_application.py) | PASS | |
| Do not make production risk scores depend on XGBoost | Same file: import trace and run | PASS | |

## 4. Deliverables

| Requirement | Evidence | Result | Remaining gap |
|---|---|---|---|
| Tested Isolation Forest integration | Section 3.1 | PASS | |
| SHAP explanations | Delivered and displayed (section 3.2) | PASS | Delivery only; verification of the calculations is open (section 2b) |
| Statistical baseline comparisons | Section 3.3 | PASS | |
| HGB integration or a documented, explicitly approved blocker | Accepted blocker | PASS | |
| Model evaluation report | [Stage 3 evaluation report](../05_ml_engine/stage3-ml-evaluation-report.md) (`d5f1057`) | PASS | |

## 5. Status documents and company page caveat (M7 steps 3 and 4)

- Status register, README, project guide, documentation index and progress log corrected. Not committed.
- The [company page](../../frontend/src/pages/CompanyPage.tsx) caveat now states the earlier fixture result, the M4
  result and the rule's higher recall, that both methods flagged something in every clean series, synthetic data
  only, experimental and off by default, and that a flag is not proof of financial distress. Only text changed. It
  was not viewed in a browser.

## 6. Checks

| Check | When | Result |
|---|---|---|
| Targeted ML backend tests (17 files) | This audit | 229 passed |
| Frontend tests for the changed page and anomaly screens (`App`, `stage3a`, `anomalies`) | This audit | 38 passed |
| TypeScript, ESLint | This audit | Passed |
| Concurrency checks (section 2) | This audit, before the fix | SHAP differed; Isolation Forest identical |
| Backend tests that could be affected (agents, golden, property, integration, ML and related unit tests) | After the fix | 1,059 passed |
| Ruff (`backend`, `scripts`), mypy (253 source files) | After the fix | Passed |
| Tests of the SHAP check's reference, limits and cases | Before the check ran | 4 passed |
| Ruff, mypy (254 source files) | Before the check ran | Passed |
| Independent SHAP check (section 2b) | Run once | 50 of 50 months within limits; verdict FAIL |
| Full backend suite | M7 step 1, `d5d4294` | 1,833 passed, 2 skipped, 2 deselected |
| Full frontend suite | M7 step 1, before the caveat change | 97 passed |
| Ruff, mypy | M7 step 1 | Passed |

Since the full backend run, application code has changed only in `explain.py` (the lock); a test file was edited,
and the check's script and test were added. The full suite was not rerun after those changes. M4 was not rerun.

## 7. Not verified

- **PostgreSQL.** Not verified; the concurrency tests in the suite ran against SQLite files.
- **Two deselected tests**, `test_real_benchmark_beats_no_skill` and `test_real_benchmark_split_balance`: they
  rewrite a tracked results file. Their assertions are unchecked. They concern the HGB research benchmark, not a
  production component.
- **Two skipped V4FinBench tests** (protocol interpreter with `-I`; `pyarrow` not installed): research data
  preparation, not a production component.
- **Real company data:** no detection or attribution result exists.
- Other machines or library versions, a browser view of this change, the frontend production build, Postman and
  Docker.

## 8. Other open points (recorded, not changed)

| Point | Detail |
|---|---|
| Rounding-only columns | Their effect on Isolation Forest, and on the M4 verdict, is unknown |
| Phase report §6, §12, §14, §22, §23 | Statements that are out of date or narrower than they read; §12 does not mention concurrent calls or the later fix |
| `_shap_row` docstring | Says "Exact SHAP row attribution"; the values are approximate |
| Feature compatibility §5 | Describes the application requesting HGB inference, which it never does |
| HGB loader | No checksum check before unpickling (blocker 5) |
| M4 report | Does not link the post-hoc notes |
| Troubleshooting guide | Still says 94 frontend tests |

## 9. What would be needed to pass

1. **The owner decides how the SHAP check's outcome counts.**
   - Accept the 50 compared months as verification, recorded as a deviation from the protocol's error rule. The
     rule would be set aside after seeing results, and the record must say so.
   - Or approve a second run on companies with new seeds, with the same three limits and the treatment of skipped
     series written down beforehand, reported as a rerun with both results. The companies would be unseen, but how
     close the values were in the first run is already known.
   - Or leave it NOT VERIFIED, and Stage 3 stays NOT PASSED.
2. Run this audit again, with the full test suites.
