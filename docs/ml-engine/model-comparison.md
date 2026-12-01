# Supervised Model Comparison on UCI 572 (Phase C)

**Scope:** research evaluation of supervised classifiers on the UCI Taiwanese Bankruptcy Prediction dataset (id 572, DOI 10.24432/C5004D, CC BY 4.0), plus a reproducible training pipeline and artifact for the HistGradientBoosting (HGB) model.
**Status:** research / standalone. The HGB model is NOT wired into the application workflow (see Section 9).
**Machine-readable results:** `data/processed/uci-bankruptcy/phase_c_model_comparison.json`.
**Code:** `backend/external_data/hgb_uci_pipeline.py`; tests: `backend/tests/unit/test_hgb_uci_pipeline.py`.

All numbers below were measured in this phase (scikit-learn 1.9.1, Python 3.12.10); nothing is quoted from memory. The production anomaly model (Isolation Forest on 27 app-derived features) is a separate concern and is untouched.

## 1. Data audit

| Property | Measured value |
|---|---|
| Shape | 6819 rows x 96 columns |
| Positives (`Bankrupt?` = 1) | 220 (3.23%) |
| Exact duplicate rows / duplicate feature vectors | 0 / 0 |
| Constant column dropped | ` Net Income Flag` (1 unique value) |
| Features used | **94** (not 95) |
| Missing / non-finite cells | 0 / 0 |
| Features lying entirely inside [0, 1] | **70 of 94** |
| Features with max > 1 | 24, all with max > 1e6 (values up to about 1e10) |
| Features with negative values | 0 |
| Binary column | `Liability-Assets Flag` |
| CSV SHA-256 | `67bf2e7c75490f7ad3f76bbce57d49cdc25967cdab607527b94f944863fa14d8` |

The 24 features outside [0, 1] are: `Operating Expense Rate`, `Research and development expense rate`, `Interest-bearing debt interest rate`, `Revenue Per Share (Yuan ¥)`, `Total Asset Growth Rate`, `Net Value Growth Rate`, `Current Ratio`, `Quick Ratio`, `Total debt/Total net worth`, `Accounts Receivable Turnover`, `Average Collection Days`, `Inventory Turnover Rate (times)`, `Fixed Assets Turnover Frequency`, `Revenue per person`, `Allocation rate per person`, `Quick Assets/Current Liability`, `Cash/Current Liability`, `Inventory/Current Liability`, `Long-term Liability to Current Assets`, `Current Asset Turnover Rate`, `Quick Asset Turnover Rate`, `Cash Turnover Rate`, `Fixed Assets to Assets`, `Total assets to GNP price`. Their upper tails (q99 up to about 1e10) show sentinel-like or capped values rather than natural ratio magnitudes. Full per-feature min / q01 / q25 / median / q75 / q99 / max are in the JSON (`data_audit.per_feature_ranges`).

### Implication for feeding app-derived ratios

The columns are not raw financial ratios. Several named like classic ratios have distributions that are impossible for the raw quantity: `Current Ratio` has median 0.0106 and q99 0.0746; `Quick Ratio` median 0.0074; `Operating Profit Rate` has q01..q99 of 0.9976..0.9994; `Cash Flow to Sales` has q01..q99 of 0.6714..0.6718 (almost constant); `Net worth/Assets` median 0.889 matches (to three decimals) 1 minus the `Debt ratio %` median 0.111. This indicates undisclosed rescaling or transformation (and, for 24 columns, capping or sentinel encoding). The UCI documentation (as used in this repo) does not define units, scaling or horizon. Consequently:

1. A ratio computed from `PeriodFinancials` (for example current_assets / current_liabilities = 1.8) is on a completely different scale from the model's training column (0.01). Feeding it would put the sample far outside the training distribution and give a meaningless probability.
2. A name match does not imply the same definition or scale. Every mapping below is a name-based guess only.
3. Many UCI columns have no source in `PeriodFinancials` at all (per-share, per-person, growth-rate, GNP-price, R&D, paid-in-capital, retained-earnings, fixed-asset and several leverage columns).

### Name-based candidate mapping (NOT validated)

