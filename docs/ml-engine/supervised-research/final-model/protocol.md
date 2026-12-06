# Final supervised experiment: protocol

Written and frozen 2026-12-05, before any model was fitted to dataset `final-v1`. Research only. The
owner authorised dataset work, training, tuning and evaluation; not integration, Git operations or
application changes. Hashes of this file, the code and the dataset are in `freeze.json`.

## Disclosure

**No period in this data is an untouched test.** Earlier audits and one experiment examined all years
to March 2025, including 2022 to 2025 results by model. While building `final-v1` its class counts by
year were also looked at. Nothing has been fitted to `final-v1`.

## Question

Will the company itself file, or have filed against it, a US Chapter 7 or 11 petition within 365 days
**after the filing date of its annual report**, using only that report and the one before it?

## Data

- `data/processed/supervised/final-v1/model-dataset.parquet`: 50,975 company-years labelled positive
  or negative (334 bankruptcies), plus 16 competing-event rows used only in one sensitivity check.
- Filings 2010 to 31 March 2025. Filings from April 2025 to March 2026 are a **reserved future
  cohort**: they are scored once by the final model and their outcomes are not joined.
- Net income and operating income are not model inputs (source defect). 33 or fewer numeric features
  plus optional sector flags, as in `distress_features.py`.

## Validation

**Primary, forward in time.** For each calendar year T of filings, train on filings made more than 365
days before 1 January of T, so every training outcome was known before T began, and predict year T.

- *Selection blocks*: T = 2015 to 2021. Used for model choice, calibration and thresholds.
- *Later blocks*: 2022, 2023, 2024 and January to March 2025. Used only to report. **Previously
  examined, therefore not an independent test.**

**Secondary, companies kept apart.** Five folds grouped by company family over all development rows.
It asks whether the pattern carries to companies never seen; it ignores time, so it is not a
forecast. Rows of companies absent from training are also reported inside the primary blocks.

## Models and search

| Model | Settings searched |
|---|---|
| Logistic Regression (median impute, missing flags, scaling) | C 0.03 or 0.3; class weight none or balanced |
| HistGradientBoosting | 150 or 400 iterations; 7 or 15 leaves; rate 0.03; min leaf 100 |
| Random Forest (median impute, missing flags; 400 trees) | min leaf 10 or 40; max features sqrt or 0.3 |
| CatBoost | depth 4 or 6; 300 or 600 iterations; rate 0.03; l2 6 |

Each over three feature sets: `core`, `core_trend`, `core_trend_sector`. Ratios are clipped to
training 1st and 99th percentiles. Seed 42. No resampling: class weights are the only imbalance
option tried. LightGBM is not installed in the project environment and is left out; XGBoost is
excluded by an earlier recorded decision.

## Baselines

Prevalence (constant); warning-sign count (negative operating cash flow, negative equity, current
liabilities above current assets, accumulated deficit); size only; the application's deterministic
risk score, run read-only on the verified inputs (without net income and operating income, so it is
handicapped).

## Selection, calibration, thresholds

1. Metric: average precision (PR-AUC) per selection block, averaged with weights equal to each
   block's number of bankruptcies.
2. Each model keeps its best setting. The overall choice is the highest metric, except that a simpler
   model within 0.005 of it wins (order: Logistic Regression, HistGradientBoosting, CatBoost, Random
   Forest).
3. Calibration: sigmoid on the logit of the chosen model's out-of-time predictions in the selection
   blocks.
4. Thresholds: calibrated probabilities that alerted 1%, 2%, 5% and 10% of selection-block rows.
   **5% is the primary operating point.** These are alert rates (share of all companies flagged), not
   false-positive rates. They are then applied unchanged.

## Reporting

PR-AUC, ROC-AUC, Brier (against a constant), expected calibration error, calibration table; recall,
precision, F1, confusion matrix, false-positive rate and realised alert rate at each threshold;
recall and precision when the top 1, 2, 5, 10 and 20% of each year are flagged; by year, sector, size
and warning-sign count; 2,000 bootstrap samples of company families, with paired differences against
every baseline. Checks: missing-value flags alone; shuffled training labels; competing events counted
as negatives; companies under USD 1 million excluded; and, for information only, what adding the
defective income fields would have changed.

## Verdict rules (fixed now)

- **Not sufficiently reliable**: the chosen model's PR-AUC does not exceed every baseline's, paired
  95% interval above zero, in both the selection and the later blocks.
- **Suitable for further validation**: it does, and in the later blocks recall at the 5% threshold is
  at least 0.40 with a realised alert rate at most 8%; missing flags alone give ROC-AUC below 0.60;
  and companies-apart PR-AUC is above the warning-sign count.
- Otherwise **research-only**.
- **Ready for controlled integration cannot be awarded**: it needs a test on outcomes nobody has
  seen.

Weak results are reported as they are. A code error after the freeze stops the run and is disclosed.
