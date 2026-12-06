"""Exploratory checks added AFTER the frozen results were seen. They select and change nothing.

    python -B <this folder>/posthoc.py     (project .venv, repository root; writes once)

1. Is the chosen model's lead over the other models more than chance?
2. Where does the missing-value-flags signal come from?
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import train as T
from distress_features import FEATURE_SETS, compute
from distress_model import MODEL_ORDER, DistressModel, new_estimator
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import GroupKFold


def paired(y: np.ndarray, family: np.ndarray, a: np.ndarray, b: np.ndarray) -> dict[str, object]:
    weights = T.draws(family, T.BOOTSTRAPS)
    diff = [average_precision_score(y, a, sample_weight=w)
            - average_precision_score(y, b, sample_weight=w) for w in weights]
    return {"difference": float(average_precision_score(y, a) - average_precision_score(y, b)),
            "ci95": T.interval(diff)}


def main() -> None:
    out = T.DATA / "posthoc-results.json"
    if out.exists():
        raise SystemExit("output exists; not overwritten")
    T.check_frozen()
    searched = json.loads((T.DATA / "search-results.json").read_text())
    best, chosen = searched["best_per_model"], searched["chosen"]
    others = [n for n in MODEL_ORDER if n != chosen]
    result: dict[str, object] = {"exploratory": True, "chosen": chosen}

    p = pd.read_parquet(T.DATA / "evaluation-predictions.parquet")
    p = p[p.label_status.isin(["positive", "negative"])]
    for title, years in (("selection_blocks", T.SELECTION_YEARS),
                         ("later_blocks", T.LATER_YEARS)):
        g = p[p.filing_date.dt.year.isin(years)]
        result[title] = {
            f"{chosen}_minus_{n}": paired(g.y.to_numpy(), g.family.to_numpy(),
                                          g[f"score_{chosen}"].to_numpy(),
                                          g[f"score_{n}"].to_numpy()) for n in others}
        print(title, flush=True)

    d = T.load()
    m = d[d.modelled].reset_index(drop=True)
    folds = list(GroupKFold(n_splits=5, shuffle=True, random_state=T.SEED).split(
        m, m.y, groups=m.family))
    scores = {}
    for name in MODEL_ORDER:
        s = np.full(len(m), np.nan)
        for train, test in folds:
            model = DistressModel(name, best[name]["params"], best[name]["feature_set"]).fit(
                m.iloc[train], m.y.iloc[train].to_numpy())
            s[test] = model.raw_score(m.iloc[test])
        scores[name] = s
        print("grouped", name, flush=True)
    result["companies_apart"] = {
        f"{chosen}_minus_{n}": paired(m.y.to_numpy(), m.family.to_numpy(), scores[chosen],
                                      scores[n]) for n in others}

    names = list(FEATURE_SETS[best[chosen]["feature_set"]])
    later = d.modelled & d.filing_date.dt.year.isin(T.LATER_YEARS)

    def flags_only(columns: list[str]) -> dict[str, float]:
        score = pd.Series(np.nan, index=d.index)
        for year in T.LATER_YEARS:
            train, test = T.block_masks(d, year)
            a, b = (compute(d[k])[columns].isna().to_numpy("float64") for k in (train, test))
            model = new_estimator(chosen, best[chosen]["params"]).fit(
                a, d.y[train].to_numpy().astype(int))
            score[test] = model.predict_proba(b)[:, 1]
        return {"roc_auc": float(roc_auc_score(d.y[later], score[later])),
                "pr_auc": float(average_precision_score(d.y[later], score[later]))}

    blank = compute(d[later])[names].isna()
    y = d.y[later].to_numpy()
    result["blank_share_bankrupt_vs_not"] = {
        c: [float(blank[c][y == 1].mean()), float(blank[c][y == 0].mean())] for c in sorted(
            names, key=lambda c: -abs(blank[c][y == 1].mean() - blank[c][y == 0].mean()))[:8]}
    result["flags_only_all_features"] = flags_only(names)
    result["flags_only_without_years_of_cash"] = flags_only(
        [c for c in names if c != "years_of_cash"])
    T.write_new(out, result)
    print(json.dumps(result, default=float))


if __name__ == "__main__":
    main()
