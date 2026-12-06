# Stage 3 ML engine: evaluation report

Written 2026-12-03 (Stage 3 M7, Step 2). It gathers evidence already recorded for milestones M1 to M7 Step 1.
No experiment was rerun and no metric was recalculated for it.

**This is not the Stage 3 completion-gate audit, and the Stage 3 gate has not passed.** Nothing here shows that
any ML component has passed production validation. Every detection result below comes from synthetic data, and
an anomaly is not financial distress.

## Summary

| Component | Role now | Evidence | Main limit |
|---|---|---|---|
| Isolation Forest | The application's only anomaly detector. Experimental, off by default | M1 to M4 | Synthetic data only |
| SHAP attribution | Names the top drivers of each flag | M2 | Approximate; synthetic companies can show rounding-only drivers |
| Rolling Z-score / IQR rule | Comparator for evaluation only; the application does not run it | M3, M4 | Flags a large share of periods |
| HistGradientBoosting (HGB) | Research model, not integrated | M5 blocker, accepted | Features cannot be mapped to the application |
| XGBoost | Excluded from scope | M6 record | Never installed or evaluated; no results |

| Milestone | Commit |
|---|---|
| M1 run metadata and failure handling | `9a177fa` |
| M2 attribution-method labels | `b269203` |
| M3 rule validation | `76b74fb` |
| M4 protocol, script, results | `ecfe625`, `bc3e9e7`, `3b3c98b` |
| M5 HGB blocker | `89c54fb` |
| M6 XGBoost exclusion | `d5d4294` |

M1 to M3 have no milestone reports of their own. Their evidence is the commits, the tests named below and the
dated notes in the [Phase 5 report](phase-report.md).

## 1. Isolation Forest

### 1.1 Execution path in the application

1. A request carries `include_ml`. It is **false by default** in the API schema, the run configuration and the
   user interface. It is the only ML choice: there is no model selection.
2. In the analysis graph, the `ml_anomaly` node
   ([orchestration.py](../../backend/agents/nodes/orchestration.py)) runs after the macro step and before the
   aggregator.
3. The node builds the 27-feature monthly frame ([features.py](../../backend/ml_engine/features.py)). Where
   EBITDA is zero or negative and debt is known, it sets `debt_to_ebitda` to the sentinel 999.
4. With fewer than 10 complete rows it skips detection.
5. It fits an Isolation Forest **on that company's own complete rows**
   ([models.py](../../backend/ml_engine/models.py)): 200 trees, `max_samples` auto, `max_features` 1.0, seed 42,
   median/IQR scaling. No saved model is loaded.
6. A period is flagged when its negated decision value reaches the threshold for an expected flag rate of 4/24.
7. Each flagged period gets up to five drivers (section 2).
8. Results are returned by `GET /analyses/{id}/anomalies`.

The node writes only the `ml` field and its own guardrail events. It does not feed the composite risk score.

Two properties follow from the design:

- About one sixth of the fitted periods are flagged whether or not anything is wrong.
- The score is a rank between 0 and 1, **not a probability** and not calibrated. It depends on the batch being
  scored ([phase report §8](phase-report.md)). Detection reviews a finished series: a period is judged using
  later periods too.

### 1.2 Run metadata, failures and safe degradation (M1)

Each completed run records: model, model version, feature schema version, feature count, library version,
number of trees, `max_samples`, `max_features`, seed, expected anomaly rate, threshold, total and scored
periods, unscored periods with their reason, periods with the substituted value, and a fingerprint of the
input. Analyses stored before 2026-12-03 have no run metadata.

| Situation | Behaviour |
|---|---|
| Too few complete rows | Skipped, with the reason; the analysis completes |
| Some periods lack a base ratio | Those periods are not scored; this is recorded |
| EBITDA zero or negative, debt known | Sentinel substituted; this is recorded |
| Explanation fails | The flag is kept without drivers; this is recorded |
| Detection fails | Only the error type is recorded; no ML result; the analysis completes |

The API reports `not_requested`, `completed`, `skipped` or `failed`. The analysis overview page shows a failed
or skipped reason, "Explanation unavailable" and the unscored count.

