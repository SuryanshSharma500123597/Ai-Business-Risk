# HGB Inference Architecture and Implementation

**Document scope:** M7-B — HistGradientBoosting (HGB) functional inference implementation.

**Status:** Implemented and validated — HGB inference is complete as a standalone, research/benchmark-only capability.

---

## 1. Overview

The HistGradientBoosting (HGB) module provides a complete inference lifecycle for a scikit-learn `HistGradientBoostingClassifier` trained on the UCI Taiwanese Bankruptcy Prediction benchmark dataset (94 usable features: the CSV has 95 feature columns and the constant ` Net Income Flag` is excluded; `random_state=42`).

**Semantic boundary:** HGB produces a `bankruptcy_probability` — it is **separate from** the Phase 4 `financial_risk_score` and Phase 5 `anomaly_score`. These three outputs must never be combined into an arbitrary weighted score.

**Research-only:** HGB is benchmark-only. It is **not** integrated into the production risk engine (see `docs/ml-engine/feature-compatibility.md`).

---

## 2. Module Structure

| File | Responsibility |
|------|---------------|
| `backend/ml_engine/models.py` | HGB configuration (`HIST_GRADIENT_BOOSTING_CONFIG`), `FittedHistGradientBoosting` dataclass, `predict_historic_gradient_boosting()` function |
| `backend/ml_engine/hist_gradient_boosting.py` | `HistGradientBoostingArtifact` dataclass, `load_hist_gradient_boosting_artifact()`, `run_hist_gradient_boosting_inference()`, threshold validation |
| `backend/ml_engine/contracts.py` | `ModelMetadata` (includes `hist_gradient_boosting_model_type`), `Provenance` |

---

## 3. Model Configuration

```python
HIST_GRADIENT_BOOSTING_CONFIG = {"random_state": 42}
```

- Matches the UCI benchmark methodology exactly
- All other scikit-learn `HistGradientBoostingClassifier` parameters remain at their defaults
- No `max_iter`, `early_stopping`, or other non-default parameters

**Feature count:** `HIST_GRADIENT_BOOSTING_N_FEATURES = 94` (the UCI schema after dropping the constant ` Net Income Flag`; corrected from 95 in Phase C)

---

## 4. Inference Lifecycle

### 4.1 Model Training (benchmark only)

Two separate commands are involved:

```bash
python -m backend.external_data.uci_benchmark     # benchmark results only
python -m backend.external_data.hgb_uci_pipeline  # persisted model artifact and metadata
```

`uci_benchmark` trains and evaluates four models (DummyClassifier, LogisticRegression, RandomForest, HistGradientBoosting) on the UCI 572 dataset and persists results to `data/processed/uci-bankruptcy/benchmark_results.json`. It does not write a model artifact.

`hgb_uci_pipeline` trains the HGB model on the stratified 80% split (seed 42), selects the threshold by cross-validation inside the training split, evaluates once on the held-out 20%, and writes the two artifact files described in 4.2 to `data/models/hgb_uci/`. It needs `data/raw/uci/data.csv`.

### 4.2 Artifact Persistence

A fitted HGB model is persisted as two files:

| File | Content |
|------|---------|
| `hist_gradient_boosting_model.joblib` | Fitted `HistGradientBoostingClassifier` estimator (via `joblib.dump`) |
| `hist_gradient_boosting_metadata.json` | `ModelMetadata` JSON (via Pydantic `model_dump_json`) |

**Metadata fields:**
- `model_type`: `"hist_gradient_boosting"`
- `model_version`: `"1.0.0"`
- `feature_schema_version`: `"uci572-94-v1"` for the UCI artifact (set by `hgb_uci_pipeline`). The literal `"1.0.0"` is the Phase 5 (27-feature) schema version: it is the `ModelMetadata` default and the fallback that inference reports only when no artifact metadata exists. Inference does not currently check the schema version.
- `feature_names`: List of expected feature names (94 for the UCI model, whitespace-stripped)
- `config`: training record with the keys `estimator`, `hyperparameters` (the scikit-learn parameters as fitted, defaults included), `random_state` (42), `split` (stratified, `test_size` 0.2, seed 42), `cv_folds` (5), `threshold_rule`, and `heldout_single_split` (single-split held-out metrics, noted as one split with 44 positives). The code constant in section 3 is only `{"random_state": 42}`.
- `random_state`: 42
- `threshold`: Selected classification threshold (0.0415 from UCI benchmark)
- `training_fingerprint`: SHA-256 of training data + config
- `provenance`: Generator seeds, registry version, feature schema version, model version, random state, input fingerprint

### 4.3 Artifact Loading

