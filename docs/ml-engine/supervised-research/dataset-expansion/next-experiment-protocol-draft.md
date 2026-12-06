# Next experiment: proposed protocol

**DRAFT, 2026-12-05. Not approved, not frozen, not run. Not to be frozen before a fresh test period
exists.**

| Item | Proposal |
|---|---|
| Datasets | OpenFundex annual statements; labels from the reconciled event table. Nothing approved yet |
| Target | the registrant files under the US Bankruptcy Code within 365 days of the observation date |
| Observation date | the annual report's filing date; only information public by then |
| Eligibility | FY, filed within 183 days, non-financial SIC, assets above zero, before any known petition, outcome fully observable |
| Unknown labels | doubtful companies excluded and counted; never negative |
| Duplicates | one row per company and period end (first filing); no cross-source concatenation |
| Features | the 14 of the finished experiment, as the reference set. One pre-declared variant adds: change in cash, equity and revenue from the previous year, and cash / operating outflow |
| Excluded | everything listed in [leakage](data-quality-and-leakage.md) |
| Missing values | native for trees; train median for Logistic Regression; flags-only leakage test |
| Company separation | secondary company-grouped run; company-level bootstrap everywhere |

## Splits

| Split | Filing dates | Status |
|---|---|---|
| Train | 2010 to 2020 | previously seen |
| Validation | 2022 to March 2024 | **previously used as test**; now development only |
| Test | April 2025 to March 2026 | filings held, never modelled; outcomes complete April 2027 |

- 2021 and April 2024 to March 2025 are gaps.
- The 2022 to March 2025 period is **spent**. It may serve development, never as evidence of
  performance.
- The new test filings are not wholly unseen either: audits counted rows and some outcomes in that
  window. Disclose it.
- **If you want to run before April 2027 there is no independent test.** Any result would be
  exploratory and should be labelled so.

## Models and evaluation

- Baselines: warning-sign count, size only, Logistic Regression (with the same clipping; its earlier
  weakness should be examined on train only).
- Candidates: HistGradientBoosting, CatBoost, Logistic Regression. Default settings, or a small grid
  fixed in advance and searched within train by company-grouped, time-ordered folds. LightGBM and
  XGBoost excluded.
- Metrics: PR-AUC (primary), ROC-AUC, recall, precision, FPR, specificity, Brier, calibration table,
  alerts per bankruptcy.
- Thresholds: **total alert rates** of 5% and 10% fixed on validation; also report the realised rate,
  and a rule that corrects drift (a rolling quantile of recent scores) declared in advance.
- Calibration: fitted on validation; must beat a constant base-rate forecast.
- Intervals: 2,000 company bootstrap samples, paired for differences.
- Healthy-company analysis: false-positive rate by warning signs, hard case and sector
  ([analysis](healthy-company-analysis.md)).

## Acceptance criteria (proposed; to be fixed before freezing)

1. PR-AUC above the warning-sign count and every other baseline, paired intervals above zero.
2. Recall at least 0.40 with a **realised** alert rate of at most 6%.
3. Brier score better than the constant forecast.
4. False-positive rate at most 2% among companies with no warning sign, with recall reported there.
5. Flags-only ROC-AUC below 0.60.
6. At least 40 test bankruptcies; with fewer, report as inconclusive whatever the numbers.

Meeting all would justify further research, not integration.
