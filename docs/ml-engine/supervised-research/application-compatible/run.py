"""Run the application-compatible protocol. Research only; the application never imports this.

    python -B <this folder>/run.py freeze | search | evaluate | finalize

Run from the repository root with the project .venv, after build_app_dataset.py. The splits,
metrics, calibration and threshold code are imported unchanged from the frozen full-feature
experiment. Existing outputs are never overwritten.
"""

from __future__ import annotations

import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import GroupKFold

HERE = Path(__file__).resolve().parent
FINAL = HERE.parent / "final-model"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(FINAL))
import train as T  # noqa: E402
from app_model import (  # noqa: E402
    DICTIONARY,
    FEATURE_SETS,
    GRIDS,
    MODEL_ORDER,
    SEED,
    AppModel,
    compute,
    new_estimator,
)
from distress_model import DistressModel  # noqa: E402

ROOT = T.ROOT
DATA = ROOT / "data" / "processed" / "supervised" / "application-compatible-v1"
MODELS = ROOT / "data" / "models" / "supervised" / "application-compatible-v1"
FULL = T.DATA  # final-v1, read only
BASELINES = T.BASELINES
YEARS = (*T.SELECTION_YEARS, *T.LATER_YEARS)
PERIODS = (("selection_blocks_2015_2021", T.SELECTION_YEARS),
           ("later_blocks_2022_2025q1", T.LATER_YEARS))
RETAINED_SHARE = 0.75
FROZEN = ("protocol.md", "run.py", "app_model.py", "build_app_dataset.py")


def load() -> pd.DataFrame:
    d = pd.read_parquet(DATA / "model-dataset.parquet").reset_index(drop=True)
    d["modelled"] = d.label_status.isin(["positive", "negative"])
    return d


def fit_scores(d: pd.DataFrame, name: str, params: dict[str, Any], feature_set: str,
               years: tuple[int, ...], shuffle: bool = False,
               usd_size: bool = False) -> pd.Series:
    out = pd.Series(np.nan, index=d.index)
    rng = np.random.default_rng(SEED)
    for year in years:
        train, test = T.block_masks(d, year)
        y = d.y[train].to_numpy()
        if shuffle:
            y = rng.permutation(y)
        model = AppModel(name, params, feature_set, usd_size).fit(d[train], y)
        out[test] = model.raw_score(d[test])
    return out


def warning_signs(d: pd.DataFrame) -> pd.Series:
    return ((d.ocf < 0).astype(int) + (d.equity < 0).astype(int)
            + (d.current_liabilities > d.current_assets).astype(int)).astype(float)


def baselines(d: pd.DataFrame) -> dict[str, pd.Series]:
    prevalence = pd.Series(np.nan, index=d.index)
    for year in YEARS:
        train, test = T.block_masks(d, year)
        prevalence[test] = d.y[train].mean()
    # the application's risk score on these rows was computed for final-v1 (same inputs)
    engine = pd.read_parquet(FULL / "risk-engine-scores.parquet").score
    assert len(engine) == len(d)
    return {"prevalence": prevalence, "warning_signs": warning_signs(d),
            "size_only": -np.log(d.total_assets), "risk_engine": engine}


def full_predictions(d: pd.DataFrame) -> pd.DataFrame:
    """The full-feature models' out-of-time scores, aligned row for row."""
    p = pd.read_parquet(FULL / "evaluation-predictions.parquet")
    mine = d[d.filing_date.dt.year >= T.SELECTION_YEARS[0]]
    assert len(p) == len(mine)
    for column in ("cik", "filing_date"):
        assert (p[column].to_numpy() == mine[column].to_numpy()).all()
    assert np.array_equal(p.y.fillna(-1).to_numpy(), mine.y.fillna(-1).to_numpy())
    p.index = mine.index
    return p.reindex(d.index)


