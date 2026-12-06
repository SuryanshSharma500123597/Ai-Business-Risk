"""Candidate estimators, configured as in the recorded UCI comparison (no tuning)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

SEED = 42


def _logistic() -> Any:
    return Pipeline(
        [
            ("scale", StandardScaler()),
            ("clf", LogisticRegression(max_iter=5000, class_weight="balanced", random_state=SEED)),
        ]
    )


MODELS: dict[str, Callable[[], Any]] = {
    "HGB_default": lambda: HistGradientBoostingClassifier(random_state=SEED),
    "HGB_balanced": lambda: HistGradientBoostingClassifier(
        random_state=SEED, class_weight="balanced"
    ),
    "RandomForest_balanced_subsample": lambda: RandomForestClassifier(
        n_estimators=300, class_weight="balanced_subsample", random_state=SEED, n_jobs=4
    ),
    "LogisticRegression_balanced": _logistic,
}


def _lightgbm() -> Any:
    from lightgbm import LGBMClassifier  # optional: not a project dependency

    return LGBMClassifier(random_state=SEED, n_jobs=4, verbose=-1)


def _catboost() -> Any:
    from catboost import CatBoostClassifier  # optional: not a declared project dependency

    return CatBoostClassifier(
        random_seed=SEED, thread_count=4, verbose=False, allow_writing_files=False
    )


#: Not part of the default comparison: their libraries are not declared project dependencies.
OPTIONAL_MODELS: dict[str, Callable[[], Any]] = {
    "LightGBM_default": _lightgbm,
    "CatBoost_default": _catboost,
}


def build_model(name: str, *, has_missing: bool = False) -> Any:
    """A fresh estimator. Models without native missing-value support get a median imputer,
    fitted with the model and therefore on training rows only."""
    model = MODELS[name]() if name in MODELS else OPTIONAL_MODELS[name]()
    if has_missing and not name.startswith(("HGB", "LightGBM", "CatBoost")):
        return Pipeline([("impute", SimpleImputer(strategy="median")), ("model", model)])
    return model
