"""Why is the 64-ratio HGB model on the Polish files so far ahead? Research diagnostic.

    python -m backend.external_data.supervised.diagnose_polish

Each variant removes or isolates one possible source of the score. Mean average precision over
stratified 5-fold cross-validation (one repeat); nothing is tuned or saved as a model.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from itertools import combinations
from typing import Any

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.metrics import average_precision_score
from sklearn.pipeline import make_pipeline

from backend.external_data.supervised.datasets import (
    POLISH_APP_FEATURES,
    REPO_ROOT,
    load_dataset,
)
from backend.external_data.supervised.evaluate import splits
from backend.external_data.supervised.models import SEED, build_model

#: two rows sharing at least this many identical ratio values are treated as near-copies
SHARED_VALUES = 10


def rounded(X: np.ndarray, digits: int) -> np.ndarray:
    """Each value kept to ``digits`` significant figures."""
    out = X.copy()
    mask = np.isfinite(X) & (X != 0)
    scale = 10.0 ** (np.floor(np.log10(np.abs(X[mask]))) - digits + 1)
    out[mask] = np.round(X[mask] / scale) * scale
    return out


def near_copy_groups(X: np.ndarray, shared: int = SHARED_VALUES) -> np.ndarray:
    """Group label per row: rows linked by ``shared`` or more identical, uncommon values."""
    pairs: Counter[tuple[int, int]] = Counter()
    for column in X.T:
        rows_by_value: dict[float, list[int]] = defaultdict(list)
        for row, value in enumerate(column):
            if np.isfinite(value) and value not in (0.0, 1.0):
                rows_by_value[float(value)].append(row)
        for rows in rows_by_value.values():
            if 1 < len(rows) <= 20:  # a value common to many rows says nothing about identity
                pairs.update(combinations(rows, 2))
    parent = list(range(len(X)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for (a, b), count in pairs.items():
        if count >= shared:
            parent[find(a)] = find(b)
    return np.array([find(i) for i in range(len(X))])


def mean_ap(
    X: np.ndarray, y: np.ndarray, groups: np.ndarray | None = None, *, impute: bool = False
) -> float:
    scores = []
    for train, test in splits(y, groups, 5, SEED):
        model: Any = HistGradientBoostingClassifier(random_state=SEED)
        if impute:
            model = make_pipeline(SimpleImputer(strategy="median"), build_model("HGB_default"))
        model.fit(X[train], y[train])
        scores.append(average_precision_score(y[test], model.predict_proba(X[test])[:, 1]))
    return float(np.mean(scores))


def without(X: np.ndarray, names: Any, *drop: str) -> np.ndarray:
    return X[:, ~names.isin(drop)]


def top_features(X: np.ndarray, y: np.ndarray, names: list[str]) -> dict[str, float]:
    """Drop in test-fold average precision when one ratio is shuffled (first fold only)."""
    train, test = next(iter(splits(y, None, 5, SEED)))
    model = build_model("HGB_default").fit(X[train], y[train])
    result = permutation_importance(
        model, X[test], y[test], scoring="average_precision", n_repeats=3, random_state=SEED
    )
    order = np.argsort(-result.importances_mean)[:6]
    return {names[i]: round(float(result.importances_mean[i]), 3) for i in order}


def diagnose(name: str) -> dict[str, Any]:
    data = load_dataset(name)
    X, y = data.X.to_numpy(dtype="float64"), data.y
    app = data.X.columns.isin(POLISH_APP_FEATURES)
    groups = near_copy_groups(X)
    sizes = Counter(groups.tolist())
    linked = np.array([sizes[g] > 1 for g in groups.tolist()])
    complete = ~np.isnan(X).any(axis=1)
    missing = np.isnan(X)
    gap = missing[y == 1].mean(axis=0) - missing[y == 0].mean(axis=0)
    names = list(data.X.columns)
    return {
        "rows": len(y),
        "bankrupt": int(y.sum()),
        "linked_rows": int(linked.sum()),
        "linked_bankrupt": int(y[linked].sum()),
        "largest_group": max(sizes.values()),
        "complete_rows": int(complete.sum()),
        "complete_bankrupt": int(y[complete].sum()),
        "complete_ap": {
            "all64": mean_ap(X[complete], y[complete]),
            "app25": mean_ap(X[complete][:, app], y[complete]),
        },
        "missing_share_bankrupt_minus_other": {
            names[i]: round(float(gap[i]), 3) for i in np.argsort(-np.abs(gap))[:5]
        },
        "top_permutation_importance": top_features(X, y, names),
        "ap": {
            "baseline_64": mean_ap(X, y),
            "median_imputed_64": mean_ap(X, y, impute=True),
            "missingness_only": mean_ap(np.isnan(X).astype(float), y),
            "rounded_3_digits": mean_ap(rounded(X, 3), y),
            "rounded_2_digits": mean_ap(rounded(X, 2), y),
            "near_copies_kept_together": mean_ap(X, y, groups),
            "app25": mean_ap(X[:, app], y),
            "other39": mean_ap(X[:, ~app], y),
            "without_attr27": mean_ap(without(X, data.X.columns, "Attr27"), y),
            "without_attr27_attr21": mean_ap(without(X, data.X.columns, "Attr27", "Attr21"), y),
            "app25_without_attr21": mean_ap(
                without(X[:, app], data.X.columns[app], "Attr21"), y
            ),
            "attr27_attr21_missing_flags_only": mean_ap(
                np.isnan(X[:, data.X.columns.isin(["Attr27", "Attr21"])]).astype(float), y
            ),
        },
    }


def main() -> None:
    results = {}
    for year in (5, 4, 3, 2, 1):
        results[f"{year}year"] = diagnose(f"uci_polish_{year}year")
        print(year, json.dumps(results[f"{year}year"]), flush=True)
    out = REPO_ROOT / "data" / "processed" / "supervised" / "uci-polish-diagnostic.json"
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