def search() -> None:
    out = DATA / "search-results.json"
    if out.exists():
        raise SystemExit("search already run")
    d = load()
    d = d[d.filing_date < "2022-01-01"].reset_index(drop=True)
    results: list[dict[str, Any]] = []
    for name in MODEL_ORDER:
        for params in GRIDS[name]:
            for feature_set in FEATURE_SETS:
                start = time.perf_counter()
                score = fit_scores(d, name, params, feature_set, T.SELECTION_YEARS)
                value, by_year = T.weighted_ap(d, score, T.SELECTION_YEARS)
                results.append({"model": name, "params": params, "feature_set": feature_set,
                                "weighted_pr_auc": value, "pr_auc_by_year": by_year,
                                "seconds": round(time.perf_counter() - start, 1)})
                print(name, params, feature_set, round(value, 4), flush=True)
    best = {n: max((r for r in results if r["model"] == n), key=lambda r: r["weighted_pr_auc"])
            for n in MODEL_ORDER}
    top = max(r["weighted_pr_auc"] for r in best.values())
    chosen = next(n for n in MODEL_ORDER if best[n]["weighted_pr_auc"] >= top - T.TIE)
    T.write_new(out, {"written_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
                      "chosen": chosen, "best_per_model": best, "all": results})
    print("chosen", chosen, best[chosen])


