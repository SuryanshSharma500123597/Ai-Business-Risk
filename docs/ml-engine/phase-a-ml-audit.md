# Phase A: ML architecture and dataset audit

Date: 2026-12-04. Read-only audit: no model was trained, nothing was installed, no dataset or artifact was changed,
and no live request was made. This document authorises nothing; Phase B needs separate approval.

How to read a fact: **measured** = computed from the local file in this audit; **recorded** = taken from the
[dataset register](../DATASET_REGISTER.md) or another project document, not re-checked; **unverified** = general
knowledge about a dataset that the project does not hold.

## 1. What this audit found first

1. **Only one local dataset can be used for supervised work today without further decisions: UCI Taiwanese.**
   V4FinBench has labels but its experiment is not authorised (PF-8).
2. **UCI Polish and the Slovak SME dataset are not in the project.**
3. **The local Kaggle bankruptcy file has no target.** It is reported to be the unlabelled test file; the labelled
   companion is a different row set and is not held. No model can be trained on it.
4. **Financial Statements has no target** and covers 12 companies.
5. **No existing supervised model can take the application's data.** Integration depends on training on features
   the application can compute, not on the model family.
6. **XGBoost, LightGBM and CatBoost are not installed**, and XGBoost is excluded by a recorded decision.

## 2. Existing ML architecture

| Part | Where | State |
|---|---|---|
| 27-feature builder | `backend/ml_engine/features.py` | In the application: 14 ratios, cash cycle, 6 deltas, 6 rolling volatilities |
| Isolation Forest | `backend/ml_engine/models.py` (200 trees, `max_samples=auto`, seed 42, median/IQR scaling) | In the application: fitted at run time on the company's own periods (`ml_anomaly` node), off unless `include_ml`; loads no saved model |
| Anomaly threshold | `ml_anomaly` node, expected anomaly rate | Unchanged by this audit |
| Rule baseline, evaluation | `baseline.py`, `evaluate.py` | Anomaly comparison (ROC-AUC, PR-AUC, precision/recall) |
| Explanations | `explain.py` (SHAP) | The independent SHAP check's recorded verdict is FAIL |
| Artifact save/load | `train.py` | Isolation Forest artifacts; checks the feature schema |
| API | `GET /analyses/{id}/anomalies`, `/explanations` | In the application |
| HGB inference | `hist_gradient_boosting.py` | Research only; no application code calls it (tested) |
| HGB training | `backend/external_data/hgb_uci_pipeline.py`; artifact in `data/models/hgb_uci/` (model file local only) | Research only |
| UCI benchmark | `uci_benchmark.py`: Logistic Regression, Random Forest, HGB | Research only |
| Kaggle experiments | `backend/external_data/` | Unsupervised anomaly research |
| V4FinBench | `scripts/v4finbench_hgb_distress.py` | Data preparation and verification only; nothing fitted |
| XGBoost, LightGBM, CatBoost | none | Never installed or run |

### HGB on UCI Taiwanese (recorded, [model comparison](model-comparison.md))

Repeated stratified 5x5 cross-validation, no tuning:

| Model | Average precision | ROC-AUC | F1 |
|---|---|---|---|
| HGB default | 0.488 | 0.939 | 0.481 |
| Random Forest | 0.424 | 0.938 | 0.431 |
| Logistic Regression | 0.342 | 0.886 | 0.421 |

No-skill average precision is 0.032. At the chosen threshold, pooled precision is about 0.42. There are no dates or
company identifiers, so out-of-time and company-grouped validation are impossible. The earlier single-split figure
(AP 0.524) is one favourable draw.

## 3. Dataset inventory