`load_hist_gradient_boosting_artifact(model_path, metadata_path)` loads and validates:

1. Both files must exist
2. Metadata must be valid JSON matching `ModelMetadata` schema
3. **Threshold validation:** Threshold must be numeric, finite, and in [0, 1]. Invalid thresholds cause the loader to return `None`.
4. Model is deserialized via `joblib.load`
5. Feature names are taken from metadata (or from `model.feature_names_in_` if available)

Returns `HistGradientBoostingArtifact | None`.

### 4.4 Inference

`run_hist_gradient_boosting_inference(artifact, features)` performs:

1. **Artifact validation:** Returns `status: "unavailable"` if artifact is None or invalid
2. **Feature presence:** Returns `status: "insufficient_features"` if features dict is None/empty
3. **Feature validation:** Each expected feature must be present, non-None, and finite (no NaN, no ±inf). Missing/invalid features are reported by name.
4. **Prediction:** If all features valid, runs `model.predict_proba()` and applies the metadata threshold
5. **Result:** Structured dict with `status`, `probability`, `classification`, `threshold`, and metadata

**Status values:**
- `"available"` — Inference completed successfully
- `"unavailable"` — Artifact missing or invalid
- `"insufficient_features"` — Features missing, None, NaN, or infinite

**No fabricated values:** Missing features are never zero-filled. Invalid input never produces a probability.

---

## 5. Structured Prediction Output

| Field | Type | Description |
|-------|------|-------------|
| `status` | `str` | `"available"`, `"unavailable"`, or `"insufficient_features"` |
| `probability` | `float \| None` | Bankruptcy probability in [0, 1], or `None` if unavailable |
| `classification` | `bool` | `True` if probability >= threshold |
| `threshold` | `float` | Classification threshold from validated metadata |
| `model_type` | `str` | `"hist_gradient_boosting"` |
| `feature_schema_version` | `str` | Artifact metadata value (`uci572-94-v1` for the UCI artifact); `"1.0.0"` only when no metadata exists |
| `model_version` | `str` | `"1.0.0"` |
| `missing_features` | `list[str] \| bool` | List of missing feature names, or `True` if artifact unavailable |
| `unavailable` | `bool` | `True` if inference could not run |
| `feature_count` | `int` | Number of expected features |

---

## 6. Error Handling

| Error Condition | Behavior |
|----------------|----------|
| Missing artifact files | Loader returns `None`; inference returns `status: "unavailable"` |
| Corrupted metadata JSON | Loader returns `None` (caught by `except Exception`) |
| Invalid threshold (< 0, > 1, NaN, ±inf) | Loader returns `None` |
| Missing required feature | Inference returns `status: "insufficient_features"`, `probability: None` |
| NaN / ±inf feature value | Treated as missing; inference returns `status: "insufficient_features"` |
| Extra unexpected features | Ignored; only expected features are used |
| Wrong model or feature-schema version | Metadata is accepted as-is; neither the model version nor the feature-schema version is enforced (deferred) |

---

## 7. Tests

HGB tests live in three files (41 test functions in total; some are parametrized):

- `backend/tests/agents/test_hgb_basic.py` (6 test functions; the pytest form of a former collection-time script): unavailable artifact, artifact with missing files, required result keys, rejection of invalid thresholds (-1.0, 1.1, NaN, +inf, -inf), acceptance of boundary thresholds (0.0, 1.0), and artifact versions reported in available results.
- `backend/tests/unit/test_hgb_inference.py` (26 test functions): model configuration and the 94-feature constant, artifact persist/reload round trip and determinism, inference statuses (available, unavailable, insufficient features for missing, empty, None, NaN and infinite inputs), extra and reordered features, and loader errors (missing model file, corrupted metadata, invalid and boundary thresholds).
- `backend/tests/unit/test_hgb_uci_pipeline.py` (9 test functions, synthetic data): feature-name cleaning, dropping the target and the constant column, threshold selection, pipeline determinism, the artifact files and metadata contract, reloaded inference matching `predict_proba`, missing-feature handling, rejection of a wrong feature count, and reproduction of the benchmark split on the real CSV (skipped when the raw CSV is absent).

---

## 8. References

- `backend/ml_engine/models.py:15-22` — HGB configuration
- `backend/ml_engine/models.py:25-53` — `FittedHistGradientBoosting` and `predict_historic_gradient_boosting`
- `backend/ml_engine/hist_gradient_boosting.py` — Artifact, loader, inference
- `backend/ml_engine/contracts.py:94-109` — `ModelMetadata`
- `data/processed/uci-bankruptcy/benchmark_results.json` — UCI benchmark results
- `docs/ml-engine/feature-compatibility.md` — Feature compatibility analysis