def grouped_scores(d: pd.DataFrame, best: dict[str, Any]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Companies-apart scores, application and full-feature models on identical folds."""
    m = d[d.modelled]
    full_data = T.load()
    full = full_data[full_data.modelled]
    assert (m.cik.to_numpy() == full.cik.to_numpy()).all() and len(m) == len(full)
    m, full = m.reset_index(drop=True), full.reset_index(drop=True)
    full_best = json.loads((FULL / "search-results.json").read_text())["best_per_model"]
    folds = list(GroupKFold(n_splits=5, shuffle=True, random_state=SEED).split(
        m, m.y, groups=m.family))
    scores = pd.DataFrame(index=m.index)
    for name in MODEL_ORDER:
        for label, data, make, setting in (
                (name, m, AppModel, best[name]),
                (f"full_{name}", full, DistressModel, full_best[name])):
            s = np.full(len(m), np.nan)
            for train, test in folds:
                assert not set(m.family.iloc[train]) & set(m.family.iloc[test])
                model = make(name, setting["params"], setting["feature_set"]).fit(
                    data.iloc[train], data.y.iloc[train].to_numpy())
                s[test] = model.raw_score(data.iloc[test])
            scores[label] = s
        print("companies apart", name, flush=True)
    return m, scores


def paired(y: np.ndarray, weights: list[np.ndarray], a: np.ndarray,
           b: np.ndarray) -> dict[str, Any]:
    diff = [average_precision_score(y, a, sample_weight=w)
            - average_precision_score(y, b, sample_weight=w) for w in weights]
    first, second = average_precision_score(y, a), average_precision_score(y, b)
    return {"first": float(first), "second": float(second), "difference": float(first - second),
            "ci95": T.interval(diff), "first_as_share_of_second": float(first / second)}


def evaluate() -> None:
    out = DATA / "evaluation-results.json"
    if out.exists():
        raise SystemExit("evaluation already written")
    searched = json.loads((DATA / "search-results.json").read_text())
    best, chosen = searched["best_per_model"], searched["chosen"]
    d = load()
    scores = pd.DataFrame(index=d.index)
    for name in MODEL_ORDER:
        b = best[name]
        scores[name] = fit_scores(d, name, b["params"], b["feature_set"], YEARS)
        print("scored", name, flush=True)
    for name, s in baselines(d).items():
        scores[name] = s
    _, probabilities, thresholds = T.calibrate(d, scores)
    named = {n: scores[n] for n in scores.columns}
    probs = {n: probabilities[n] for n in scores.columns}
    full = full_predictions(d)
    full_results = json.loads((FULL / "evaluation-results.json").read_text())

    result: dict[str, Any] = {"chosen": chosen, "thresholds": thresholds}
    against_full: dict[str, Any] = {}
    for period, years in PERIODS:
        mask = d.modelled & d.filing_date.dt.year.isin(years)
        result[period] = T.period_report(d, mask, named, probs, thresholds, T.BOOTSTRAPS)
        weights = T.draws(d.family[mask].to_numpy(), T.BOOTSTRAPS)
        y = d.y[mask].to_numpy()
        reference = full["score_CatBoost"][mask].to_numpy()
        against_full[period] = {
            name: paired(y, weights, scores[name][mask].to_numpy(), reference)
            for name in MODEL_ORDER}
        against_full[period]["same_algorithm"] = {
            name: paired(y, weights, scores[name][mask].to_numpy(),
                         full[f"score_{name}"][mask].to_numpy()) for name in MODEL_ORDER}
        print("reported", period, flush=True)

    m, apart = grouped_scores(d, best)
    y = m.y.to_numpy().astype(bool)
    weights = T.draws(m.family.to_numpy(), T.BOOTSTRAPS)
    for name in ("warning_signs", "size_only", "risk_engine"):
        apart[name] = scores[name][d.modelled].to_numpy()
    result["companies_apart"] = {
        name: {"pr_auc": float(average_precision_score(y, apart[name])),
               "roc_auc": float(roc_auc_score(y, apart[name])),
               "top_share_of_each_year": {
                   str(r): {k: v for k, v in T.confusion(
                       y, T.top_share(m, apart[name], r).to_numpy(), np.ones(len(y))).items()
                       if k in ("recall", "precision", "false_positive_rate", "fn")}
                   for r in (0.05, 0.10)}}
        for name in apart.columns}
    against_full["companies_apart"] = {
        name: paired(y, weights, apart[name].to_numpy(), apart["full_CatBoost"].to_numpy())
        for name in MODEL_ORDER}
    against_full["companies_apart"]["same_algorithm"] = {
        name: paired(y, weights, apart[name].to_numpy(), apart[f"full_{name}"].to_numpy())
        for name in MODEL_ORDER}
    result["companies_apart_chosen_minus_warning_signs"] = paired(
        y, weights, apart[chosen].to_numpy(), apart["warning_signs"].to_numpy())
    result["against_full_features"] = against_full

    alert = probabilities[chosen] >= thresholds[chosen][T.PRIMARY]
    # breakdowns and error description use the frozen functions on the same columns
    view = d.assign(operating_cash_flow=d.ocf, stockholders_equity=d.equity,
                    retained_earnings=np.nan)
    view["sic"] = pd.read_parquet(FULL / "model-dataset.parquet", columns=["sic"]).sic.to_numpy()
    result["breakdowns_later_blocks"] = T.breakdowns(view, scores[chosen], alert)
    result["error_analysis_later_blocks"] = T.errors(view, alert)

    result["sensitivities"] = sensitivities(d, chosen, best, scores[chosen])
    b = best[chosen]
    with_size = fit_scores(d, chosen, b["params"], b["feature_set"], T.LATER_YEARS, usd_size=True)
    later = d.modelled & d.filing_date.dt.year.isin(T.LATER_YEARS)
    result["informational_usd_size_variant"] = paired(
        d.y[later].to_numpy(), T.draws(d.family[later].to_numpy(), T.BOOTSTRAPS),
        with_size[later].to_numpy(), scores[chosen][later].to_numpy())

    predictions = d[["cik", "family", "filing_date", "label_status", "y"]].copy()
    for name in scores.columns:
        predictions[f"score_{name}"] = scores[name]
        predictions[f"probability_{name}"] = probabilities[name]
    predictions[d.filing_date.dt.year >= T.SELECTION_YEARS[0]].to_parquet(
        DATA / "evaluation-predictions.parquet", index=False)

    result["full_feature_reference"] = {
        p: full_results[p]["models"]["CatBoost"] for p, _ in PERIODS}
    result["verdict_checks"], result["outcome"] = verdict(result, chosen)
    T.write_new(out, result)
    print("outcome", result["outcome"], result["verdict_checks"])


def sensitivities(d: pd.DataFrame, chosen: str, best: dict[str, Any],
                  score: pd.Series) -> dict[str, Any]:
    params, feature_set = best[chosen]["params"], best[chosen]["feature_set"]
    later = d.modelled & d.filing_date.dt.year.isin(T.LATER_YEARS)

    def metrics(s: pd.Series) -> dict[str, float]:
        return {"pr_auc": float(average_precision_score(d.y[later], s[later])),
                "roc_auc": float(roc_auc_score(d.y[later], s[later]))}

    def flags_only(columns: list[str]) -> pd.Series:
        out = pd.Series(np.nan, index=d.index)
        for year in T.LATER_YEARS:
            train, test = T.block_masks(d, year)
            a, b = (compute(d[k])[columns].isna().to_numpy("float64") for k in (train, test))
            model = new_estimator(chosen, params).fit(a, d.y[train].to_numpy().astype(int))
            out[test] = model.predict_proba(b)[:, 1]
        return out

    names = list(FEATURE_SETS[feature_set])
    return {
        "reference": metrics(score),
        "missing_value_flags_only": metrics(flags_only(names)),
        "flags_only_without_years_of_cash_information": metrics(
            flags_only([c for c in names if c != "years_of_cash"])),
        "shuffled_training_labels": metrics(
            fit_scores(d, chosen, params, feature_set, T.LATER_YEARS, shuffle=True)),
    }


def verdict(result: dict[str, Any], chosen: str) -> tuple[dict[str, Any], str]:
    def above(period: str, baseline: str) -> bool:
        return result[period]["pr_auc_difference"][f"{chosen}_minus_{baseline}"]["ci95"][0] > 0

    later = result[PERIODS[1][0]]["models"][chosen]["at_threshold"][T.PRIMARY]
    full = result["against_full_features"]
    checks = {
        "beats_every_baseline_in_both_periods": all(
            above(p, b) for p, _ in PERIODS for b in BASELINES),
        "beats_warning_signs_and_prevalence_in_both_periods": all(
            above(p, b) for p, _ in PERIODS for b in ("warning_signs", "prevalence")),
        "later_recall_at_5pct_threshold": later["recall"],
        "later_realised_alert_rate": later["alert_rate"],
        "flags_only_roc_auc": result["sensitivities"]["missing_value_flags_only"]["roc_auc"],
        "companies_apart_above_warning_signs": result["companies_apart"][chosen]["pr_auc"]
        > result["companies_apart"]["warning_signs"]["pr_auc"],
        "share_of_full_pr_auc_later": full[PERIODS[1][0]][chosen]["first_as_share_of_second"],
        "share_of_full_pr_auc_companies_apart":
            full["companies_apart"][chosen]["first_as_share_of_second"],
    }
    enough = (checks["beats_every_baseline_in_both_periods"]
              and checks["later_recall_at_5pct_threshold"] >= 0.40
              and checks["later_realised_alert_rate"] <= 0.08
              and checks["flags_only_roc_auc"] < 0.60
              and checks["companies_apart_above_warning_signs"]
              and checks["share_of_full_pr_auc_later"] >= RETAINED_SHARE
              and checks["share_of_full_pr_auc_companies_apart"] >= RETAINED_SHARE)
    if enough:
        return checks, "1: retains enough for a future integration review"
    if checks["beats_warning_signs_and_prevalence_in_both_periods"]:
        return checks, "2: some predictive signal but not reliable enough"
    return checks, "3: existing application fields are insufficient"


def finalize() -> None:
    if MODELS.exists():
        raise SystemExit("models exist; not overwritten")
    searched = json.loads((DATA / "search-results.json").read_text())
    best, chosen = searched["best_per_model"], searched["chosen"]
    d = load()
    selection = d.modelled & d.filing_date.dt.year.isin(T.SELECTION_YEARS)
    train = d.modelled & (d.filing_date < T.FINAL_TRAIN_BEFORE)
    after = d.modelled & (d.filing_date >= T.FINAL_TRAIN_BEFORE)
    future = pd.read_parquet(DATA / "future-cohort.parquet")
    predictions = future[["cik", "adsh", "filing_date"]].copy()
    checks: dict[str, Any] = {}
    MODELS.mkdir(parents=True)
    for name in MODEL_ORDER:
        b = best[name]
        oot = fit_scores(d, name, b["params"], b["feature_set"], T.SELECTION_YEARS)
        model = AppModel(name, b["params"], b["feature_set"]).fit(d[train], d.y[train].to_numpy())
        model.calibrator = T.calibrator_for(name, oot[selection], d.y[selection])
        p = T.calibrated(name, model.calibrator, oot[selection]).to_numpy()
        model.thresholds = {str(r): T.threshold_for(p, r) for r in T.LEVELS}
        model.metadata = {
            "model": name, "dataset": "openfundex-application-compatible-v1",
            "research_only": True, "chosen": name == chosen, "params": b["params"],
            "feature_set": b["feature_set"], "feature_names": model.features,
            "dataset_sha256": T.sha(DATA / "model-dataset.parquet"),
            "trained_on_filings_before": str(T.FINAL_TRAIN_BEFORE.date()),
            "training_rows": int(train.sum()), "training_bankruptcies": int(d.y[train].sum()),
            "thresholds": model.thresholds, "primary_alert_level": T.PRIMARY, "seed": SEED,
            "versions": T.versions(),
        }
        path = MODELS / f"{name}.joblib"
        joblib.dump(model, path, compress=3)
        assert np.allclose(joblib.load(path).probability(d[train].head(300)),
                           model.probability(d[train].head(300)))
        T.write_new(MODELS / f"{name}.json", model.metadata | {"model_sha256": T.sha(path)})
        probability = model.probability(d[after])
        y = d.y[after].to_numpy().astype(bool)
        checks[name] = {
            "rows": len(y), "bankruptcies": int(y.sum()),
            "pr_auc": float(average_precision_score(y, probability)),
            "roc_auc": float(roc_auc_score(y, probability)),
            "brier": float(np.mean((probability - y) ** 2)),
            "brier_constant": float(np.mean((y.mean() - y) ** 2)),
            "at_threshold": {k: T.confusion(y, probability >= t, np.ones(len(y)))
                             for k, t in model.thresholds.items()},
        }
        scored = model.predict(future)
        predictions[f"probability_{name}"] = scored.probability
        predictions[f"alert_{name}"] = scored.alert
        if name == chosen:
            importance = explain(model, d[after])
        print("saved", name, flush=True)
    predictions.to_csv(DATA / "future-cohort-predictions.csv", index=False)
    T.write_new(DATA / "final-model-results.json", {
        "written_at_utc": datetime.now(UTC).isoformat(timespec="seconds"), "chosen": chosen,
        "check_on_filings_after_training_cut": checks, "global_importance": importance,
        "future_cohort": {
            "rows": len(predictions),
            "alerts_at_5pct": {n: int(predictions[f"alert_{n}"].sum()) for n in MODEL_ORDER},
            "predictions_sha256": T.sha(DATA / "future-cohort-predictions.csv")},
    })


def explain(model: AppModel, x: pd.DataFrame) -> dict[str, float]:
    """The frozen SHAP routine reads feature names from a builder; give it one."""
    model.builder = type("Names", (), {"feature_names_": model.features})()
    try:
        return T.explain(model, x)
    finally:
        del model.builder


def main(stage: str) -> None:
    if stage == "freeze":
        if (HERE / "freeze.json").exists() or MODELS.exists():
            raise SystemExit("already frozen or models exist")
        assert set(FEATURE_SETS["core_trend_sector"]) < set(DICTIONARY)
        T.check_frozen()
        T.write_new(HERE / "freeze.json", {
            "frozen_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "versions": T.versions(),
            "sha256": {p.relative_to(ROOT).as_posix(): T.sha(p) for p in
                       [*(HERE / n for n in FROZEN), FINAL / "freeze.json",
                        DATA / "model-dataset.parquet", DATA / "future-cohort.parquet"]},
        })
        print((HERE / "freeze.json").read_text())
        return
    record = json.loads((HERE / "freeze.json").read_text())
    for name, digest in record["sha256"].items():
        if T.sha(ROOT / name) != digest:
            raise SystemExit(f"{name} changed after the freeze")
    T.check_frozen()
    {"search": search, "evaluate": evaluate, "finalize": finalize}[stage]()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
