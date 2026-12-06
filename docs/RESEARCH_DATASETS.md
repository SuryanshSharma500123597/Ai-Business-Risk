# Datasets used by the models (for the research paper)

Compiled 2026-12-05 from the project records. Figures are quoted from saved results; no experiment was rerun and
no hash was recomputed. Details: [dataset register](DATASET_REGISTER.md),
[supervised research](ml-engine/supervised-research/README.md).

## 1. Which model used which data

| Model | Data | Role |
|---|---|---|
| Isolation Forest (27 features) | Each company's own periods; evaluated on synthetic series | **The only ML model in the application** (experimental, off by default) |
| Rolling z-score / IQR rule | Same synthetic series | Evaluation comparator only |
| Isolation Forest and rule, external run | Kaggle Bankruptcy, Kaggle Financial Statements | Unlabelled portability test |
| HGB, HGB balanced, Random Forest, Logistic Regression, CatBoost | UCI Taiwanese | Research only |
| HGB, Random Forest, Logistic Regression, CatBoost, LightGBM | UCI Polish (5 horizons x 2 feature sets) | Research only |
| CatBoost, HGB, Logistic Regression, size-only and warning-sign baselines | OpenFundex | Research only |
| None trained | V4FinBench (data preparation only) | Not run |
| None | XGBoost (excluded from scope) | - |

SHAP explains Isolation Forest flags and has no training data. The risk engine is rule and formula based. The LLM
used for explanations was not trained in this project.

## 2. Labelled datasets

### 2.1 UCI Taiwanese Bankruptcy Prediction (UCI id 572)

| Item | Value |
|---|---|
| DOI / licence | 10.24432/C5004D / CC BY 4.0 |
| Source | Taiwan Economic Journal, 1999-2009 |
| Size | 6,819 rows; 95 features, 94 used (constant `Net Income Flag` dropped) |
| Classes | 220 bankrupt (3.23%), 6,599 other |
| Quality | No missing values, no duplicates |
| Evaluation | Repeated stratified 5x5 cross-validation, seed 42; threshold chosen inside training folds; no tuning |
| SHA-256 (CSV) | `67bf2e7c75490f7ad3f76bbce57d49cdc25967cdab607527b94f944863fa14d8` |
| Limits | No dates, company IDs or documented horizon; columns rescaled in an undocumented way |

| Model | Average precision | ROC-AUC | Precision | Recall | F1 |
|---|---|---|---|---|---|
| CatBoost | 0.499 | 0.945 | 0.444 | 0.549 | 0.485 |
| HGB balanced | 0.491 | 0.938 | 0.415 | 0.564 | 0.472 |
| HGB | 0.488 | 0.939 | 0.429 | 0.560 | 0.481 |
| Random Forest | 0.424 | 0.938 | 0.382 | 0.511 | 0.431 |
| Logistic Regression | 0.342 | 0.886 | 0.386 | 0.477 | 0.421 |

CatBoost over HGB: +0.011 AP, p = 0.54 (not significant). No-skill AP 0.032.

The saved HGB artifact is separate: stratified 80/20 split, AP 0.524, ROC-AUC 0.954 (44 test positives, high
variance).

### 2.2 UCI Polish Companies Bankruptcy (UCI id 365)

| Item | Value |
|---|---|
| DOI / licence | 10.24432/C5F600 / CC BY 4.0; underlying source EMIS, whose terms are not established |
| Size | 43,405 rows; 43,004 after removing 401 exact duplicates; 64 financial ratios |
| Feature sets | All 64, and 25 that the application could compute |
| Evaluation | Same 5x5 cross-validation; horizons never pooled |
| Limits | No company ID or date; rows lacking `Attr20` removed by the publisher |

| File | Years ahead | Rows after de-duplication | Bankrupt | Rate | HGB AP (64 / 25) | CatBoost AP (64 / 25) |
|---|---|---|---|---|---|---|
| 5year | 1 | 5,850 | 408 | 6.97% | 0.806 / 0.556 | 0.820 / 0.587 |
| 4year | 2 | 9,710 | 513 | 5.28% | 0.731 / 0.422 | 0.746 / 0.447 |
| 3year | 3 | 10,416 | 493 | 4.73% | 0.675 / 0.284 | 0.696 / 0.334 |
| 2year | 4 | 10,083 | 398 | 3.95% | 0.696 / 0.266 | 0.706 / 0.287 |
| 1year | 5 | 6,945 | 271 | 3.90% | 0.782 / 0.210 | 0.797 / 0.259 |

**Do not report these as predictive ability.** Missingness is informative: `Attr27` is missing 25-41 points more
often for bankrupt rows, and missing-value flags alone reach AP 0.22-0.47. Report them only with this caveat.
LightGBM was within 0.007 AP of HGB throughout; it ran under Python 3.10 with scikit-learn 1.7.2.