| Dataset | Local location | Rows x columns | Target and classes | Missing / duplicates | Periods, horizon | Licence and provenance |
|---|---|---|---|---|---|---|
| UCI Taiwanese | `data/raw/uci/data.csv` | 6,819 x 96 (measured) | `Bankrupt?`: 6,599 / 220 (3.23%) | 0 missing, 0 duplicate rows (measured); 1 constant column | 1999-2009; no dates per row, no stated horizon | CC BY 4.0 (recorded) |
| UCI Polish | **not present** | unverified: five files, one per horizon, 64 ratios | unverified: bankrupt flag | unverified: has missing values | unverified: 2000-2013, 1-5 years | unverified: CC BY 4.0; must be checked at download |
| Kaggle bankruptcy | `data/raw/kaggle/bankruptcy/Bankruptcy.csv` | 5,000 x 65: `ID`, `Attr1`-`Attr64` (measured) | **none** | 0 missing, 0 duplicate rows, 14 rows repeating another's features (measured) | none | Licence shown as "Unknown"; original source unestablished (recorded) |
| Financial Statements | `data/raw/kaggle/financial statements/Financial Statements.csv` | 161 x 23 (measured) | **none** | 1 missing (market cap), 0 duplicates (measured) | annual 2009-2023, 12 companies | DbCL/ODbL shown; compliance review pending (recorded) |
| V4FinBench | `data/raw/v4finbench/*.parquet` | task 996,500 x 143; base 1,106,879 x 142 (recorded) | rule-defined distress, h=1: 3,054 of 811,749 eligible (0.376%) | no exact duplicates, `(emis_id, year)` unique; some columns over 10% missing (recorded) | 2006-2021; train ≤2014, validation 2015-16, test 2017-19 | CC BY 4.0 as read earlier; EMIS terms unresolved (recorded) |
| Slovak SME | **not present**; not named in any project document | unknown | unknown | unknown | unknown | unknown |

Feature types: UCI Taiwanese, Kaggle bankruptcy and V4FinBench features are numeric (mainly ratios). Financial
Statements mixes amounts, ratios, per-share values and text (company, category); its units are not uniform.
V4FinBench was not re-read in this audit.

### Leakage and suitability

| Dataset | Leakage risks | Classification | Regression | Anomaly | Forecasting |
|---|---|---|---|---|---|
| UCI Taiwanese | Same firm may be in train and test; random split is not out-of-time; undocumented rescaling | Yes, research | No target | Possible | No |
| UCI Polish | Horizon files must not be mixed; company identity not available (unverified) | Expected yes | No | Possible | No |
| Kaggle bankruptcy | Likely overlaps the UCI Polish source: do not use one to "externally validate" the other without checking | **No** | No | Yes (done) | No |
| Financial Statements | Ratios derived from the same statements; same companies across years | **No** | Too small | Yes (done) | Too small to be defensible |
| V4FinBench | The three label ratios and proxies must stay excluded; company grouping and label-resolution purge required; censored rows are not negatives; prevalence differs between train and test | Yes, research, once authorised | No | Possible | Distress one report ahead only |
| Slovak SME | unknown | unknown | unknown | unknown | unknown |

## 4. Model-to-dataset compatibility

| Dataset | Requested | Verdict | Recommended |
|---|---|---|---|
| UCI Taiwanese | HGB, CatBoost | Compatible | HGB (exists), Logistic Regression and Random Forest as baselines; CatBoost and LightGBM if installation is approved. Tuning must be nested |
| UCI Polish | CatBoost, LightGBM | Blocked: not held | After acquisition: Logistic Regression, HGB, CatBoost, LightGBM, one model per horizon |
| Kaggle bankruptcy | CatBoost, XGBoost | **Rejected**: no target | Keep for anomaly research. Revisit only if a labelled file with acceptable terms is obtained |
| Financial Statements | HGB, CatBoost | **Rejected**: no target, 12 companies | Keep for anomaly and risk-mapping research. Do not invent labels |
| V4FinBench | CatBoost, LightGBM, XGBoost (research) | Conflicts with current records | The frozen protocol allows HGB only and PF-8 is not authorised. Other families need a separate protocol |
| Slovak SME | CatBoost, Logistic Regression | Cannot be assessed | Identify the exact dataset first |

HGB and LightGBM are similar histogram-boosting methods, so a large gain from adding LightGBM should not be assumed.
CatBoost's main advantage is categorical features, and the usable datasets here are almost entirely numeric.

## 5. Feature compatibility

| Pair | Finding |
|---|---|
| Taiwanese 94 vs application 27 | No mapping is established. The columns are rescaled (for example median current ratio 0.0106). Unchanged from the accepted [HGB blocker](hgb-integration-blocker.md) |
| Taiwanese vs any other dataset | Different definitions and scaling; do not merge |
| Kaggle `Attr1`-`Attr64` vs application | Column meanings are not recorded in the project. Believed to follow the Polish dataset's definitions (unverified) |
| Polish vs application | **The most promising route**, if its documented definitions are confirmed: ratios of statement items. Gaps expected: the application has no retained earnings or fixed-asset fields, and it often holds monthly data while the dataset is annual |
| V4FinBench vs application | No mapping recorded. The protocol requires a validation gate and an annual-snapshot adapter before any compatibility claim |
| Financial Statements vs application | Some statement items correspond by name only; units and definitions would need checking, and there is no target anyway |
| Application 27 | Built for anomaly detection on one company's history. It stays as it is |

