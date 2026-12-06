"""Threshold sensitivity, probability reliability and feature importance for the research models.

    python -m backend.external_data.supervised.analyse uci_taiwanese

One stratified 5-fold run (seed 42): every row is predicted once by a model that did not see it.
These are descriptive figures. Thresholds in the tables are read from the same predictions they are
scored on, so they are not a second performance estimate; the 5x5 comparison remains that.
Nothing is tuned or saved as a model, and an existing output file is never overwritten.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
from joblib import Parallel, delayed
from sklearn.inspection import permutation_importance
from sklearn.metrics import average_precision_score, precision_recall_curve

from backend.external_data.supervised.datasets import REPO_ROOT, SPECS, Dataset, load_dataset
from backend.external_data.supervised.evaluate import (
    best_f1_threshold,
    outer_splits,
    score,
    splits,
)
from backend.external_data.supervised.models import SEED, build_model

OUT_DIR = REPO_ROOT / "data" / "processed" / "supervised" / "research"
THRESHOLD_FACTORS = (0.25, 0.5, 1.0, 2.0, 4.0)
RECALL_TARGETS = (0.5, 0.7, 0.9)
PREVALENCES = (0.01, 0.03, 0.10)


def _point(y: np.ndarray, p: np.ndarray, threshold: float) -> dict[str, float]:
    s = score(y, p, threshold)
    keep = ("threshold", "precision", "recall", "f1", "false_positive_rate", "tp", "fp", "fn", "tn")
    return {k: s[k] for k in keep} | {"alert_share": float((p >= threshold).mean())}


def recall_target_threshold(y: np.ndarray, p: np.ndarray, recall: float) -> float:
    """The highest threshold whose recall still reaches ``recall``."""
    _, recalls, thresholds = precision_recall_curve(y, p)
    return float(thresholds[recalls[:-1] >= recall].max())


def reliability(y: np.ndarray, p: np.ndarray, bins: int = 10) -> list[dict[str, float]]:
    """Predicted against observed rate in equal-width probability bins."""
    index = np.clip((p * bins).astype(int), 0, bins - 1)
    return [
        {
            "low": b / bins,
            "high": (b + 1) / bins,
            "rows": int((index == b).sum()),
            "mean_predicted": float(p[index == b].mean()),
            "observed_rate": float(y[index == b].mean()),
        }
        for b in range(bins)
        if (index == b).any()
    ]


def precision_at_prevalence(recall: float, fpr: float, prevalence: float) -> float:
    """Precision implied by the same recall and false-positive rate at another base rate."""
    hits = recall * prevalence
    total = hits + fpr * (1 - prevalence)
    return float(hits / total) if total else 0.0


def _fold(
    name: str, X: np.ndarray, y: np.ndarray, train: np.ndarray, test: np.ndarray, repeats: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    model = build_model(name, has_missing=bool(np.isnan(X).any())).fit(X[train], y[train])
    importance = permutation_importance(
        model, X[test], y[test], scoring="average_precision", n_repeats=repeats, random_state=SEED
    )
    return test, model.predict_proba(X[test])[:, 1], importance.importances_mean


def analyse_model(
    name: str, data: Dataset, *, jobs: int = 4, repeats: int = 3, top: int = 15
) -> dict[str, Any]:
    X, y = data.X.to_numpy(dtype="float64"), data.y
    folds = Parallel(n_jobs=jobs)(
        delayed(_fold)(name, X, y, train, test, repeats)
        for train, test in splits(y, data.groups, 5, SEED)
    )
    p = np.zeros(len(y))
    for test, predicted, _ in folds:
        p[test] = predicted
    importance = np.array([f[2] for f in folds])
    mean = importance.mean(axis=0)
    best = best_f1_threshold(y, p)
    chosen = _point(y, p, best)
    k = int(y.sum())
    return {
        "oof_average_precision": float(average_precision_score(y, p)),
        "no_skill_average_precision": float(y.mean()),
        "best_f1_point": chosen,
        "threshold_factors": {
            str(f): _point(y, p, min(best * f, 1.0)) for f in THRESHOLD_FACTORS
        },
        "recall_targets": {
            str(r): _point(y, p, recall_target_threshold(y, p, r)) for r in RECALL_TARGETS
        },
        "precision_among_top_k": float(y[np.argsort(-p, kind="stable")[:k]].mean()),
        "precision_at_prevalence": {
            str(v): precision_at_prevalence(chosen["recall"], chosen["false_positive_rate"], v)
            for v in PREVALENCES
        },
        "reliability": reliability(y, p),
        "permutation_importance": [
            {
                "feature": data.X.columns[i],
                "ap_drop_mean": float(mean[i]),
                "ap_drop_fold_std": float(importance[:, i].std(ddof=1)),
            }
            for i in np.argsort(-mean, kind="stable")[:top]
        ],
    }


def fold_digest(y: np.ndarray) -> str:
    """Digest of the 25 outer test folds, to show two runs scored the same rows."""
    digest = hashlib.sha256()
    for _, test in outer_splits(y, None, 5, 5):
        digest.update(np.asarray(test, dtype="<i8").tobytes())
    return digest.hexdigest()


def leakage_variants(
    model: str, X: np.ndarray, y: np.ndarray, columns: list[str]
) -> dict[str, float]:
    """Polish files: mean AP over one stratified 5-fold run with and without the known
    missingness carriers (`Attr27`, `Attr21`), and from the missing-value flags alone."""

    def mean_ap(matrix: np.ndarray) -> float:
        values = []
        for train, test in splits(y, None, 5, SEED):
            fitted = build_model(model, has_missing=True).fit(matrix[train], y[train])
            values.append(
                average_precision_score(y[test], fitted.predict_proba(matrix[test])[:, 1])
            )
        return float(np.mean(values))

    keep = [i for i, name in enumerate(columns) if name not in ("Attr27", "Attr21")]
    return {
        "all_features": mean_ap(X),
        "without_attr27_attr21": mean_ap(X[:, keep]),
        "missingness_flags_only": mean_ap(np.isnan(X).astype(float)),
    }


def write_new(path: Path, payload: dict[str, Any]) -> None:
    """Write JSON, refusing to replace an existing research result."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("datasets", nargs="+", choices=sorted(SPECS))
    parser.add_argument("--models", nargs="+", required=True)
    args = parser.parse_args()
    for dataset in args.datasets:
        out = OUT_DIR / "analysis" / f"{dataset.replace('_', '-')}.json"
        if out.exists():
            print("exists, skipped:", out, flush=True)
            continue
        data = load_dataset(dataset)
        write_new(
            out,
            {
                "dataset": dataset,
                "dataset_sha256": data.sha256,
                "protocol": "one stratified 5-fold run, seed 42; descriptive",
                "models": {name: analyse_model(name, data) for name in args.models},
            },
        )
        print("written", out, flush=True)


if __name__ == "__main__":
    main()
