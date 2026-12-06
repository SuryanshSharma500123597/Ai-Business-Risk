# OpenFundex controlled training experiment: protocol

**DRAFT 2, 2026-12-05. Not approved, not frozen, not run.** Replaces [draft 1](training-protocol-draft.md)
after the [SEC label review](sec-label-review.md). Research only. Approving this protocol
would permit the experiment below and nothing else: no integration and no change to the application.
Basis: [deeper audit](README.md).

## 1. Question

From one annual financial statement of a US non-financial SEC filer, can bankruptcy filing within
365 days of the filing date be ranked better than simple rules do it, on later years?

It does not ask whether a company is healthy, and it says nothing about private or non-US companies.

## 2. Data

- The four full OpenFundex files, matched against the SHA-256 values in
  [`audit-results.json`](audit-results.json). Stop if any differs.
- The point-in-time subset exactly as built by [`audit_openfundex.py`](audit_openfundex.py):
  then **every row of the 37 companies whose verdict in
  [`sec-verification-all.csv`](sec-verification-all.csv) is not `confirmed` is removed**:
  50,950 rows, 8,581 companies, 331 positives.
- Label: `bankruptcy_date` 1 to 365 days after `filing_date`. The publisher's targets are not used.
- No date is corrected and no label is flipped by hand. The removal was decided from the filings,
  before any model existed. Only positives were reviewed: wrong or missing events among negatives
  remain. Further corrections require a new protocol version before training.

## 3. Splits (fixed)

| Split | Filing dates | Rows / positives | Use |
|---|---|---|---|
| Train | 2010-01-01 to 2017-12-31 | 24,399 / 130 | fit models |
| Validation | 2019-01-01 to 2020-12-31 | 6,567 / 69 | choose one model, calibrate, set thresholds |
| Test | 2022-01-01 to 2025-03-31 | 13,325 / 112 | scored once, at the end |

- 2018 and 2021 are left out as gaps.
- Companies recur across splits (2,643 shared by train and test). This is reported, not corrected.
- Sensitivity check: the same windows with companies assigned 60/20/20 by ID hash (as in the audit).
  19 test positives: reported with intervals, never used to choose anything.
- No random splits and no resampling across time.

**Already seen:** the audit computed bankruptcy rates, missingness and sector figures over all years,
including the test period. No model has seen it. Features below were chosen on meaning and coverage.

## 4. Features

Computed from raw columns. A ratio is missing when an input is missing or its denominator is zero or
negative. No other column enters a model.

| # | Feature | Formula |
|---|---|---|
| 1 | Size | `log(total_assets)` |
| 2 | Profitability | `net_income / total_assets` |
| 3 | Operating profitability | `operating_income / total_assets` |
| 4 | Liquidity | `current_assets / current_liabilities` |
| 5 | Working capital | `(current_assets - current_liabilities) / total_assets` |
| 6 | Cash | `cash_and_equivalents / total_assets` |
| 7 | Equity | `stockholders_equity / total_assets` |
| 8 | Current liabilities | `current_liabilities / total_assets` |
| 9 | Accumulated earnings | `retained_earnings / total_assets` |
| 10 | Turnover | `revenue / total_assets` |
| 11 | Margin | `net_income / revenue` |
| 12 | Cash flow | `operating_cash_flow / total_assets` |
| 13 | Receivables | `accounts_receivable / total_assets` |
| 14 | Payables | `accounts_payable / total_assets` |

- Left out although available: `total_liabilities` ratios (26% blank), inventory, interest expense,
  cost of revenue, long-term debt, dividends (blanks ambiguous), sector, year, and everything the
  audit excludes.
- Ratios are clipped to the 1st and 99th percentiles of **train**.
- Missing values: native handling for tree models; for Logistic Regression a train median, without
  missing-value flags.
- Sector: financial firms stay excluded.

## 5. Models

Default settings, seed 42, no tuning, no resampling.

| Role | Model |
|---|---|
| Baseline 1 | Size only (smaller total assets ranks higher) |
| Baseline 2 | Number of warning signs: loss, negative equity, current liabilities above current assets, negative operating cash flow (a missing sign counts as absent) |
| Baseline 3 | Logistic Regression, class-weighted, standardised |
| Candidate | HistGradientBoosting |
| Candidate | CatBoost, CPU (installed, not a declared project dependency) |

Not included: LightGBM (not in the project environment), XGBoost (excluded by recorded decision).
No package is installed.

## 6. Selection, calibration, thresholds (validation only)

1. Choose the candidate with the higher validation average precision. If they differ by less than
   0.02, choose HistGradientBoosting.
2. Fit a sigmoid calibrator on validation predictions.
3. Fix two thresholds: the one that alerts on 5% of validation rows, and on 10%.
4. Record the choice and file hashes in writing before the test split is scored.

The model is not refitted on train plus validation.

## 7. Reporting (test, once)

- Average precision (primary), ROC-AUC, Brier score, calibration table.
- At both thresholds: precision, recall, false-positive rate, confusion matrix, alerts per bankruptcy.
- 95% intervals from 2,000 bootstrap samples that resample **companies**; paired intervals for
  differences against each baseline.
- Breakdowns by sector, filing year, size quintile and number of warning signs. Groups with fewer
  than 20 positives are shown as counts only.
- **Healthy-company recognition:** false-positive rate among companies with zero warning signs and
  among those with two or more.
- Permutation importance, and the score with each of the largest three features removed.
- Leakage checks: the model's score from missing-value flags alone; results on test companies never
  seen in train.
- Training and prediction time.

## 8. Success criteria (proposed; yours to decide before approval)

The experiment is "worth further research" only if all hold on test:

1. The chosen model's average precision exceeds the best baseline's, with the paired 95% interval of
   the difference above zero.
2. At the 5% alert threshold, recall is at least 0.40.
3. Missing-value flags alone give a ROC-AUC below 0.60.
4. Average precision on companies unseen in train is not below the best baseline's on the same rows.

Meeting them would **not** approve integration. Failing them is a valid result and is reported as is.

## 9. Rules

- No change to features, splits, models or criteria after the test split is scored. Any later run is
  labelled exploratory.
- Suspiciously high results (average precision above 0.5) are investigated for leakage before being
  reported.
- Outputs go to new files under `data/processed/supervised/openfundex/` and
  `data/models/supervised/openfundex/`; existing files are never overwritten.
- No change to the application, deterministic risk score, Isolation Forest, formulas, thresholds or
  weights. No `.env` change, installation, download or Git operation.

## 10. Known limits that remain

Missed bankruptcies are unmeasured; 213 confirmed labels passed an automated screen only; confirmed
dates are 8-K dates and can differ from the petition by days or, rarely, weeks; the column-to-XBRL-tag
mapping is unverified; US filers only; the validation period includes 2020; licence and provenance
rest on the dataset card.

## 11. Decisions needed before approval

| Decision | Proposed |
|---|---|
| Time split as primary, company split as check | yes |
| Success criteria in section 8 | as written |
| Remove the 37 companies without a confirmed label | yes |