Checked by [test_ml_run_metadata.py](../../backend/tests/agents/test_ml_run_metadata.py) and
[test_ml_anomaly_node.py](../../backend/tests/agents/test_ml_anomaly_node.py), including: the same input gives
the same findings and fingerprint; a failed model leaves the composite score unchanged; paused and resumed runs
keep the metadata; old stored findings still load. A separate check in
[test_xgboost_not_in_application.py](../../backend/tests/unit/test_xgboost_not_in_application.py) found the
composite score equal with ML on and off on one synthetic path.

**Not seen:** the M2 failed and fallback screens were not viewed in a browser.

### 1.3 Evaluation results and status

The M4 comparison is in section 4. An earlier in-sample result is in section 3.3.

**Isolation Forest remains experimental and off by default.** The M4 verdict changes nothing in the
application.

## 2. SHAP attribution (M2)

### 2.1 Two methods, labelled

| Label | What it is | Direction |
|---|---|---|
| `shap_permutation` | A seeded sampling estimate of Shapley values, so **approximate** | Available |
| `permutation_importance` | The fallback: the size of the change in the decision value when a feature's values are shuffled | Not available |

The primary path ([explain.py](../../backend/ml_engine/explain.py)) calls `shap.Explainer` on the model's
decision function, with at most 50 background rows and seed 42. With shap 0.52.0 this resolves to
`PermutationExplainer`, not TreeSHAP. Each row is checked: base value plus attributions must equal the decision
value within 1e-6. If SHAP is unavailable, fails, returns non-finite values or fails the check, the fallback is
used. It is not a Shapley method.

**Exact additivity is not exact attribution.** The [phase report §11](phase-report.md) records that values
differ between sampling seeds by up to about 2.2e-4, and that TreeSHAP misses the additivity check on the
pinned fixture model by 4.498977.

### 2.2 Direction

Only `shap_permutation` values have a direction: a negative attribution is reported as pushing toward
anomalous, otherwise toward normal. Fallback and unrecorded methods report `not_available`. Direction is shown
by the explanations service, not by the `/anomalies` endpoint.

### 2.3 What the application states with explanations

- Feature values are not stored with the attributions, and no second method is run to cross-check them.
- `shap_permutation` values are approximate; the fallback has no direction.
- Attributions explain the model's output, not the business cause.

Before M2 the primary method was labelled `shap_exact`. The external experiment script keeps that label so its
stored results stay comparable; it does not mean the values are exact.

Checked by [test_ml_explanations_m2.py](../../backend/tests/agents/test_ml_explanations_m2.py) and
[anomalies.test.tsx](../../frontend/src/anomalies.test.tsx).

### 2.4 Rounding noise in synthetic company explanations

**Post-hoc observation, not an evaluation result** ([M4 post-hoc notes](m4-post-hoc-notes.md)). In the M2
browser check (seed 1001, 24 months, no injection), the first flagged period listed `ccc`, `dso`,
`dso_rollvol`, `operating_margin_rollvol` and `debt_to_ebitda` as top drivers. In data generated directly with
the same seed and settings, all of these except `operating_margin_rollvol` vary only by floating-point
rounding. The application's stored copy of that company was not examined, and this was not checked on real or
manually entered data.

**So an anomaly explanation for a synthetic company can name differences that are only rounding.**

## 3. Rolling Z-score and IQR rule (M3)

### 3.1 Behaviour

[baseline.py](../../backend/ml_engine/baseline.py):

| Setting | Value |
|---|---|
| History | The previous 12 periods only; never the current or later ones |
| Minimum history | 8 earlier values in a column; missing values do not count |
| Z-score limit | 3.0 or more |
| IQR limit | Below Q1 - 1.5·IQR or above Q3 + 1.5·IQR, only when the IQR is above zero |
| Period flag | Any column meets either limit |
| Period score | The largest absolute Z-score |

It is used for evaluation only. The application shows no signal from it.

### 3.2 Validation against hand calculation

[test_ml_rule_baseline.py](../../backend/tests/unit/test_ml_rule_baseline.py) checks hand-calculated flags and
scores, the Z threshold, both IQR limits, the 8-value minimum, the 12-period window, missing values, constant
history, one unusual column, period ordering and the absence of future data, including the feature-building
step. The rule and its thresholds did not change.

This shows that the code computes the rule as stated. It does not show that the rule detects well.

### 3.3 Known limitations

- **False flags.** One unusual column out of 27 flags a period. On 2000 rows of independent random numbers,
  83% of eligible periods were flagged ([phase report §6](phase-report.md)). M4 later measured it on clean
  synthetic company series (section 4). It has not been measured on real company data.