| UCI column (as published) | Plausible PeriodFinancials expression (name-based guess) | min | q01 | median | q99 | max | Note |
|---|---|---|---|---|---|---|---|
| Operating Gross Margin | `gross_profit / revenue` | 0 | 0.581 | 0.606 | 0.652 | 1 | gross margin |
| Gross Profit to Sales | `gross_profit / revenue` | 0 | 0.581 | 0.606 | 0.652 | 1 | identical summary stats to Operating Gross Margin |
| Realized Sales Gross Margin | `gross_profit / revenue` | 0 | 0.581 | 0.606 | 0.652 | 1 | name only |
| Operating Profit Rate | `ebit / revenue` | 0 | 0.998 | 0.999 | 0.999 | 1 | operating margin; median 0.999 is not a plausible margin |
| Net Income to Total Assets | `net_income / total_assets` | 0 | 0.68 | 0.811 | 0.888 | 1 | ROA-like; median 0.81 is not a plausible ROA |
| Net Income to Stockholder's Equity | `net_income / equity` | 0 | 0.826 | 0.841 | 0.846 | 1 | ROE-like; q01..q99 = 0.826..0.846 |
| Current Ratio | `current_assets / current_liabilities` | 0 | 0.00239 | 0.0106 | 0.0746 | 2.75e+09 | median 0.011: cannot be a raw current ratio |
| Quick Ratio | `(current_assets - inventory) / current_liabilities` | 0 | 0.000408 | 0.00741 | 0.0659 | 9.23e+09 | median 0.007: cannot be a raw quick ratio |
| Cash/Total Assets | `cash / total_assets` | 0 | 0.00265 | 0.0749 | 0.677 | 1 | inside [0,1]; plausible as a raw ratio |
| Cash/Current Liability | `cash / current_liabilities` | 0 | 0.000173 | 0.0049 | 0.215 | 9.65e+09 | contains values up to 9.65e9 |
| Debt ratio % | `total_liabilities / total_assets` | 0 | 0.0141 | 0.111 | 0.239 | 1 | inside [0,1]; plausible, but the '%' unit is undocumented |
| Net worth/Assets | `equity / total_assets` | 0 | 0.761 | 0.889 | 0.986 | 1 | inside [0,1]; median 0.889 matches (to 3 decimals) 1 - Debt ratio median (0.111) |
| Total debt/Total net worth | `total_debt / equity` | 0 | 0.000493 | 0.00555 | 0.0393 | 9.94e+09 | median 0.0055; max 9.94e9 |
| Liability to Equity | `total_liabilities / equity` | 0 | 0.275 | 0.279 | 0.3 | 1 | q01..q99 = 0.275..0.300 (extremely narrow) |
| Equity to Liability | `equity / total_liabilities` | 0 | 0.0138 | 0.0338 | 0.234 | 1 | inside [0,1] |
| Current Liability to Assets | `current_liabilities / total_assets` | 0 | 0.0117 | 0.0827 | 0.226 | 1 | inside [0,1] |
| Current Liability to Current Assets | `current_liabilities / current_assets` | 0 | 0.00379 | 0.0276 | 0.113 | 1 | inside [0,1]; median 0.028 |
| Working Capital to Total Assets | `(current_assets - current_liabilities) / total_assets` | 0 | 0.684 | 0.81 | 0.96 | 1 | median 0.81 |
| Quick Assets/Total Assets | `(current_assets - inventory) / total_assets` | 0 | 0.0408 | 0.386 | 0.866 | 1 | name only |
| Current Assets/Total Assets | `current_assets / total_assets` | 0 | 0.0858 | 0.515 | 0.958 | 1 | name only |
| Average Collection Days | `receivables / revenue * days` | 0 | 0.00041 | 0.00657 | 0.0224 | 9.73e+09 | DSO analogue; median 0.0066 with max 9.7e9 |
| Accounts Receivable Turnover | `revenue / receivables` | 0 | 0.000335 | 0.000968 | 0.0255 | 9.74e+09 | median 0.00097; max 9.7e9 |
| Inventory Turnover Rate (times) | `cogs / inventory` | 0 | 0.000102 | 0.000765 | 9.73e+09 | 9.99e+09 | q99 = 9.7e9 |
| Total Asset Turnover | `revenue / total_assets` | 0 | 0.009 | 0.118 | 0.523 | 1 | inside [0,1]; median 0.118 |
| Cash Flow to Sales | `ocf / revenue` | 0 | 0.671 | 0.672 | 0.672 | 1 | q01..q99 = 0.6714..0.6718 (almost constant) |
| Cash Flow to Total Assets | `ocf / total_assets` | 0 | 0.524 | 0.645 | 0.806 | 1 | name only |
| CFO to Assets | `ocf / total_assets` | 0 | 0.429 | 0.593 | 0.735 | 1 | name only |
| Cash Flow to Liability | `ocf / total_liabilities` | 0 | 0.394 | 0.46 | 0.552 | 1 | name only |
| Interest Coverage Ratio (Interest expense to EBIT) | `interest_expense / ebit` | 0 | 0.555 | 0.565 | 0.573 | 1 | q01..q99 = 0.555..0.573 (almost constant) |
| Total expense/Assets | `(cogs + opex) / total_assets` | 0 | 0.00429 | 0.0227 | 0.129 | 1 | name only |

