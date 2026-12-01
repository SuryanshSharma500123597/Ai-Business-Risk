"""Deterministic, network-free training pipeline for the UCI 572 HGB artifact.

Phase C of the supervised-model work. This module builds the 94-feature frame
from the UCI Taiwanese Bankruptcy Prediction CSV (the constant column
`` Net Income Flag`` is dropped, so the schema has 94 features, not 95), trains
a scikit-learn ``HistGradientBoostingClassifier`` on the stratified 80% training
split (seed 42), chooses the operating threshold by cross-validation on the
training partition only, and persists a joblib model plus a ``ModelMetadata``
JSON file that the existing ``backend.ml_engine.hist_gradient_boosting`` loader
can read.

Scope and honesty constraints:

- The model is a research/standalone artifact. The UCI columns are undocumented,
  rescaled ratios (many sit inside [0, 1] with extremely narrow ranges), so
  ratios computed from application financials are NOT comparable to them.
- The dataset has no company identifier, no date and no documented horizon; a
  random split is not out-of-time validation.
- The held-out split is touched exactly once, after the threshold is fixed.
- No network access, no randomness other than the fixed seed.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    precision_recall_curve,
    roc_auc_score,
)
from sklearn.model_selection import StratifiedKFold, train_test_split

from backend.external_data.uci_bankruptcy import (
    TARGET_COLUMN,
    UCI_ATTRIBUTION,
    UCI_DOI,
    UCI_LICENSE,
    load_feature_frame,
    sha256_file,
)
from backend.ml_engine.contracts import MODEL_VERSION, ModelMetadata, Provenance
from backend.ml_engine.hist_gradient_boosting import (
    MODEL_ARTIFACT_FILENAME,
    MODEL_METADATA_FILENAME,
    HistGradientBoostingArtifact,
    load_hist_gradient_boosting_artifact,
)

RANDOM_STATE = 42
TEST_SIZE = 0.20
CV_FOLDS = 5

# Distinct from the Phase 5 27-feature schema ("1.0.0"): this one is the UCI 94.
UCI_FEATURE_SCHEMA_VERSION = "uci572-94-v1"
EXPECTED_N_FEATURES = 94

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CSV = REPO_ROOT / "data" / "raw" / "uci" / "data.csv"
DEFAULT_OUT_DIR = REPO_ROOT / "data" / "models" / "hgb_uci"


@dataclass(frozen=True)
class TrainedHGB:
    """Result of training: the fitted model, threshold and held-out metrics."""

    model: HistGradientBoostingClassifier
    feature_names: list[str]
    threshold: float
    n_train: int
    n_train_positive: int
    n_test: int
    n_test_positive: int
    training_fingerprint: str
    heldout: dict[str, Any]


def clean_feature_names(columns: list[str]) -> list[str]:
    """Strip the leading/trailing whitespace found in the raw UCI headers.

    Order is preserved; names must remain unique after stripping.
    """
    names = [str(c).strip() for c in columns]
    if len(set(names)) != len(names):
        raise ValueError("feature names are not unique after whitespace stripping")
    return names


def build_feature_frame(csv_path: str | Path = DEFAULT_CSV) -> tuple[pd.DataFrame, np.ndarray]:
    """Return the cleaned feature frame (94 columns) and the 0/1 target array."""
    frame, target = load_feature_frame(csv_path)
    frame = frame.astype("float64")
    frame.columns = pd.Index(clean_feature_names([str(c) for c in frame.columns]))
    if TARGET_COLUMN in frame.columns:
        raise ValueError("target column leaked into the feature frame")
    return frame, target.to_numpy(dtype="int64")


def new_model() -> HistGradientBoostingClassifier:
    """Default-hyperparameter HGB with the fixed seed (matches the benchmark)."""
    return HistGradientBoostingClassifier(random_state=RANDOM_STATE)


def select_threshold(
    X: np.ndarray,
    y: np.ndarray,
    *,
    n_splits: int = CV_FOLDS,
    random_state: int = RANDOM_STATE,
) -> float:
    """Pick the F1-maximising threshold on out-of-fold training predictions.

    Only the data passed in is used; callers pass the training partition.
    A fresh model is cloned per fold.
    """
    skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=random_state)
    oof = np.zeros(len(y), dtype="float64")
    for tr, va in skf.split(X, y):
        fold_model = new_model().fit(X[tr], y[tr])
        oof[va] = fold_model.predict_proba(X[va])[:, 1]
    precision, recall, thresholds = precision_recall_curve(y, oof)
    if len(thresholds) == 0:
        return 0.5
    denom = precision + recall
    f1 = np.divide(2 * precision * recall, denom, out=np.zeros_like(precision), where=denom > 0)
    return float(thresholds[int(np.argmax(f1[: len(thresholds)]))])


def compute_fingerprint(X: np.ndarray, y: np.ndarray, config: dict[str, Any]) -> str:
    """SHA-256 over the training matrix bytes, labels and the JSON config."""
    h = hashlib.sha256()
    h.update(np.ascontiguousarray(X, dtype="float64").tobytes())
    h.update(np.ascontiguousarray(y, dtype="int64").tobytes())
    h.update(json.dumps(config, sort_keys=True).encode("utf-8"))
    return h.hexdigest()


def train_hgb(csv_path: str | Path = DEFAULT_CSV) -> TrainedHGB:
    """Train the final HGB on the 80% stratified split and evaluate once on 20%."""
    frame, y = build_feature_frame(csv_path)
    feature_names = [str(c) for c in frame.columns]
    X = frame.to_numpy(dtype="float64")
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=TEST_SIZE, stratify=y, random_state=RANDOM_STATE
    )
    threshold = select_threshold(X_train, y_train)
    model = new_model().fit(X_train, y_train)

    proba = model.predict_proba(X_test)[:, 1]
    pred = (proba >= threshold).astype(int)
    tn, fp, fn, tp = (int(v) for v in confusion_matrix(y_test, pred, labels=[0, 1]).ravel())
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    heldout: dict[str, Any] = {
        "note": "single stratified 80/20 split, seed 42; one split, 44 positives, high variance",
        "average_precision": float(average_precision_score(y_test, proba)),
        "roc_auc": float(roc_auc_score(y_test, proba)),
        "precision": float(precision),
        "recall": float(recall),
        "f1": float(f1),
        "confusion_matrix": [[tn, fp], [fn, tp]],
    }
    fingerprint = compute_fingerprint(
        X_train, y_train, {"params": _jsonable(model.get_params()), "threshold": threshold}
    )
    return TrainedHGB(
        model=model,
        feature_names=feature_names,
        threshold=threshold,
        n_train=int(len(y_train)),
        n_train_positive=int(y_train.sum()),
        n_test=int(len(y_test)),
        n_test_positive=int(y_test.sum()),
        training_fingerprint=fingerprint,
        heldout=heldout,
    )


def _jsonable(params: dict[str, Any]) -> dict[str, Any]:
    """Make estimator params JSON-serialisable (stringify non-primitive values)."""
    out: dict[str, Any] = {}
    for key, value in params.items():
        if value is None or isinstance(value, (bool, int, float, str)):
            out[key] = value
        else:
            out[key] = repr(value)
    return out


def build_metadata(trained: TrainedHGB, csv_sha256: str) -> ModelMetadata:
    """Assemble ``ModelMetadata`` with the real 94 feature names and provenance."""
    if len(trained.feature_names) != EXPECTED_N_FEATURES:
        raise ValueError(
            f"expected {EXPECTED_N_FEATURES} features, got {len(trained.feature_names)}"
        )
    config: dict[str, Any] = {
        "random_state": RANDOM_STATE,
        "estimator": "sklearn.ensemble.HistGradientBoostingClassifier",
        "hyperparameters": _jsonable(trained.model.get_params()),
        "threshold_rule": (
            "maximise F1 on 5-fold out-of-fold predictions inside the training split only"
        ),
        "split": {"test_size": TEST_SIZE, "stratified": True, "random_state": RANDOM_STATE},
        "cv_folds": CV_FOLDS,
        "heldout_single_split": trained.heldout,
    }
    detail: dict[str, Any] = {
        "dataset": "UCI Taiwanese Bankruptcy Prediction (id 572)",
        "doi": UCI_DOI,
        "license": UCI_LICENSE,
        "attribution": UCI_ATTRIBUTION,
        "csv_sha256": csv_sha256,
        "csv_relative_path": "data/raw/uci/data.csv",
        "n_features": len(trained.feature_names),
        "dropped_constant_columns": ["Net Income Flag"],
        "training_set": {
            "n_rows": trained.n_train,
            "n_positive": trained.n_train_positive,
            "prevalence": trained.n_train_positive / trained.n_train,
        },
        "heldout_set": {"n_rows": trained.n_test, "n_positive": trained.n_test_positive},
        "limitations": [
            "UCI feature definitions and scaling are undocumented; most columns are rescaled.",
            "No company id, date or horizon: random split is not out-of-time validation.",
            "Research/standalone model; not validated for application CompanyDataset inputs.",
        ],
    }
    return ModelMetadata(
        model_type="hist_gradient_boosting",
        model_version=MODEL_VERSION,
        feature_schema_version=UCI_FEATURE_SCHEMA_VERSION,
        feature_names=list(trained.feature_names),
        config=config,
        random_state=RANDOM_STATE,
        threshold=trained.threshold,
        training_fingerprint=trained.training_fingerprint,
        provenance=Provenance(
            generator_seeds=[RANDOM_STATE],
            registry_version="uci-572",
            feature_schema_version=UCI_FEATURE_SCHEMA_VERSION,
            model_version=MODEL_VERSION,
            random_state=RANDOM_STATE,
            input_fingerprint=csv_sha256,
            detail=detail,
        ),
    )


def save_artifact(
    model: HistGradientBoostingClassifier,
    metadata: ModelMetadata,
    out_dir: str | Path = DEFAULT_OUT_DIR,
) -> tuple[Path, Path]:
    """Write the joblib model and the metadata JSON; return both paths."""
    directory = Path(out_dir)
    directory.mkdir(parents=True, exist_ok=True)
    model_path = directory / MODEL_ARTIFACT_FILENAME
    metadata_path = directory / MODEL_METADATA_FILENAME
    joblib.dump(model, model_path)
    metadata_path.write_text(
        json.dumps(metadata.model_dump(mode="json"), indent=2, sort_keys=True, ensure_ascii=False),
        encoding="utf-8",
    )
    return model_path, metadata_path


def load_artifact(out_dir: str | Path = DEFAULT_OUT_DIR) -> HistGradientBoostingArtifact | None:
    """Reload the artifact via the production inference loader."""
    directory = Path(out_dir)
    return load_hist_gradient_boosting_artifact(
        directory / MODEL_ARTIFACT_FILENAME, directory / MODEL_METADATA_FILENAME
    )


def run_pipeline(
    csv_path: str | Path = DEFAULT_CSV,
    out_dir: str | Path = DEFAULT_OUT_DIR,
) -> tuple[TrainedHGB, HistGradientBoostingArtifact | None]:
    """Train, persist and reload the artifact; return the training result and reload."""
    trained = train_hgb(csv_path)
    metadata = build_metadata(trained, sha256_file(csv_path))
    save_artifact(trained.model, metadata, out_dir)
    return trained, load_artifact(out_dir)


def main() -> None:
    trained, artifact = run_pipeline()
    print(
        json.dumps(
            {
                "n_features": len(trained.feature_names),
                "threshold": trained.threshold,
                "heldout": trained.heldout,
                "artifact_reloaded": artifact is not None,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
