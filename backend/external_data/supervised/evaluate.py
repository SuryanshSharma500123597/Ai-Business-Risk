"""Leakage-safe repeated cross-validation.

Inside every outer training fold only: out-of-fold probabilities choose the decision threshold
and the calibrator. The outer test fold is scored once. This follows the recorded UCI comparison
(docs/ml-engine/model-comparison.md), adding the false-positive rate.
"""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Iterator
from typing import Any

import numpy as np
from joblib import Parallel, delayed
from scipy import stats
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    precision_recall_curve,
    roc_auc_score,
)
from sklearn.model_selection import StratifiedGroupKFold, StratifiedKFold

from backend.external_data.supervised.models import SEED, build_model

METRICS = (
    "average_precision", "roc_auc", "precision", "recall", "f1",
    "false_positive_rate", "brier", "ece10",
)
Split = tuple[np.ndarray, np.ndarray]


def splits(
    y: np.ndarray, groups: np.ndarray | None, n_splits: int, seed: int
) -> Iterator[Split]:
    """Stratified folds; a company never spans two folds when groups are known."""
    cls = StratifiedKFold if groups is None else StratifiedGroupKFold
    yield from cls(n_splits, shuffle=True, random_state=seed).split(
        np.zeros(len(y)), y, groups
    )


def outer_splits(
    y: np.ndarray, groups: np.ndarray | None, n_splits: int, n_repeats: int
) -> list[Split]:
    if groups is None:  # identical folds to the recorded RepeatedStratifiedKFold
        from sklearn.model_selection import RepeatedStratifiedKFold

        repeated = RepeatedStratifiedKFold(
            n_splits=n_splits, n_repeats=n_repeats, random_state=SEED
        )
        return list(repeated.split(np.zeros(len(y)), y))
    return [s for r in range(n_repeats) for s in splits(y, groups, n_splits, SEED + r)]


def best_f1_threshold(y: np.ndarray, p: np.ndarray) -> float:
    precision, recall, thresholds = precision_recall_curve(y, p)
    total = precision + recall
    f1 = np.divide(2 * precision * recall, total, out=np.zeros_like(total), where=total > 0)
    return float(thresholds[int(np.argmax(f1[: len(thresholds)]))])


def expected_calibration_error(y: np.ndarray, p: np.ndarray, bins: int = 10) -> float:
    edges = np.linspace(0, 1, bins + 1)
    index = np.clip(np.digitize(p, edges[1:-1]), 0, bins - 1)
    return float(
        sum(
            (index == b).mean() * abs(y[index == b].mean() - p[index == b].mean())
            for b in range(bins)
            if (index == b).any()
        )
    )


def score(y: np.ndarray, p: np.ndarray, threshold: float) -> dict[str, float]:
    tn, fp, fn, tp = confusion_matrix(y, p >= threshold, labels=[0, 1]).ravel()
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    total = precision + recall
    return {
        "average_precision": float(average_precision_score(y, p)),
        "roc_auc": float(roc_auc_score(y, p)),
        "precision": float(precision),
        "recall": float(recall),
        "f1": float(2 * precision * recall / total) if total else 0.0,
        "false_positive_rate": float(fp / (fp + tn)) if fp + tn else 0.0,
        "brier": float(brier_score_loss(y, p)),
        "ece10": expected_calibration_error(y, p),
        "threshold": float(threshold),
        "tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp),
    }


def _logit(p: np.ndarray) -> np.ndarray:
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p)).reshape(-1, 1)


class _Sigmoid:
    def fit(self, p: np.ndarray, y: np.ndarray) -> _Sigmoid:
        self.model = LogisticRegression(C=1e6, max_iter=1000).fit(_logit(p), y)
        return self

    def predict(self, p: np.ndarray) -> np.ndarray:
        return np.asarray(self.model.predict_proba(_logit(p))[:, 1])


class _Isotonic:
    def fit(self, p: np.ndarray, y: np.ndarray) -> _Isotonic:
        self.model = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0).fit(p, y)
        return self

    def predict(self, p: np.ndarray) -> np.ndarray:
        return np.asarray(self.model.predict(p))


CALIBRATORS: dict[str, type[_Sigmoid] | type[_Isotonic]] = {
    "sigmoid": _Sigmoid,
    "isotonic": _Isotonic,
}