Columns with no plausible source in `PeriodFinancials`: Per-share columns (Revenue/Operating Profit/Net profit before tax per share, Net Value Per Share, EPS, Cash Flow Per Share): no share count in PeriodFinancials; Per-person columns (Revenue per person, Operating profit per person, Allocation rate per person): no headcount; Growth rates (Total Asset, Net Value, Net Profit growth etc.): need prior-period data under undocumented definitions; Total assets to GNP price: needs a macro price index; Research and development expense rate, Contingent liabilities/Net worth, Paid-in capital ratios, Retained Earnings ratios, Fixed Assets ratios, Borrowing dependency, Long-term fund suitability: fields not in PeriodFinancials.

## 2. Evaluation protocol

- **Reproduction:** the existing benchmark (single stratified 80/20 split, seed 42; threshold by 5-fold CV on the training partition) was re-run through `uci_benchmark.evaluate_model`.
- **Repeated CV:** `RepeatedStratifiedKFold(n_splits=5, n_repeats=5, random_state=42)`, 25 outer folds, about 44 positives per test fold.
- **Everything selected inside the training fold:** the operating threshold maximises F1 on inner 5-fold out-of-fold predictions on the training fold only; calibration is fitted on those inner out-of-fold predictions only. The outer test fold is used once, for scoring.
- **Calibration:** cross-fitted; a calibrator is chosen between sigmoid (Platt scaling on logit p) and isotonic by Brier score of 5-fold cross-fitted calibrated out-of-fold predictions on training data; the threshold of the calibrated variant is re-selected on the cross-fitted calibrated predictions.
- **Metrics:** average precision (AP, primary), ROC-AUC, precision / recall / F1 at the training-chosen threshold, summed confusion matrix over the 25 folds, Brier score, expected calibration error with 10 equal-width bins. Accuracy was not used for selection or reporting.
- **Confidence intervals:** mean +/- std across the 25 folds, with 95% CIs. Because folds from repeated CV share training data, the naive interval (SE = std/sqrt(25)) is too narrow. The tables use the Nadeau-Bengio corrected interval (SE = std * sqrt(1/25 + 1/4), t with 24 d.f.); naive intervals are given separately.
- **Models:** HGB default and HGB class_weight=balanced (`random_state=42`); RandomForest 300 trees `class_weight='balanced_subsample'`, `random_state=42`; LogisticRegression with StandardScaler, `class_weight='balanced'`, `max_iter=5000`. No hyperparameter tuning was done for any model.
- **Not evaluated:** **XGBoost and LightGBM were not evaluated** because they are not installed and installing packages was out of scope. scikit-learn's `HistGradientBoostingClassifier` already implements the LightGBM-style histogram approach (feature binning into at most 255 bins, leaf-wise tree growth, native missing-value handling, L2 regularisation, optional early stopping), so it covers that algorithm family; whether XGBoost or LightGBM would do better on this data is untested and no claim is made.

## 3. Reproduction of the existing single-split result

| Quantity | Stored benchmark | Re-run now | Abs. difference |
|---|---|---|---|
| Average precision | 0.523770 | 0.523770 | 0.0e+00 |
| ROC-AUC | 0.953994 | 0.953994 | 0.0e+00 |
| Threshold | 0.041514 | 0.041514 | 0.0e+00 |
| Confusion matrix [[TN, FP], [FN, TP]] | [[1292, 28], [21, 23]] | [[1292, 28], [21, 23]] | identical |

