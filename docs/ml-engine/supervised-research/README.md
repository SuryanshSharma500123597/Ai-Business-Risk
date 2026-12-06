# Supervised research: consolidated report

Date: 2026-12-05. **Research and model development only.** No model is integrated, no application
behaviour changed, and nothing here is claimed to be production-ready.

> **Withheld from the public repository:** company-level files (event table, SEC verification and sample
> CSVs, per-company verdict modules), datasets, prepared rows and model files, because redistribution
> rights for the underlying source are unconfirmed. Links or commands that need them will not work in a
> clone. The reports below keep their aggregate results and negative findings.

| Document | Content |
|---|---|
| [Datasets and cleaning](datasets-and-cleaning.md) | Inventory, verification, quality checks |
| [Result tables](results-tables.md) | All metrics, variability, calibration, paired tests, leakage variants |
| [Analysis tables](analysis-tables.md) | Threshold sensitivity, reliability, precision at other base rates, importance |
| [Leakage and limitations](leakage-and-limitations.md) | Why the Polish scores are not accepted, and other concerns |
| [Application compatibility](application-compatibility.md) | Features the application has and lacks |
| [Hardware comparison](hardware-comparison.md) | CatBoost CPU against GPU, training times |

## Outcome

1. **No model is ready for integration.** None can be given the application's data without inventing
   or assuming inputs.
2. Only two datasets have a target: UCI Taiwanese and UCI Polish.
3. CatBoost has the highest AP on every labelled configuration. On Taiwanese the lead over HGB is
   0.011 and not distinguishable from noise.
4. LightGBM matches HGB: every difference is within 0.007 AP.
5. Polish scores are inflated by informative missingness and are not evidence of predictive ability.

## What was trained

| Dataset | HGB | Random Forest | Logistic Regression | CatBoost | LightGBM |
|---|---|---|---|---|---|
| UCI Taiwanese (94 features) | earlier, plus a balanced variant | earlier | earlier | **new** | not allocated |
| UCI Polish, 5 files x 64 ratios | earlier | earlier | earlier | **new** | **new** |
| UCI Polish, 5 files x 25 ratios | earlier | earlier | earlier | **new** | **new** |

New in this program: 11 CatBoost and 10 LightGBM runs. Earlier recorded results were reused, not
retrained or overwritten; HGB was refitted as a control (Taiwanese figures reproduced exactly).
The LightGBM and CatBoost Polish runs are supplementary: they are **not** part of the original
30-configuration experiment and justify no application use.

### Not trained

| Combination | Reason |
|---|---|
| Kaggle Bankruptcy with CatBoost or XGBoost | No target column |
| Financial Statements with HGB or CatBoost | No target; 12 companies |
| Slovak SME with CatBoost or Logistic Regression | No file held |
| XGBoost on anything | Allocated only to Kaggle (no target) and excluded by a [recorded decision](../xgboost-exclusion.md) |
| LightGBM on GPU | Installed build has no GPU or CUDA support |
| V4FinBench | Excluded: licensing unresolved, PF-8 not authorised |

[Phase A](../phase-a-ml-audit.md) states that LightGBM and CatBoost are not installed. CatBoost 1.2.10
has since been installed in the project environment by the user; LightGBM 4.7.0 was found in the
system Python 3.10. Neither is a declared project dependency.

## Cleaning and preprocessing

- Taiwanese: one constant column dropped (95 to 94). No missing values, duplicates or conflicts.
- Polish: 401 exact duplicate rows removed before splitting; horizons never pooled; missing values
  handled natively (HGB, LightGBM, CatBoost) or by a median imputer fitted on training folds.
- No outlier removal, resampling or imputation before splitting. Source files unchanged.

## Method

Repeated stratified 5x5 cross-validation, seed 42, identical outer folds for every model, default
parameters without tuning, threshold and calibrator chosen inside each training fold. AP (PR-AUC) is
the main measure because positives are 3% to 7% of rows. Scores are not comparable between datasets.

## Per dataset

Raw probabilities; all values in [result tables](results-tables.md).

