# OpenFundex controlled research experiment: frozen protocol

Date: 2026-12-05. **Research only.** Conditionally approved by the project owner on 2026-12-05. Not
approved: application integration, deployment, any change to the deterministic risk score or to
application code, and Git operations. Results are experimental findings, not evidence of production
readiness.

This protocol is [draft 2](../deeper-audit/training-protocol-draft-2.md), which stays unchanged,
**together with the clarifications below**. Where they differ, this file applies. The code is
[`experiment.py`](experiment.py). `freeze.json` records the hashes of both before any training.

## Disclosure: the test years are not unseen data

Before this protocol was written, the audits computed over **all years, including 2022 to 2025**:
bankruptcy counts and rates by split and year, class counts of the published labels, missingness by
class, sector and size rates, warning-sign rates, data-quality figures, and an SEC reading of every
positive label, test years included, after which 37 companies were removed. Features and success
criteria were written with that knowledge. No model had been fitted to this data. Test outcomes are
not used for model selection, tuning, calibration or thresholds. The test result is therefore less
independent than a truly held-back sample.

## Clarifications fixed before training

1. **The "5%" and "10%" levels are total alert rates**: the share of all rows alerted, bankrupt or
   not. They are **not** false-positive rates. The threshold is the smallest validation score whose
   alert share does not exceed the level; it is then applied unchanged to test, where the realised
   alert rate may differ. The false-positive rate is reported separately.
2. PR-AUC means average precision.
3. Baselines are size only, warning-sign count and class-weighted Logistic Regression. Criterion 1
   requires the chosen model's AP to exceed **every** baseline's, each paired 95% interval above
   zero. No "best baseline" is picked after seeing test results.
4. The chosen model is HGB unless CatBoost's validation AP is at least 0.02 higher. **Success
   criteria apply to the chosen model only.** The other candidate is reported beside it and cannot
   replace it.
5. Criterion 3 uses the chosen model type refitted on train missing-value flags alone.
6. Criterion 4 compares AP point estimates on test rows of companies with no train row, against
   every baseline.
7. Clipping applies to the 13 ratios, not to size (natural log of total assets). Bounds come from train.
8. Calibrators are sigmoid fits on validation, for baselines too, so Brier scores are comparable.
9. "Without the largest three features": the three are ranked by permutation importance on
   **validation**; the chosen model type is refitted on train without each one in turn.
10. Calibration is reported as ten predicted-probability groups, expected calibration error and
    Brier score. The reference Brier score of a constant uses the scored set's own base rate.
11. Intervals: 2,000 bootstrap samples of companies, seed 42, percentile method. They do not include
    uncertainty from fitting or from label errors.
12. **The company-separated run is a secondary diagnostic** (19 test positives). It is refitted,
    calibrated and thresholded on its own train and validation parts, enters no criterion and cannot
    confirm or overturn the main result.
13. In breakdowns, groups with fewer than 20 positives show counts and the false-positive rate (which
    rests on the non-bankrupt rows), without recall, precision or AP.
14. Suspiciously high results (test AP above 0.5) are investigated for leakage before being reported.

## Success criteria (unchanged after this point)

| # | Criterion, on the test years |
|---|---|
| 1 | Chosen model AP above every baseline AP, paired 95% intervals above zero |
| 2 | Recall at least 0.40 at the threshold fixed for a 5% total alert rate |
| 3 | Missing-value flags alone give ROC-AUC below 0.60 |
| 4 | AP on companies unseen in train not below any baseline's on the same rows |

"Worth further research" requires all four. Every failure is reported as it is.

## Run order

`dry-run` (shuffled labels, to find code errors) → `freeze` → `select` (train and validation only;
writes the choice and thresholds) → `test` (once). A code error after the freeze stops the work and
is reported; it is not patched silently.