- **Constant history.** A jump after a perfectly constant history is never flagged. A history that differs
  only by rounding is treated as real spread (section 4.5).
- **Ranking.** The score holds the Z-score only. A period flagged by the IQR test alone can rank below an
  unflagged period, so PR-AUC does not fully represent the rule's flags.

An **earlier, separate** in-sample result on one 24-period synthetic company with 4 injected periods
([phase report §10](phase-report.md)) favoured the rule on ranking:

| Measure | Isolation Forest | Rule |
|---|---|---|
| ROC-AUC | 0.9000 | 0.9500 |
| PR-AUC | 0.5250 | 0.8304 |
| Precision | 0.5714 | 0.3636 |
| Recall | 1.0000 | 1.0000 |
| F1 | 0.7273 | 0.5333 |
| False-positive rate | 0.1500 | 0.3500 |

Its verdict was `baseline_wins_or_tie`. It used different data from M4 and both results stand as records of
their own data.

## 4. M4 comparison: Isolation Forest against the rule

Records: [frozen protocol](m4-anomaly-evaluation-protocol.md),
[freeze record](m4-protocol-freeze-record.md), [evaluation report](m4-evaluation-report.md),
[raw results](m4-results.json), [post-hoc notes](m4-post-hoc-notes.md).

### 4.1 Design

- 90 synthetic companies (3 sectors, 3 health states, 10 replicates), seeds 20001 to 20090.
- Each company in 7 scenarios: clean, and margin collapse, receivable spike and cost explosion at two
  strengths each. One injection of 3 months per scenario.
- 36-month series are the primary analysis; 24-month series are supporting. 630 series for each length.
- Measured periods: month 9 onwards with a complete feature row.
- Intervals: 95% percentile, 10,000 paired bootstrap resamples of companies, seed 42.
- Neither method was tuned.
- The protocol was frozen before the run (SHA-256
  `af778026f82eaca9cff8b89b2acfcbc793eb928acdbcdd0d936262077881b23c`). It was **not blind**: the earlier fixture
  result and the 83% figure had been seen.
- Run once on 2026-12-03 at commit `bc3e9e7ffa261482901de17d535ffa98feea6fb4`. No series failed. No
  deviations; six clarifications, recorded before the run.
- Versions: Python 3.12.10, numpy 2.5.3, pandas 3.0.6, scikit-learn 1.9.1.

**The methods do not see the same information.** Isolation Forest is fitted on the whole series and sees later
periods; the rule uses earlier periods only.

### 4.2 Primary result: 36 months

630 series, 0 failed. Periods removed from month 9 onwards for an incomplete row: 187, of which labelled: 3.
Share of labelled periods in injected series: 0.108. Difference is Isolation Forest minus rule.

| Injected series | Isolation Forest | Rule | Difference (95% interval) |
|---|---|---|---|
| precision | 0.604 (n=540) | 0.165 (n=540) | 0.439 [0.428, 0.450] |
| recall | 0.972 (n=540) | 0.999 (n=540) | -0.027 [-0.040, -0.016] |
| f1 | 0.743 (n=540) | 0.282 (n=540) | 0.461 [0.450, 0.473] |
| fpr | 0.078 (n=540) | 0.629 (n=540) | -0.551 [-0.570, -0.532] |
| pr_auc | 0.956 (n=540) | 0.642 (n=540) | 0.315 [0.293, 0.335] |
| event_detected | 1.000 (n=540) | 1.000 (n=540) | 0.000 [0.000, 0.000] |
| delay_months | 0.000 (n=540) | 0.000 (n=540) | 0.000 [0.000, 0.000] |
| false_flags_after_share | 0.435 (n=540) | 0.101 (n=540) | 0.334 [0.304, 0.366] |

| Clean series | Isolation Forest | Rule | Difference (95% interval) |
|---|---|---|---|
| flagged_share | 0.164 (n=90) | 0.671 (n=90) | -0.508 [-0.529, -0.487] |
| any_flag | 1.000 (n=90) | 1.000 (n=90) | 0.000 [0.000, 0.000] |

`fpr` is the false-positive rate. `flagged_share` is the share of eligible periods flagged on series with no
injection. `false_flags_after_share` is the share of false flags that fall in the 2 months after the injection.