def out_of_fold(
    name: str, X: np.ndarray, y: np.ndarray, groups: np.ndarray | None, has_missing: bool
) -> np.ndarray:
    oof = np.zeros(len(y))
    for train, valid in splits(y, groups, 5, SEED):
        model = build_model(name, has_missing=has_missing).fit(X[train], y[train])
        oof[valid] = model.predict_proba(X[valid])[:, 1]
    return oof


def evaluate_fold(
    name: str,
    fold: int,
    X: np.ndarray,
    y: np.ndarray,
    groups: np.ndarray | None,
    split: Split,
) -> list[dict[str, Any]]:
    train, test = split
    has_missing = bool(np.isnan(X).any())
    g = None if groups is None else groups[train]
    oof = out_of_fold(name, X[train], y[train], g, has_missing)

    start = time.perf_counter()
    model = build_model(name, has_missing=has_missing).fit(X[train], y[train])
    fit_seconds = time.perf_counter() - start
    start = time.perf_counter()
    p = model.predict_proba(X[test])[:, 1]
    per_row = (time.perf_counter() - start) / len(test)

    common = {"model": name, "fold": fold, "fit_seconds": fit_seconds, "row_seconds": per_row}
    raw = score(y[test], p, best_f1_threshold(y[train], oof))

    # the calibrator is chosen by the Brier score of cross-fitted training predictions
    crossfit: dict[str, np.ndarray] = {}
    for kind, cls in CALIBRATORS.items():
        out = np.zeros_like(oof)
        for tr, va in splits(y[train], g, 5, SEED):
            out[va] = cls().fit(oof[tr], y[train][tr]).predict(oof[va])
        crossfit[kind] = out
    chosen = min(crossfit, key=lambda k: float(brier_score_loss(y[train], crossfit[k])))
    calibrator = CALIBRATORS[chosen]().fit(oof, y[train])
    calibrated = score(
        y[test], calibrator.predict(p), best_f1_threshold(y[train], crossfit[chosen])
    )
    return [
        {**common, **raw, "variant": "raw", "calibrator": None},
        {**common, **calibrated, "variant": "calibrated", "calibrator": chosen},
    ]


def summarise(rows: list[dict[str, Any]], n_splits: int) -> dict[str, Any]:
    """Mean, spread and the Nadeau-Bengio corrected 95% interval per model and variant."""
    out: dict[str, Any] = {}
    for model, variant in sorted({(r["model"], r["variant"]) for r in rows}):
        chosen = [r for r in rows if r["model"] == model and r["variant"] == variant]
        k = len(chosen)
        correction = 1 / k + 1 / (n_splits - 1)
        critical = float(stats.t.ppf(0.975, k - 1))
        entry: dict[str, Any] = {}
        for metric in (*METRICS, "threshold"):
            values = np.array([r[metric] for r in chosen])
            mean, std = float(values.mean()), float(values.std(ddof=1))
            half = critical * std * correction**0.5
            entry[metric] = {"mean": mean, "std": std, "ci95": [mean - half, mean + half]}
        entry["average_precision_folds"] = [
            r["average_precision"] for r in sorted(chosen, key=lambda r: r["fold"])
        ]
        entry["confusion_summed"] = {c: sum(r[c] for r in chosen) for c in ("tn", "fp", "fn", "tp")}
        entry["fit_seconds_mean"] = float(np.mean([r["fit_seconds"] for r in chosen]))
        entry["inference_us_per_row"] = float(np.mean([r["row_seconds"] for r in chosen]) * 1e6)
        if variant == "calibrated":
            entry["calibrators"] = dict(Counter(r["calibrator"] for r in chosen))
        out.setdefault(model, {})[variant] = entry
    return out


def cross_validate(
    names: list[str],
    X: np.ndarray,
    y: np.ndarray,
    groups: np.ndarray | None = None,
    *,
    n_splits: int = 5,
    n_repeats: int = 5,
    jobs: int = 4,
) -> dict[str, Any]:
    folds = outer_splits(y, groups, n_splits, n_repeats)
    results = Parallel(n_jobs=jobs)(
        delayed(evaluate_fold)(name, k, X, y, groups, split)
        for k, split in enumerate(folds)
        for name in names
    )
    return summarise([row for fold in results for row in fold], n_splits)
