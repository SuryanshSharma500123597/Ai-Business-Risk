"""The saved research model: features, preprocessing, estimator, calibration and thresholds.

Import this module (and ``distress_features``) before loading a saved model. Research only: the
application does not import it.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from catboost import CatBoostClassifier
from distress_features import FeatureBuilder, compute
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

SEED = 42
THREADS = 4
#: simplest first; used by the tie rule
MODEL_ORDER = ("LogisticRegression", "HGB", "CatBoost", "RandomForest")
GRIDS: dict[str, list[dict[str, Any]]] = {
    "LogisticRegression": [{"C": c, "class_weight": w} for c in (0.03, 0.3)
                           for w in (None, "balanced")],
    "HGB": [{"max_iter": i, "max_leaf_nodes": n} for i in (150, 400) for n in (7, 15)],
    "CatBoost": [{"depth": d, "iterations": i} for d in (4, 6) for i in (300, 600)],
    "RandomForest": [{"min_samples_leaf": m, "max_features": f} for m in (10, 40)
                     for f in ("sqrt", 0.3)],
}


def new_estimator(name: str, params: dict[str, Any]) -> Any:
    if name == "LogisticRegression":
        return LogisticRegression(max_iter=5000, random_state=SEED, **params)
    if name == "HGB":
        return HistGradientBoostingClassifier(
            learning_rate=0.03, min_samples_leaf=100, l2_regularization=1.0,
            early_stopping=False, random_state=SEED, **params)
    if name == "RandomForest":
        return RandomForestClassifier(n_estimators=400, n_jobs=THREADS, random_state=SEED,
                                      **params)
    if name == "CatBoost":
        return CatBoostClassifier(learning_rate=0.03, l2_leaf_reg=6, random_seed=SEED,
                                  thread_count=THREADS, verbose=False,
                                  allow_writing_files=False, **params)
    raise ValueError(name)


def logit(p: np.ndarray) -> np.ndarray:
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p)).reshape(-1, 1)


class DistressModel:
    """Fit on a frame of raw statement columns; score the same kind of frame."""

    def __init__(self, name: str, params: dict[str, Any], feature_set: str) -> None:
        self.name = name
        self.params = dict(params)
        self.feature_set = feature_set
        self.calibrator: LogisticRegression | None = None
        self.thresholds: dict[str, float] = {}
        self.metadata: dict[str, Any] = {}

    def fit(self, x: pd.DataFrame, y: np.ndarray) -> DistressModel:
        self.builder = FeatureBuilder(self.feature_set).fit(x)
        matrix = self.builder.transform(x)
        self.imputer = self.scaler = None
        if self.name in ("LogisticRegression", "RandomForest"):
            self.imputer = SimpleImputer(strategy="median", add_indicator=True,
                                         keep_empty_features=True).fit(matrix)
            matrix = self.imputer.transform(matrix)
        if self.name == "LogisticRegression":
            self.scaler = StandardScaler().fit(matrix)
            matrix = self.scaler.transform(matrix)
        self.estimator = new_estimator(self.name, self.params).fit(matrix, y.astype(int))
        return self

    def matrix(self, x: pd.DataFrame) -> np.ndarray:
        matrix = self.builder.transform(x)
        if self.imputer is not None:
            matrix = self.imputer.transform(matrix)
        if self.scaler is not None:
            matrix = self.scaler.transform(matrix)
        return matrix

    def raw_score(self, x: pd.DataFrame) -> np.ndarray:
        return self.estimator.predict_proba(self.matrix(x))[:, 1]

    def probability(self, x: pd.DataFrame) -> np.ndarray:
        """Calibrated estimate of a petition within a year. Needs ``calibrator``."""
        if self.calibrator is None:
            raise ValueError("model has no calibrator")
        return self.calibrator.predict_proba(logit(self.raw_score(x)))[:, 1]

    def predict(self, x: pd.DataFrame, alert_level: str = "0.05") -> pd.DataFrame:
        p = self.probability(x)
        threshold = self.thresholds[alert_level]
        coverage = compute(x)[self.builder.feature_names_].notna().mean(axis=1).to_numpy()
        return pd.DataFrame({"probability": p, "alert": p >= threshold,
                             "feature_coverage": coverage}, index=x.index)