The reported AP 0.5238 / ROC-AUC 0.9540 reproduce exactly (train 5455 rows / 176 positives, test 1364 rows / 44 positives).

**But this is one split with 44 test positives.** Over the 25 CV folds the default HGB AP has mean 0.488, ranging from 0.386 to 0.595 (median 0.482); 8 of 25 folds scored at or above the single-split AP of 0.524. The single-split number is within the sampling range but above the typical value; the repeated-CV mean is the better estimate of this model's AP on this dataset.

## 4. Repeated stratified 5x5 CV results, raw probabilities

Mean +/- std across 25 folds, [Nadeau-Bengio 95% CI]. Precision / recall / F1 are at the threshold chosen on training data only. No-skill AP equals prevalence, 0.0323.

| Model | AP | ROC-AUC | Precision | Recall | F1 | Brier | ECE (10 bins) |
|---|---|---|---|---|---|---|---|
| HistGradientBoosting (default) | 0.488 +/- 0.063 [0.418, 0.558] | 0.939 +/- 0.014 [0.924, 0.954] | 0.429 +/- 0.067 [0.355, 0.504] | 0.560 +/- 0.095 [0.454, 0.666] | 0.481 +/- 0.062 [0.412, 0.550] | 0.024 +/- 0.002 [0.022, 0.027] | 0.023 +/- 0.002 [0.020, 0.025] |
| HistGradientBoosting (class_weight=balanced) | 0.491 +/- 0.069 [0.415, 0.568] | 0.938 +/- 0.016 [0.920, 0.956] | 0.415 +/- 0.054 [0.355, 0.476] | 0.564 +/- 0.086 [0.468, 0.659] | 0.472 +/- 0.040 [0.428, 0.517] | 0.025 +/- 0.003 [0.021, 0.028] | 0.021 +/- 0.004 [0.016, 0.026] |
| RandomForest (300 trees, balanced_subsample) | 0.424 +/- 0.065 [0.352, 0.496] | 0.938 +/- 0.014 [0.923, 0.953] | 0.382 +/- 0.057 [0.319, 0.445] | 0.511 +/- 0.101 [0.398, 0.623] | 0.431 +/- 0.058 [0.366, 0.495] | 0.024 +/- 0.001 [0.022, 0.025] | 0.009 +/- 0.003 [0.006, 0.012] |
| LogisticRegression (standardised, balanced) | 0.342 +/- 0.066 [0.269, 0.415] | 0.886 +/- 0.032 [0.850, 0.921] | 0.386 +/- 0.071 [0.306, 0.465] | 0.477 +/- 0.080 [0.389, 0.566] | 0.421 +/- 0.055 [0.360, 0.482] | 0.094 +/- 0.006 [0.088, 0.100] | 0.152 +/- 0.010 [0.141, 0.164] |

Naive 95% CIs for reference (too narrow, see Section 2):

| Model (raw) | AP naive 95% CI | ROC-AUC naive 95% CI | F1 naive 95% CI |
|---|---|---|---|
| HistGradientBoosting (default) | [0.462, 0.514] | [0.934, 0.945] | [0.455, 0.507] |
| HistGradientBoosting (class_weight=balanced) | [0.463, 0.520] | [0.931, 0.944] | [0.456, 0.489] |
| RandomForest (300 trees, balanced_subsample) | [0.397, 0.451] | [0.932, 0.943] | [0.407, 0.455] |
| LogisticRegression (standardised, balanced) | [0.315, 0.369] | [0.872, 0.899] | [0.399, 0.444] |

### Paired differences (raw variant, per-fold)