### 4.3 Supporting result: 24 months

630 series, 0 failed. Periods removed: 95, of which labelled: 1. Share of labelled periods: 0.190.

| Injected series | Isolation Forest | Rule | Difference (95% interval) |
|---|---|---|---|
| precision | 0.866 (n=540) | 0.315 (n=540) | 0.550 [0.525, 0.575] |
| recall | 0.844 (n=540) | 0.999 (n=540) | -0.155 [-0.183, -0.128] |
| f1 | 0.853 (n=540) | 0.474 (n=540) | 0.378 [0.349, 0.406] |
| fpr | 0.030 (n=540) | 0.546 (n=540) | -0.516 [-0.546, -0.486] |
| pr_auc | 0.919 (n=540) | 0.784 (n=540) | 0.136 [0.113, 0.159] |
| event_detected | 0.993 (n=540) | 1.000 (n=540) | -0.007 [-0.017, 0.000] |
| delay_months | 0.039 (n=536; 4 not defined) | 0.000 (n=540) | 0.039 [0.015, 0.067] |
| false_flags_after_share | 0.463 (n=175; 365 not defined) | 0.248 (n=540) | 0.215 [0.102, 0.322] |

| Clean series | Isolation Forest | Rule | Difference (95% interval) |
|---|---|---|---|
| flagged_share | 0.164 (n=90) | 0.619 (n=90) | -0.455 [-0.484, -0.426] |
| any_flag | 1.000 (n=90) | 1.000 (n=90) | 0.000 [0.000, 0.000] |

A measure that is not defined for a series is left out of that method's average, so the two averages of
`delay_months` and `false_flags_after_share`, and their difference, can cover different series.

### 4.4 Verdict and how to read it

**Frozen protocol verdict: Isolation Forest better.** The condition was fixed in advance: the 36-month
intervals for the F1 and PR-AUC differences both entirely above 0, and a share of flagged periods on clean
series not higher than the rule's.

**Measured**, beyond the verdict:

- The rule had **higher recall** than Isolation Forest at both lengths.
- Isolation Forest had the higher `false_flags_after_share` at both lengths.
- Every clean series had at least one flag from both methods.
- By scenario (descriptive only), Isolation Forest's lowest F1 and PR-AUC were in the mild receivable
  scenario: 0.696 and 0.866 at 36 months, 0.668 and 0.778 at 24 months.

**Interpretation limits.** This is **not evidence of real-world superiority**.

- The anomalies are simple step changes made by this project's own generator.
- Three anomaly types, one at a time, one length of 3 months.
- No real company data.
- Isolation Forest saw later periods; the rule did not.
- Isolation Forest's clean-series share, near one sixth, follows from its design.
- The rule's PR-AUC does not fully represent its IQR-only flags.
- A good result here does not remove the experimental label.

### 4.5 Post-hoc diagnostic: rounding-only feature columns

**Not part of the frozen protocol; written after the results were seen. It changes no figure and no verdict.**
Source: [post-hoc notes](m4-post-hoc-notes.md).