| Dataset | No-skill AP | Highest AP | HGB AP | Highest recall | Highest precision | Lowest FPR | Smallest spread |
|---|---|---|---|---|---|---|---|
| Taiwanese | 0.032 | CatBoost 0.499 | 0.488 | HGB balanced 0.564 | CatBoost 0.444 | CatBoost 0.024 | HGB |
| Polish 5year | 0.070 | CatBoost 0.820 | 0.806 | CatBoost | CatBoost | CatBoost | LightGBM |
| Polish 4year | 0.053 | CatBoost 0.746 | 0.731 | CatBoost | CatBoost | CatBoost | Logistic Regression |
| Polish 3year | 0.047 | CatBoost 0.696 | 0.675 | CatBoost | CatBoost | HGB | Logistic Regression |
| Polish 2year | 0.039 | CatBoost 0.706 | 0.696 | CatBoost | HGB | HGB | Logistic Regression |
| Polish 1year | 0.039 | CatBoost 0.797 | 0.782 | CatBoost | CatBoost | CatBoost | Logistic Regression |
| 5year, 25 ratios | 0.070 | CatBoost 0.587 | 0.556 | CatBoost | CatBoost | CatBoost | Logistic Regression |
| 4year, 25 ratios | 0.053 | CatBoost 0.447 | 0.422 | CatBoost | CatBoost | CatBoost | Logistic Regression |
| 3year, 25 ratios | 0.047 | CatBoost 0.334 | 0.284 | Logistic Regression | CatBoost | CatBoost | Logistic Regression |
| 2year, 25 ratios | 0.039 | CatBoost 0.287 | 0.266 | Logistic Regression | CatBoost | CatBoost | Logistic Regression |
| 1year, 25 ratios | 0.039 | CatBoost 0.259 | 0.210 | Logistic Regression | CatBoost | CatBoost | Logistic Regression |

(Polish file names count backwards: `5year` forecasts 1 year ahead, `1year` forecasts 5.)

"Smallest spread" for Logistic Regression is stability at a much lower score, not a reason to prefer it.

- **Imbalance:** on Taiwanese, CatBoost at its fold-chosen threshold finds 55% of failures and 56% of
  its alerts are false. At the best-F1 point of the single-run analysis, the same recall and
  false-positive rate would give a precision of about 0.27 at a 1% base rate.
- **Calibration:** CatBoost has the lowest calibrated Brier score on all 11 configurations. Class-
  weighted Logistic Regression is badly calibrated before calibration.
- **Recall costs precision:** reaching 90% recall on Taiwanese takes precision to about 0.15.
- **Paired tests against HGB** (unadjusted): CatBoost p < 0.05 on Polish `3year` and on the 25-ratio
  `5year`, `4year`, `3year` and `1year` sets; not on Taiwanese or the other configurations.
- **Cost:** on Taiwanese, CatBoost took about 20 s per fit and HGB under 1 s (indicative; measured
  under different load).

## Shortlist (research only)

| Use | Candidate | Why | Blocker |
|---|---|---|---|
| Taiwanese benchmark | HGB | Within noise of the best, smallest spread, far cheaper, artifact already exists | 0 of 94 features map to the application |
| Taiwanese benchmark, alternative | CatBoost | Highest AP, precision and calibrated Brier | Same, and it is not a declared dependency |
| Polish, any | none | Leakage | [Leakage](leakage-and-limitations.md) and [compatibility](application-compatibility.md) |
| Kaggle, Financial Statements, Slovak | none | No target or no data | - |

There is no universal winner, and a higher score on Polish is not a reason to prefer a model.

## Application compatibility

Details in [application compatibility](application-compatibility.md). Taiwanese: no established
mapping for any of 94 columns. Polish 64 ratios: 39 are missing or unconfirmed. Polish 25 ratios:
arithmetic is possible from complete annual statements, but definitions, one unit, two meanings of
"sales", the previous-year requirement and the population do not match well enough. The deterministic
risk score, the Isolation Forest findings and any future supervised prediction remain separate outputs.

## GPU

LightGBM has no GPU support in the installed build. CatBoost runs on the RTX 3050 Ti, but with GPU
default settings one fit took 33 to 40 s against 11 to 14 s on the CPU
([hardware comparison](hardware-comparison.md)). A single unsaved trial with the CPU's boosting type
(`Plain`) on the GPU took 6 to 7 s per fit; it was not repeated or recorded and is not a result. All
study results are CPU results.

## Reproducing and artifacts

Commands, from the repository root (existing outputs are never overwritten):

```
.venv\Scripts\python.exe -m backend.external_data.supervised.audit_datasets
.venv\Scripts\python.exe -m backend.external_data.supervised.catboost_runs
<Python 3.10 with LightGBM> -B backend/external_data/supervised/lightgbm_polish.py
.venv\Scripts\python.exe -m backend.external_data.supervised.analyse <dataset> --models <names>
.venv\Scripts\python.exe -m backend.external_data.supervised.gpu
.venv\Scripts\python.exe -m backend.external_data.supervised.tables
```

Kept locally under `data/`. Model files (`*.joblib`) and logs are ignored by Git; the JSON results
and metadata are **not** ignored and show as untracked. Nothing here has been committed.

- `data/processed/supervised/research/`: results, analyses, audit, GPU benchmark, `logs/`,
  `artifact-manifest.json` (55 models, all hashes match: 34 earlier, 21 new)
- `data/models/supervised/`: models with metadata (dataset hash, feature names, parameters, versions)

Model files are `joblib` pickles: load only files whose hash matches the manifest.

## Recommended next step

Do not integrate. If supervised prediction is still wanted, the blocker is data, not model choice:
obtain labelled company data with documented definitions, observation dates and a forecast horizon,
whose features the application actually collects.