| Comparison (A vs B) | Metric | Mean diff (A-B) | Folds A better (of 25) | p, naive | p, Nadeau-Bengio |
|---|---|---|---|---|---|
| HistGradientBoosting (default) vs HistGradientBoosting (class_weight=balanced) | average_precision | -0.004 | 10 | 0.47 | 0.79 |
| HistGradientBoosting (default) vs HistGradientBoosting (class_weight=balanced) | roc_auc | +0.002 | 14 | 0.37 | 0.74 |
| HistGradientBoosting (default) vs RandomForest (300 trees, balanced_subsample) | average_precision | +0.064 | 22 | 1.7e-06 | 0.028 |
| HistGradientBoosting (default) vs RandomForest (300 trees, balanced_subsample) | roc_auc | +0.001 | 15 | 0.43 | 0.77 |
| HistGradientBoosting (default) vs LogisticRegression (standardised, balanced) | average_precision | +0.146 | 25 | 3e-11 | 0.00027 |
| HistGradientBoosting (default) vs LogisticRegression (standardised, balanced) | roc_auc | +0.054 | 25 | 8.8e-09 | 0.0039 |
| RandomForest (300 trees, balanced_subsample) vs LogisticRegression (standardised, balanced) | average_precision | +0.082 | 22 | 2.8e-07 | 0.015 |
| RandomForest (300 trees, balanced_subsample) vs LogisticRegression (standardised, balanced) | roc_auc | +0.052 | 23 | 1.1e-08 | 0.0043 |

Eight tests were run without multiplicity correction; the p-values are indicative only.

## 5. Same models after calibration fitted inside the training fold

| Model | AP | ROC-AUC | Precision | Recall | F1 | Brier | ECE (10 bins) |
|---|---|---|---|---|---|---|---|
| HistGradientBoosting (default) | 0.471 +/- 0.068 [0.396, 0.547] | 0.938 +/- 0.014 [0.923, 0.954] | 0.437 +/- 0.066 [0.364, 0.511] | 0.554 +/- 0.106 [0.436, 0.672] | 0.482 +/- 0.060 [0.415, 0.549] | 0.022 +/- 0.002 [0.020, 0.024] | 0.010 +/- 0.003 [0.006, 0.013] |
| HistGradientBoosting (class_weight=balanced) | 0.470 +/- 0.074 [0.388, 0.552] | 0.937 +/- 0.017 [0.918, 0.955] | 0.424 +/- 0.067 [0.349, 0.499] | 0.561 +/- 0.100 [0.449, 0.672] | 0.473 +/- 0.043 [0.425, 0.522] | 0.022 +/- 0.002 [0.020, 0.024] | 0.009 +/- 0.002 [0.007, 0.012] |
| RandomForest (300 trees, balanced_subsample) | 0.422 +/- 0.065 [0.349, 0.494] | 0.938 +/- 0.014 [0.923, 0.953] | 0.383 +/- 0.058 [0.318, 0.448] | 0.537 +/- 0.100 [0.426, 0.649] | 0.442 +/- 0.053 [0.383, 0.500] | 0.024 +/- 0.001 [0.022, 0.025] | 0.009 +/- 0.003 [0.005, 0.012] |
| LogisticRegression (standardised, balanced) | 0.312 +/- 0.056 [0.250, 0.374] | 0.891 +/- 0.027 [0.861, 0.921] | 0.379 +/- 0.067 [0.305, 0.454] | 0.485 +/- 0.088 [0.388, 0.583] | 0.420 +/- 0.055 [0.359, 0.482] | 0.025 +/- 0.002 [0.024, 0.027] | 0.007 +/- 0.003 [0.004, 0.010] |

Summed confusion matrices over the 25 test folds (each of the 6819 rows appears 5 times, so divide by 5 for one pass over the data), pooled precision / recall, mean selected threshold, and which calibrator won on training-only CV:

| Model | Variant | TN | FP | FN | TP | Pooled precision | Pooled recall | Mean threshold | Calibrator chosen (folds) |
|---|---|---|---|---|---|---|---|---|---|
| HistGradientBoosting (default) | raw | 32150 | 845 | 484 | 616 | 0.422 | 0.560 | 0.0356 | - |
| HistGradientBoosting (default) | calibrated | 32183 | 812 | 491 | 609 | 0.429 | 0.554 | 0.2325 | sigmoid 17, isotonic 8 |
| HistGradientBoosting (class_weight=balanced) | raw | 32087 | 908 | 480 | 620 | 0.406 | 0.564 | 0.1567 | - |
| HistGradientBoosting (class_weight=balanced) | calibrated | 32102 | 893 | 483 | 617 | 0.409 | 0.561 | 0.2234 | isotonic 10, sigmoid 15 |
| RandomForest (300 trees, balanced_subsample) | raw | 32057 | 938 | 538 | 562 | 0.375 | 0.511 | 0.1884 | - |
| RandomForest (300 trees, balanced_subsample) | calibrated | 32011 | 984 | 509 | 591 | 0.375 | 0.537 | 0.1956 | sigmoid 24, isotonic 1 |
| LogisticRegression (standardised, balanced) | raw | 32123 | 872 | 575 | 525 | 0.376 | 0.477 | 0.9056 | - |
| LogisticRegression (standardised, balanced) | calibrated | 32088 | 907 | 566 | 534 | 0.371 | 0.485 | 0.2134 | isotonic 25 |