On nine clean 36-month series (seeds 30001 to 30009, not the protocol's seeds; 249 eligible periods),
`gross_margin`, `dso`, `dio`, `dpo`, `ccc`, `gross_margin_delta`, `dso_delta`, `gross_margin_rollvol` and
`dso_rollvol` varied only by rounding in 9 of 9 series, and `debt_to_ebitda` in 6 of 9.

| For the rule, on these nine series | Value |
|---|---|
| Share of eligible periods flagged | 0.631 |
| Share of flagged periods flagged only by rounding-only columns | 0.204 |
| Share of all column breaches from rounding-only columns | 0.248 |
| Share of eligible periods flagged if those breaches are ignored | 0.502 |

The effect on F1 and PR-AUC was **not measured**, Isolation Forest's handling of these columns was not
examined, and it is not known whether the verdict would hold on data without them.

The script used for this diagnostic is not in the repository, so it cannot be reproduced from the repository
alone.

## 5. HistGradientBoosting (HGB)

HGB is **not integrated**. The [HGB integration blocker](../ml-engine/hgb-integration-blocker.md) was accepted
by the owner on 2026-12-03:

1. The model takes 94 features of Taiwanese companies; the application builds 27.
2. No mapping between them is established: 0 of the 94 columns is shown to equal an application quantity.
3. There is no labelled dataset for which the application can compute features.
4. The V4FinBench experiment is not authorised. **PF-8 remains unauthorised.**
5. The loader unpickles the model file without checking its hash.

Accepting the blocker resolves none of these and authorises no training or experiment. HGB stays in scope for
eventual integration. Its research results are in [model comparison](../ml-engine/model-comparison.md) and do
not establish production readiness. Application non-use is checked by
[test_hgb_not_in_application.py](../../backend/tests/unit/test_hgb_not_in_application.py), within the limits
the blocker record states.

## 6. XGBoost

XGBoost is **excluded from the current scope** ([exclusion record](../ml-engine/xgboost-exclusion.md)). It has
**never been installed or evaluated** in this project, so there are **no XGBoost results** to preserve or
compare. The exclusion is a scope decision, not a finding about how it would perform. Application non-use is
checked by [test_xgboost_not_in_application.py](../../backend/tests/unit/test_xgboost_not_in_application.py),
within the limits the record states.

## 7. Verification (M7 Step 1)

Run on 2026-12-03 at commit `d5d4294`, read-only. Python 3.12.10, pytest 9.1.1, ruff 0.16.8, mypy 2.3.1,
Node 24.20.0.

| Check | Result |
|---|---|
| Backend tests | 1,833 passed, 0 failed, 0 errors, 2 skipped, 2 deselected (also 8 subtests passed, 5 warnings) |
| Frontend tests | 97 passed in 7 files |
| TypeScript | Passed |
| ESLint | Passed |
| Ruff (`backend`, `scripts`) | Passed |
| mypy | No issues in 253 source files |

No earlier record of that run is in the repository; its logs were temporary files outside it.

### 7.1 What was not tested

- **PostgreSQL was not verified.** `ABR_VERIFY_PG_URL` was not set, so the concurrency tests ran against SQLite
  files. They passed on SQLite; that says nothing about PostgreSQL.
- **Two deselected benchmark tests**, in
  [test_uci_bankruptcy_eval.py](../../backend/tests/unit/test_uci_bankruptcy_eval.py):
  `test_real_benchmark_beats_no_skill` and `test_real_benchmark_split_balance`. They run the benchmark without
  an output folder and rewrite the tracked file `data/processed/uci-bankruptcy/benchmark_results.json`. Their
  assertions were not checked in this run.
- **Two V4FinBench skips**, in
  [test_v4finbench_processing.py](../../backend/tests/unit/test_v4finbench_processing.py): one needs the
  protocol interpreter started with `-I`; one needs `pyarrow`, which is not installed.
- **Not run:** the frontend production build, Postman or Newman, and Docker.

One test in the run, `test_real_csv_reproduces_benchmark_split`, trained HGB on the real UCI data, writing to a
temporary folder. It is a regression test, not a new evaluation, and gives no result used here.

Passing tests show that the tested behaviour matches the code's stated behaviour. They are not production
validation of any ML component, and this run is not the completion-gate audit.

## 8. Open points

Recorded here, not changed by this report.

| Point | Detail |
|---|---|
| Stage 3 gate | Not audited and not passed |
| Real data | No detection result exists on real company data |
| Rounding-only drivers | Unresolved for synthetic companies (sections 2.4 and 4.5) |
| Company page caveat | `frontend/src/pages/CompanyPage.tsx` says Isolation Forest scored below the rule on "the recorded synthetic fixture". That is the earlier result in section 3.3 and does not mention M4 |
| Phase report §6 | Says the rate on company data "has not been measured yet". M4 has since measured it on synthetic company series, not real ones |
| Phase report §22 and §23 | Still list the `shap_exact` label, no production entry point, and deferred items D-1 and D-5. The label was renamed in M2 and the application now runs detection through the graph and API |
| Phase report §14 | "No imputation" covers the `ml_engine` files; the application node substitutes the 999 sentinel (section 1.1) |
| Code comment | The `_shap_row` docstring in `explain.py` says "Exact SHAP row attribution"; the values are approximate |
| Feature compatibility §5 | Describes what happens when the application requests HGB inference; the application never does |
| M4 report | Does not link the post-hoc notes; the freeze record does |
| Status documents | `docs/DEVELOPMENT_STATUS.md` still says Stage 3 has not started |
| Benchmark tests | The two deselected tests should write to a temporary folder |
