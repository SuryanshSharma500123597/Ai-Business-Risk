"""Save and load fitted research models with their schema, threshold and file hash."""

from __future__ import annotations

import json
import platform
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.model_selection import train_test_split

from backend.external_data.supervised.datasets import Dataset, validate_features
from backend.external_data.supervised.evaluate import (
    best_f1_threshold,
    out_of_fold,
    score,
)
from backend.external_data.supervised.models import SEED, build_model
from backend.external_data.uci_bankruptcy import sha256_file


@dataclass(frozen=True)
class Artifact:
    model: Any
    metadata: dict[str, Any]

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        matrix = validate_features(frame, self.metadata["feature_names"])
        return np.asarray(self.model.predict_proba(matrix)[:, 1])


def train_and_save(name: str, data: Dataset, directory: Path) -> dict[str, Any]:
    """Fit on a stratified 80% split, pick the threshold inside it, score the 20% once."""
    if data.groups is not None:
        raise NotImplementedError("a group-aware hold-out split is not implemented yet")
    X = validate_features(data.X, list(data.X.columns))
    X_train, X_test, y_train, y_test = train_test_split(
        X, data.y, test_size=0.2, stratify=data.y, random_state=SEED
    )
    has_missing = bool(np.isnan(X).any())
    threshold = best_f1_threshold(
        y_train, out_of_fold(name, X_train, y_train, None, has_missing)
    )
    model = build_model(name, has_missing=has_missing).fit(X_train, y_train)
    held_out = score(y_test, model.predict_proba(X_test)[:, 1], threshold)

    directory.mkdir(parents=True, exist_ok=True)
    model_path = directory / f"{name}.joblib"
    joblib.dump(model, model_path)
    metadata = {
        "model": name,
        "dataset": data.name,
        "dataset_sha256": data.sha256,
        "feature_names": list(data.X.columns),
        "threshold": threshold,
        "random_state": SEED,
        "held_out_single_split": held_out,
        "model_sha256": sha256_file(model_path),
        "versions": {"python": platform.python_version(), "scikit-learn": sklearn.__version__},
        "limitations": list(data.limitations),
        "status": "research only; not integrated into the application",
    }
    (directory / f"{name}.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return metadata


def load(name: str, directory: Path) -> Artifact:
    """Load a model only when its file matches the recorded hash.

    Unpickling can run code: the hash catches a changed model file, but not someone able to
    rewrite both files, so only load artifacts produced locally.
    """
    metadata = json.loads((directory / f"{name}.json").read_text(encoding="utf-8"))
    model_path = directory / f"{name}.joblib"
    if sha256_file(model_path) != metadata.get("model_sha256"):
        raise ValueError("model file does not match the hash in its metadata")
    return Artifact(joblib.load(model_path), metadata)
