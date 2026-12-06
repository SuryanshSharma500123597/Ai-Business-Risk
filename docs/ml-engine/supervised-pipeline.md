# Supervised research pipeline (Phase B, step 1)

Date: 2026-12-04. **Research only.** Nothing here is used by the application. Scope: UCI Taiwanese Bankruptcy; no
installs or downloads. See the [Phase A audit](phase-a-ml-audit.md) for the datasets and their limits.

## Code

`backend/external_data/supervised/` (inside the research package, which tests confirm the application never
imports; the audit had proposed a separate `ml_supervised/` package):

| File | Contents |
|---|---|
| `datasets.py` | Registered datasets with a pinned SHA-256; feature validation (names, order, numeric, finite) |
| `models.py` | HGB (default and balanced), Random Forest, Logistic Regression; median imputer for the last two when values are missing |
| `evaluate.py` | Repeated stratified 5x5 cross-validation (company-grouped when groups exist); threshold and calibrator chosen inside the training fold |
| `artifacts.py` | Model plus JSON metadata; a model file is loaded only if its SHA-256 matches |
| `run.py` | `python -m backend.external_data.supervised.run uci_taiwanese` |

Tests: `backend/tests/unit/test_supervised_pipeline.py`.

Outputs: `data/processed/supervised/uci-taiwanese/comparison.json` and `data/models/supervised/uci-taiwanese/`
(model binaries are Git-ignored).

## Result

All 56 fold-mean metrics equal the recorded [Phase C comparison](model-comparison.md) exactly (largest difference
0.0; same environment, Python 3.12.10 and scikit-learn 1.9.1). The false-positive rate is new.

Raw probabilities, mean over 25 folds:

| Model | AP | ROC-AUC | Precision | Recall | F1 | False-positive rate | Brier | ECE | Fit s |
|---|---|---|---|---|---|---|---|---|---|
| HGB default | 0.488 | 0.939 | 0.429 | 0.560 | 0.481 | 0.026 | 0.024 | 0.023 | 0.7 |
| HGB balanced | 0.491 | 0.938 | 0.415 | 0.564 | 0.472 | 0.028 | 0.025 | 0.021 | 11.0 |
| Random Forest | 0.424 | 0.938 | 0.382 | 0.511 | 0.431 | 0.028 | 0.024 | 0.009 | 1.7 |
| Logistic Regression | 0.342 | 0.886 | 0.386 | 0.477 | 0.421 | 0.026 | 0.094 | 0.152 | 0.1 |

Calibration lowers the calibration error of HGB default from 0.023 to 0.010 and of Logistic Regression from 0.152
to 0.007, at a slightly lower AP. No-skill AP is 0.032. Times are indicative.

**Selected for this task: HGB default.** The balanced variant's AP is not meaningfully different and it fits more
slowly. This selects a research model for this dataset only.

## Limitations

- No dates or company identifiers: no out-of-time or company-grouped validation.
- No hyperparameter tuning is implemented.
- Saved models are fitted on a stratified 80% split with the raw-probability threshold; calibrators are not saved.
- Temporal splitting and a group-aware hold-out are not implemented.
- The hash check detects a changed model file, not an attacker who can rewrite the metadata too.
- The older HGB loader (`backend/ml_engine/hist_gradient_boosting.py`) still loads without a hash check.
- More than half of the alerts are false at this dataset's prevalence.