### 2.3 OpenFundex (US SEC filings)

| Item | Value |
|---|---|
| Author / URL | Luke Danielson, 2026, https://github.com/danielukea/openfundex |
| Licence | CC BY 4.0 as stated on the dataset card (not independently verified) |
| Full release | 357,510 records, 14,886 companies |
| Study subset | Annual, point-in-time, non-financial, positive total assets: 50,950 rows, 8,581 companies, 331 positives |
| Label | Bankruptcy 1-365 days after the filing date; 37 companies removed after checking filings on SEC EDGAR |
| Features | 14: log total assets and 13 financial ratios, clipped to training 1st/99th percentiles |
| Train | Filings 2010-2017: 24,399 rows, 130 positives |
| Validation | Filings 2019-2020: 6,567 rows, 69 positives |
| Test | Filings 2022 to March 2025: 13,325 rows, 4,552 companies, 112 positives |

| Model (test) | PR-AUC | ROC-AUC | Recall | Precision |
|---|---|---|---|---|
| CatBoost (chosen on validation) | 0.055 | 0.881 | 0.509 | 0.049 |
| HGB | 0.045 | 0.842 | 0.455 | 0.050 |
| Warning-sign count | 0.024 | 0.786 | 0.000 | 0.000 |
| Logistic Regression | 0.012 | 0.607 | 0.098 | 0.018 |
| Size only | 0.011 | 0.624 | 0.000 | 0.000 |

Recall and precision are at the threshold set for a 5% alert rate on validation; test alert rates differed
(CatBoost 8.8%). No-skill PR-AUC 0.0084.

Disclose in the paper:

- Test-year distributions and labels had been inspected before the protocol was frozen.
- A later check found three "confirmed" labels wrong (subsidiary or affiliate filings): one in train, one in
  validation, one in a gap year. The experiment was not rerun.
- Only positive labels were reviewed; companies recur across splits; no claim for private or non-US companies.

## 3. Synthetic data (anomaly detection)

| Item | Value |
|---|---|
| Generator | `backend/data_engine/ingest/synthetic.py`, deterministic by seed |
| Companies | 90: 3 sectors x 3 health states x 10, seeds 20001-20090, medium size, monthly |
| Scenarios | 7 per company: clean, and mild/strong cost, margin and receivable anomalies of 3 months |
| Series | 630 at 36 months (primary) and 630 at 24 months (secondary) |
| Isolation Forest | 200 trees, seed 42, expected flag rate 4/24, fitted per company |
| Rule | Window 12, minimum 8, z 3.0, IQR multiplier 1.5 |

| 36 months, injected series | Precision | Recall | F1 | False-positive rate | PR-AUC |
|---|---|---|---|---|---|
| Isolation Forest | 0.604 | 0.972 | 0.743 | 0.078 | 0.956 |
| Rule | 0.165 | 0.999 | 0.282 | 0.629 | 0.642 |

Isolation Forest is fitted on the whole series (it sees later periods) while the rule uses earlier ones only. This
says nothing about real-company detection.

## 4. Unlabelled external datasets

| Item | Kaggle Bankruptcy | Kaggle Financial Statements |
|---|---|---|
| Kaggle ID | `lupitaastari/bankruptcy` | `rish59/financial-statements-of-major-companies2009-2023` |
| Size | 5,000 rows, `ID` + 64 ratios | 161 rows, 23 columns, 12 companies, 2009-2023 |
| Rows flagged | 834 | 27 |
| Licence shown | "Unknown" | DbCL 1.0 (review pending) |
| Original source | Not established | Not established |

Neither has outcome labels, so no accuracy measure exists for them.

**Conflict in the project records:** the external evaluation report calls Kaggle Bankruptcy "Taiwanese"
competition data, while the dataset register reports Polish companies from EMIS (secondary source). Do not state
its country in the paper without checking.

## 5. Held or examined, but no model trained

| Dataset | Size | Status |
|---|---|---|
| V4FinBench (Kaggle `sebastiantomczak10/v4-group-corporate-bankruptcy`) | Task file 996,500 x 143; eligible 811,749 rows, 3,054 positives | Protocol frozen, data preparation verified, training not authorised; licence questions open |
| US Bankruptcy Dataset (NathanZane, CC0) | - | Label cross-check only |
| sowide American bankruptcy dataset | - | Rejected: labels and columns contradict its documentation |

Test fixtures and golden files are software tests, not research data. Manually entered application data has no
labels and was not used for research.

## 6. Before submitting

- Verify the introductory papers yourself; these are from general knowledge, not project records: Liang et al.
  (2016), *European Journal of Operational Research* (Taiwanese); Zięba, Tomczak and Tomczak (2016), *Expert
  Systems with Applications* (Polish).
- Do not compare scores across datasets: base rates, labels and splits differ.
- Do not redistribute the raw Kaggle or EMIS-derived files.