A supervised model for the application should therefore have its **own** feature builder, on annual figures, with
an explicit "insufficient features" result. It must not reuse or change the Isolation Forest pipeline. Monthly data
must not be fed to an annual model without an approved annualisation method (the open period-length finding).

## 6. Limitations of what exists

- HGB: modest precision, no horizon, 1999-2009 Taiwanese firms, 220 positives, cannot score application data.
- The HGB loader unpickles the model file without checking its hash. Fix before any application code loads a model.
- Isolation Forest: fitted on very few periods per company; flags a fixed share of them; measured on synthetic data.
- SHAP independent check: FAIL. The roadmap's Stage 3 gate has not passed.
- No supervised model has company-grouped and out-of-time validation.
- Calibrated probabilities hold only for the training dataset's prevalence.

## 7. Proposed training architecture (Phase B)

A separate research package, for example `backend/ml_supervised/` (offline code; the application imports only the
inference module):

- one **dataset adapter** per dataset: pinned file hash, schema check, target, groups and time column if any;
- shared **splitting**: company-grouped and temporal where the data allows; otherwise repeated stratified CV,
  stated as a limitation;
- **preprocessing inside the fold** only;
- a small **model registry** (Logistic Regression, Random Forest, HGB first);
- class weights only if justified on training data;
- shared **evaluation**: PR-AUC, ROC-AUC, precision, recall, F1, false-positive rate, Brier, calibration error,
  timing, with intervals;
- **artifacts**: model, feature names and order, units, threshold, versions, data hash, model-file hash, limitations.

Decide the selection rule before running anything.

## 8. Proposed integration sequence

1. Decide: datasets to acquire, packages to install, and whether XGBoost is reopened.
2. Build the pipeline and reproduce the recorded Taiwanese HGB result exactly.
3. Compare models on Taiwanese data (research only).
4. Obtain UCI Polish with its licence checked; confirm each feature definition.
5. Decide which ratios the application can compute; train on **only those**, and report what is lost against the
   full-feature model.
6. Integrate that one model: own inference service, hash check, schema validation, "insufficient features" default,
   a separate API field and a separate, labelled UI panel. Never combined with the risk score or anomaly score.
7. V4FinBench only if PF-8 is granted, following its protocol.

If step 4 or 5 fails, the honest result is a research comparison with **no** integrated supervised model.

## 9. Files likely to change in Phase B

| Purpose | Files |
|---|---|
| New training code | `backend/ml_supervised/` (new), new tests under `backend/tests/unit/` |
| Inference and API | a new service and schema under `backend/app/`, `backend/app/api/analyses.py` |
| Frontend | `frontend/src/api/types.ts`, `queries.ts`, a new component, its tests |
| Dependencies (approval needed) | `pyproject.toml`, `requirements-lock.txt` |
| Exclusion tests (replace on purpose) | `test_hgb_not_in_application.py`; `test_xgboost_not_in_application.py` if XGBoost is reopened |
| Records | dataset register, HGB blocker, XGBoost record, model comparison, academic documents, API document |

Not to change: `backend/risk_engine/`, `backend/ml_engine/features.py`, the Isolation Forest configuration and
node, `backend/simulation/`, golden files.

## 10. Risks and unresolved issues

- **Licensing:** Kaggle bankruptcy "Unknown"; Financial Statements compliance unreviewed; V4FinBench EMIS terms and
  identifier redistribution unresolved; Polish and Slovak unchecked. Tracked `explanations.json` files still carry
  raw values; the repository must stay private.
- **Scientific:** no integrated model may be called validated for the application's users: the training firms are
  foreign, listed or Polish, and older than the data users enter.
- **Governance:** the recorded decisions (XGBoost excluded, HGB blocked, PF-8 unauthorised) must be changed
  explicitly, not worked around.
- **XGBoost reopening needs:** your approval; an evaluation plan fixing dataset, licence, features, label, splits,
  metrics and decision rule; a separate approval to install; a deliberate change to the exclusion test.
- **Repository:** a large amount of earlier work is still uncommitted. Committing it before Phase B would keep the
  two bodies of work separable.