Reading these:

- Calibration improved probability quality where the raw model was miscalibrated. For default HGB, Brier fell from 0.024 to 0.022 and ECE from 0.023 to 0.010. For LogisticRegression with balanced class weights, raw ECE is 0.152 (probabilities are inflated by the weighting) and falls to 0.007.
- Calibration did not improve ranking or the operating point. F1 for default HGB is 0.481 raw vs 0.482 calibrated. AP dropped slightly after calibration (0.488 to 0.471) because isotonic regression (chosen in 8 of 25 folds for default HGB) creates tied scores; sigmoid is monotone and leaves AP unchanged.
- Calibrated probabilities are calibrated to this dataset's 3.2% prevalence, which is not the prevalence of any application population.

## 6. Timing

| Model | Fit time, 5455 rows (s, mean +/- std) | Batch inference (us/row, mean) | Single-row predict_proba (ms, median) |
|---|---|---|---|
| HistGradientBoosting (default) | 1.08 +/- 0.26 | 4.8 | 0.85 |
| HistGradientBoosting (class_weight=balanced) | 12.33 +/- 2.02 | 6.3 | 0.86 |
| RandomForest (300 trees, balanced_subsample) | 2.47 +/- 0.31 | 66.7 | 44.69 |
| LogisticRegression (standardised, balanced) | 0.12 +/- 0.03 | 1.3 | 0.23 |

Measured on a shared 16-thread Windows machine with 4 parallel outer-fold workers, so the figures are indicative only. The class_weight=balanced HGB fit is measurably slower than the default HGB in this run; the cause was not investigated.

## 7. Leakage and validity notes

- **Exact duplicates:** 0 duplicate rows (and 0 duplicate feature vectors), so exact duplicates cannot straddle folds.
- **Near duplicates:** for every row the maximum number of exactly equal columns with any other row was at most 16 of 94 (median 6, q99 13); no near-copy rows were found. This does not rule out the same company appearing in different years with different values.
- **No time or group structure:** there is no company identifier, no observation date and no documented prediction horizon. Entity leakage (the same firm in train and test) and temporal leakage (test periods earlier than train) cannot be excluded or measured. Random CV is not out-of-time validation, and claims such as "predicts bankruptcy N years ahead" are unsupported.
- **Tiny positive counts:** 220 positives in total, about 44 per test fold and 176 per training fold. Fold-level precision, recall and F1 are very noisy (see the std columns).
- **Selection hygiene:** thresholds, calibrators and calibrator choice were chosen inside training folds only. Model hyperparameters were not tuned, so there is no hyperparameter-selection optimism, but the choice of which models to compare was made with knowledge of the earlier benchmark.
- Held-out evidence comes from one source (Taiwan Economic Journal, 1999-2009); no external or recent-period validation exists.

## 8. HGB artifact and pipeline

`backend/external_data/hgb_uci_pipeline.py` is a deterministic, network-free module that builds the 94-feature frame (header whitespace stripped, names unique), trains `HistGradientBoostingClassifier(random_state=42)` on the stratified 80% split (5455 rows, 176 positives), selects the threshold by 5-fold CV inside the training split, evaluates once on the held-out 20%, and writes:

- `data/models/hgb_uci/hist_gradient_boosting_model.joblib`
- `data/models/hgb_uci/hist_gradient_boosting_metadata.json` (valid `ModelMetadata`: 94 real `feature_names`, threshold 0.041514, `random_state` 42, SHA-256 training fingerprint, provenance with CSV SHA-256, training-set description, limitations, `feature_schema_version` `uci572-94-v1`, deliberately distinct from the Phase 5 schema `1.0.0`).

Run: `python -m backend.external_data.hgb_uci_pipeline`.

**Validation against the existing inference module** (`load_hist_gradient_boosting_artifact` + `run_hist_gradient_boosting_inference`) on all 1364 held-out rows, one row at a time:

- artifact loaded; 94 feature names in metadata;
- 1364 of 1364 rows returned status `available`; max |probability - sklearn `predict_proba`| = 0.0; 0 exact mismatches versus single-row `predict_proba`; 1364 of 1364 classifications agree with `probability >= threshold`;
- a missing feature, a NaN feature and an empty dict each returned `insufficient_features` with `probability: None`;
- feeding raw CSV headers (with leading spaces) instead of the cleaned names returns `insufficient_features` for all 94, so callers must use the cleaned names stored in the metadata;
- retraining reproduces the same threshold and bit-identical predictions (deterministic).

Held-out single-split metrics stored in the metadata: AP 0.5238, ROC-AUC 0.9540, precision 0.451, recall 0.523, F1 0.484. As Section 3 shows, treat these as one noisy draw, not as the expected performance.

### Defects found in existing code (fixed after this analysis)

- `HIST_GRADIENT_BOOSTING_N_FEATURES` in `backend/ml_engine/models.py` said 95 but the trained schema is 94. **Fixed to 94**; the test that asserted 95 was wrong and was changed (`test_n_features_is_94`). `hgb-inference.md` and `feature-compatibility.md` were corrected (the latter also wrongly said the UCI feature names are not in the codebase; they are in the CSV header).
- `run_hist_gradient_boosting_inference` hard-coded `"1.0.0"` for `feature_schema_version` and `model_version` in its unavailable results and omitted both keys from successful results. **Fixed**: every result now carries them, taken from the artifact metadata (a regression test pins this).

## 9. Recommendation

**HGB should remain a research / standalone model and should not be wired into the application workflow.** It is the best of the four models tested for ranking, and it is reproducible, but evidence in this report does not support using it on application data:

1. **Input incompatibility (decisive).** The model needs all 94 UCI columns (the inference module refuses to zero-fill), the columns are undocumented and visibly rescaled (70 of 94 inside [0, 1], 24 with sentinel-like magnitudes up to about 1e10, several ratio columns with ranges that cannot be raw ratios), and many have no source in `PeriodFinancials`. Raw ratios from the app's `CompanyDataset` are on a different scale, so any probability produced from them would be uninterpretable. Today the application can only ever obtain `insufficient_features`.
2. **Modest and uncertain performance.** Repeated-CV AP is 0.488 +/- 0.063 [0.418, 0.558] (no-skill 0.032) and ROC-AUC 0.939 +/- 0.014 [0.924, 0.954]. At the training-chosen threshold the pooled precision is about 0.42: more than half of the alerts would be false at the dataset's 3.2% prevalence.
3. **Model ranking is only partly resolved.** HGB beats LogisticRegression clearly (AP +0.146, 25 of 25 folds, corrected p = 0.00027) and beats RandomForest on AP (+0.064, corrected p = 0.028), but ROC-AUC is statistically indistinguishable between HGB, HGB balanced and RandomForest, and class_weight=balanced gives no gain over the default HGB.
4. **Validity limits.** No entity or time structure, a 1999-2009 Taiwanese sample, 220 positives, a random split. Real-world and out-of-time performance is unknown and could be materially lower.

**What would be needed before integration:** (a) a documented source for the UCI feature definitions and scaling, or, preferably, retraining a model on labelled data whose features the application can compute (the 27-feature Phase 5 schema or a documented ratio set); (b) entity-grouped and out-of-time validation; (c) confirmation of calibration on the target population; (d) fixing the 95/94 constant and the hard-coded schema version in the inference module. If the application ever exposes the HGB output, it must stay a separate, clearly labelled "research benchmark" field, never blended into the Phase 4 risk score or the Phase 5 anomaly score, and `insufficient_features` must remain the default behaviour for incompatible inputs.

## 10. Limitations of this study

- One dataset, no external validation; XGBoost and LightGBM not evaluated (not installed); no hyperparameter tuning for any model.
- Confidence intervals rest on 25 overlapping folds; the corrected intervals are approximations.
- Timings are from a loaded shared machine.
- Feature-to-`PeriodFinancials` mappings are name-based and unvalidated.
