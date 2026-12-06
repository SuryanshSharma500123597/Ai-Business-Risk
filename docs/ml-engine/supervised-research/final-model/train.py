"""Run the frozen protocol. Research only; the application never imports this.

    python -B <this folder>/train.py freeze     # hash protocol, code and data before any fit
    python -B <this folder>/train.py search     # selection blocks only (filings to 2021)
    python -B <this folder>/train.py evaluate   # all reporting
    python -B <this folder>/train.py finalize   # final model, artifacts, future-cohort scores

Run from the repository root with the project .venv. Existing outputs are never overwritten.
"""

from __future__ import annotations

import hashlib
import json
import platform
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import catboost
import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import GroupKFold

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))
from distress_features import DICTIONARY, FEATURE_SETS, compute  # noqa: E402
from distress_model import (  # noqa: E402
    GRIDS,
    MODEL_ORDER,
    SEED,
    DistressModel,
    logit,
    new_estimator,
)

DATA = ROOT / "data" / "processed" / "supervised" / "final-v1"
MODELS = ROOT / "data" / "models" / "supervised" / "final-v1"
SELECTION_YEARS = tuple(range(2015, 2022))
LATER_YEARS = (2022, 2023, 2024, 2025)
LEVELS = (0.01, 0.02, 0.05, 0.10)
BUDGETS = (0.01, 0.02, 0.05, 0.10, 0.20)
PRIMARY = "0.05"
TIE = 0.005
BOOTSTRAPS = 2000
FINAL_TRAIN_BEFORE = pd.Timestamp("2024-04-01")
BASELINES = ("prevalence", "warning_signs", "size_only", "risk_engine")
FROZEN = ("protocol.md", "train.py", "distress_features.py", "distress_model.py",
          "build_dataset.py", "label_updates.py")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_new(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=1, default=float)


def versions() -> dict[str, str]:
    return {"python": platform.python_version(), "scikit-learn": sklearn.__version__,
            "numpy": np.__version__, "pandas": pd.__version__, "catboost": catboost.__version__,
            "joblib": joblib.__version__}


def check_frozen() -> None:
    record = json.loads((HERE / "freeze.json").read_text())
    for name, digest in record["sha256"].items():
        if sha(ROOT / name) != digest:
            raise SystemExit(f"{name} changed after the freeze")


def load() -> pd.DataFrame:
    """Every development row; ``modelled`` marks those with a positive or negative label."""
    d = pd.read_parquet(DATA / "model-dataset.parquet").reset_index(drop=True)
    d["modelled"] = d.label_status.isin(["positive", "negative"])
    return d


# ------------------------------------------------------------------------------------ splits
def block_masks(d: pd.DataFrame, year: int) -> tuple[pd.Series, pd.Series]:
    """Train: outcome known before the block starts. Test: filings of that calendar year."""
    start = pd.Timestamp(year, 1, 1)
    train = d.modelled & (d.filing_date < start - pd.Timedelta(days=365))
    return train, d.filing_date.dt.year == year


def fit_scores(d: pd.DataFrame, name: str, params: dict[str, Any], feature_set: str,
               years: tuple[int, ...], shuffle: bool = False) -> pd.Series:
    """Out-of-time scores for every row of the given blocks (competing rows included)."""
    out = pd.Series(np.nan, index=d.index)
    rng = np.random.default_rng(SEED)
    for year in years:
        train, test = block_masks(d, year)
        y = d.y[train].to_numpy()
        if shuffle:
            y = rng.permutation(y)
        model = DistressModel(name, params, feature_set).fit(d[train], y)
        out[test] = model.raw_score(d[test])
    return out


def weighted_ap(d: pd.DataFrame, score: pd.Series, years: tuple[int, ...]) -> tuple[float, dict]:
    values, weights = {}, {}
    for year in years:
        m = d.modelled & (d.filing_date.dt.year == year)
        values[year] = float(average_precision_score(d.y[m], score[m]))
        weights[year] = float(d.y[m].sum())
    total = sum(weights.values())
    return sum(values[k] * weights[k] for k in years) / total, values


# ------------------------------------------------------------------------------------ baselines
def warning_signs(d: pd.DataFrame) -> pd.Series:
    """Verified fields only; a missing sign counts as absent."""
    return ((d.operating_cash_flow < 0).astype(int) + (d.stockholders_equity < 0).astype(int)
            + (d.current_liabilities > d.current_assets).astype(int)
            + (d.retained_earnings < 0).astype(int)).astype(float)


def engine_scores(d: pd.DataFrame) -> pd.Series:
    """The application's deterministic composite score, imported read-only."""
    cache = DATA / "risk-engine-scores.parquet"
    if cache.exists():
        return pd.read_parquet(cache).score
    from backend.risk_engine.engine import QuantitativeRiskEngine

    engine = QuantitativeRiskEngine()
    fields = {
        "revenue": "revenue", "total_assets": "total_assets",
        "total_liabilities": "total_liabilities", "current_assets": "current_assets",
        "current_liabilities": "current_liabilities", "equity": "stockholders_equity",
        "cash": "cash_and_equivalents", "ocf": "operating_cash_flow",
        "receivables": "accounts_receivable", "inventory": "inventory",
        "payables": "accounts_payable", "interest_expense": "interest_expense",
        "lt_debt": "long_term_debt",
    }
    scores = []
    for row in d.to_dict("records"):
        period = {k: None if pd.isna(row[v]) else float(row[v]) for k, v in fields.items()}
        period |= {"period_end": str(row["period_end_date"].date()), "frequency": "annual"}
        report = engine.evaluate_company({"profile": {"name": "research"}, "periods": [period]})
        scores.append(report.composite.score)
    out = pd.Series(scores, index=d.index, dtype="float64")
    out = out.fillna(out.median())
    pd.DataFrame({"score": out}).to_parquet(cache)
    return out


def baseline_scores(d: pd.DataFrame) -> dict[str, pd.Series]:
    prevalence = pd.Series(np.nan, index=d.index)
    for year in (*SELECTION_YEARS, *LATER_YEARS):
        train, test = block_masks(d, year)
        prevalence[test] = d.y[train].mean()
    return {"prevalence": prevalence, "warning_signs": warning_signs(d),
            "size_only": -np.log(d.total_assets), "risk_engine": engine_scores(d)}


# ------------------------------------------------------------------------------------ metrics
def calibrator_for(name: str, score: pd.Series, y: pd.Series) -> LogisticRegression:
    x = logit(score.to_numpy()) if name in MODEL_ORDER else score.to_numpy().reshape(-1, 1)
    return LogisticRegression(C=1e6, max_iter=5000).fit(x, y.astype(int))


def calibrated(name: str, model: LogisticRegression, score: pd.Series) -> pd.Series:
    x = logit(score.to_numpy()) if name in MODEL_ORDER else score.to_numpy().reshape(-1, 1)
    return pd.Series(model.predict_proba(x)[:, 1], index=score.index)


def threshold_for(p: np.ndarray, rate: float) -> float:
    """Smallest observed value whose alert share (p >= it) does not exceed ``rate``."""
    values, counts = np.unique(p, return_counts=True)
    share = counts[::-1].cumsum()[::-1] / len(p)
    allowed = values[share <= rate]
    return float(allowed.min()) if len(allowed) else float(values.max() + 1e-9)


def confusion(y: np.ndarray, alert: np.ndarray, w: np.ndarray) -> dict[str, float]:
    tp, fp = float(w[alert & y].sum()), float(w[alert & ~y].sum())
    fn, tn = float(w[~alert & y].sum()), float(w[~alert & ~y].sum())
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    return {
        "tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": precision, "recall": recall,
        "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0,
        "false_positive_rate": fp / (fp + tn) if fp + tn else 0.0,
        "alert_rate": (tp + fp) / (tp + fp + fn + tn),
        "alerts_per_bankruptcy_found": (tp + fp) / tp if tp else None,
    }


def top_share(d: pd.DataFrame, score: pd.Series, rate: float) -> pd.Series:
    """Flag the highest ``rate`` of each filing year (ties broken by row order, seeded)."""
    rng = np.random.default_rng(SEED)
    jitter = pd.Series(rng.random(len(score)), index=score.index)
    flag = pd.Series(False, index=score.index)
    for _, index in score.groupby(d.filing_date[score.index].dt.year).groups.items():
        order = pd.DataFrame({"s": score[index], "j": jitter[index]}).sort_values(
            ["s", "j"], ascending=False)
        flag[order.index[: max(1, round(rate * len(order)))]] = True
    return flag


def draws(family: np.ndarray, n: int) -> list[np.ndarray]:
    ids, index = np.unique(family, return_inverse=True)
    rng = np.random.default_rng(SEED)
    return [np.bincount(rng.integers(0, len(ids), len(ids)), minlength=len(ids))[index]
            .astype("float64") for _ in range(n)]


def interval(values: list[float]) -> list[float]:
    return [float(np.percentile(values, 2.5)), float(np.percentile(values, 97.5))]


def reliability(y: np.ndarray, p: np.ndarray) -> tuple[list[dict[str, float]], float]:
    edges = np.unique(np.quantile(p, [0, .2, .4, .6, .8, .9, .95, .98, 1]))
    if len(edges) < 2:
        edges = np.array([p.min(), p.max() + 1e-9])
    index = np.clip(np.searchsorted(edges, p, side="right") - 1, 0, len(edges) - 2)
    table = [{"rows": int((index == b).sum()), "mean_predicted": float(p[index == b].mean()),
              "observed_rate": float(y[index == b].mean()),
              "bankruptcies": int(y[index == b].sum())}
             for b in np.unique(index)]
    ece = sum(r["rows"] * abs(r["mean_predicted"] - r["observed_rate"]) for r in table) / len(y)
    return table, float(ece)


def period_report(d: pd.DataFrame, mask: pd.Series, scores: dict[str, pd.Series],
                  probabilities: dict[str, pd.Series], thresholds: dict[str, dict[str, float]],
                  bootstraps: int) -> dict[str, Any]:
    y = d.y[mask].to_numpy().astype(bool)
    weights = draws(d.family[mask].to_numpy(), bootstraps)
    one = np.ones(len(y))
    out: dict[str, Any] = {"rows": len(y), "companies": int(d.cik[mask].nunique()),
                           "bankruptcies": int(y.sum()), "prevalence": float(y.mean()),
                           "models": {}}
    ap_draws: dict[str, np.ndarray] = {}
    for name, score in scores.items():
        s = score[mask].to_numpy()
        p = probabilities[name][mask].to_numpy()
        ap_draws[name] = np.array(
            [average_precision_score(y, s, sample_weight=w) for w in weights])
        table, ece = reliability(y, p)
        entry: dict[str, Any] = {
            "pr_auc": float(average_precision_score(y, s)), "pr_auc_ci95": interval(ap_draws[name]),
            "roc_auc": float(roc_auc_score(y, s)),
            "roc_auc_ci95": interval([roc_auc_score(y, s, sample_weight=w) for w in weights]),
            "brier": float(np.mean((p - y) ** 2)),
            "brier_constant": float(np.mean((y.mean() - y) ** 2)),
            "expected_calibration_error": ece, "mean_predicted": float(p.mean()),
            "calibration_table": table, "at_threshold": {}, "top_share_of_each_year": {},
        }
        for key, t in thresholds[name].items():
            alert = p >= t
            sample = [confusion(y, alert, w) for w in weights]
            entry["at_threshold"][key] = confusion(y, alert, one) | {
                "ci95": {m: interval([r[m] for r in sample])
                         for m in ("recall", "precision", "false_positive_rate", "alert_rate")}}
        for rate in BUDGETS:
            flag = top_share(d, score[mask], rate).to_numpy()
            v = confusion(y, flag, one)
            entry["top_share_of_each_year"][str(rate)] = {
                k: v[k] for k in ("recall", "precision", "false_positive_rate", "alert_rate")}
        out["models"][name] = entry
    out["pr_auc_difference"] = {
        f"{m}_minus_{b}": {
            "difference": out["models"][m]["pr_auc"] - out["models"][b]["pr_auc"],
            "ci95": interval(list(ap_draws[m] - ap_draws[b])),
        } for m in scores if m in MODEL_ORDER for b in scores if b in BASELINES
    }
    return out


# ------------------------------------------------------------------------------------ stages
def search() -> None:
    out = DATA / "search-results.json"
    if out.exists():
        raise SystemExit("search already run")
    d = load()
    d = d[d.filing_date < "2022-01-01"].reset_index(drop=True)  # later years are not touched
    results: list[dict[str, Any]] = []
    for name in MODEL_ORDER:
        for params in GRIDS[name]:
            for feature_set in FEATURE_SETS:
                start = time.perf_counter()
                score = fit_scores(d, name, params, feature_set, SELECTION_YEARS)
                value, by_year = weighted_ap(d, score, SELECTION_YEARS)
                results.append({"model": name, "params": params, "feature_set": feature_set,
                                "weighted_pr_auc": value, "pr_auc_by_year": by_year,
                                "seconds": round(time.perf_counter() - start, 1)})
                print(name, params, feature_set, round(value, 4), results[-1]["seconds"],
                      flush=True)
    best = {n: max((r for r in results if r["model"] == n), key=lambda r: r["weighted_pr_auc"])
            for n in MODEL_ORDER}
    top = max(r["weighted_pr_auc"] for r in best.values())
    chosen = next(n for n in MODEL_ORDER if best[n]["weighted_pr_auc"] >= top - TIE)
    write_new(out, {"written_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
                    "chosen": chosen, "best_per_model": best, "all": results,
                    "tie_margin": TIE})
    print("chosen", chosen, best[chosen])


def all_out_of_time(d: pd.DataFrame, best: dict[str, Any]) -> pd.DataFrame:
    frame = pd.DataFrame(index=d.index)
    for name in MODEL_ORDER:
        b = best[name]
        frame[name] = fit_scores(d, name, b["params"], b["feature_set"],
                                 (*SELECTION_YEARS, *LATER_YEARS))
        print("scored", name, flush=True)
    for name, s in baseline_scores(d).items():
        frame[name] = s
    return frame


def calibrate(d: pd.DataFrame, scores: pd.DataFrame) -> tuple[dict, pd.DataFrame, dict]:
    """Calibrators and thresholds from the selection blocks only."""
    selection = d.modelled & d.filing_date.dt.year.isin(SELECTION_YEARS)
    scored = d.filing_date.dt.year.isin((*SELECTION_YEARS, *LATER_YEARS))
    calibrators, probabilities, thresholds = {}, pd.DataFrame(index=d.index), {}
    for name in scores.columns:
        if name == "prevalence":
            probabilities[name] = scores[name]
            thresholds[name] = {}
            continue
        calibrators[name] = calibrator_for(name, scores[name][selection], d.y[selection])
        probabilities.loc[scored, name] = calibrated(name, calibrators[name],
                                                     scores[name][scored])
        thresholds[name] = {str(r): threshold_for(probabilities[name][selection].to_numpy(), r)
                            for r in LEVELS}
    return calibrators, probabilities, thresholds


def company_separated(d: pd.DataFrame, best: dict[str, Any], baselines: dict[str, pd.Series],
                      bootstraps: int) -> dict[str, Any]:
    m = d[d.modelled].reset_index()
    folds = list(GroupKFold(n_splits=5, shuffle=True, random_state=SEED).split(
        m, m.y, groups=m.family))
    scores: dict[str, pd.Series] = {}
    for name in MODEL_ORDER:
        s = pd.Series(np.nan, index=m.index)
        for train, test in folds:
            assert not set(m.family.iloc[train]) & set(m.family.iloc[test])
            model = DistressModel(name, best[name]["params"], best[name]["feature_set"]).fit(
                m.iloc[train], m.y.iloc[train].to_numpy())
            s.iloc[test] = model.raw_score(m.iloc[test])
        scores[name] = s
    for name in ("warning_signs", "size_only", "risk_engine"):
        scores[name] = pd.Series(baselines[name][m["index"]].to_numpy(), index=m.index)
    y = m.y.to_numpy().astype(bool)
    weights = draws(m.family.to_numpy(), bootstraps)
    out: dict[str, Any] = {"rows": len(m), "bankruptcies": int(y.sum()), "folds": 5, "models": {}}
    ap: dict[str, np.ndarray] = {}
    for name, s in scores.items():
        ap[name] = np.array([average_precision_score(y, s, sample_weight=w) for w in weights])
        out["models"][name] = {
            "pr_auc": float(average_precision_score(y, s)), "pr_auc_ci95": interval(ap[name]),
            "roc_auc": float(roc_auc_score(y, s)),
            "top_share_of_each_year": {
                str(r): {k: v for k, v in confusion(
                    y, top_share(m, s, r).to_numpy(), np.ones(len(y))).items()
                    if k in ("recall", "precision", "false_positive_rate")} for r in BUDGETS},
        }
    out["pr_auc_difference"] = {
        f"{a}_minus_warning_signs": {
            "difference": out["models"][a]["pr_auc"] - out["models"]["warning_signs"]["pr_auc"],
            "ci95": interval(list(ap[a] - ap["warning_signs"]))} for a in MODEL_ORDER}
    return out


def later_scores_for(d: pd.DataFrame, matrix_of: Any, name: str, params: dict[str, Any],
                     shuffle: bool = False) -> pd.Series:
    """Later-block scores for a variant that uses its own inputs. Never used for selection."""
    out = pd.Series(np.nan, index=d.index)
    rng = np.random.default_rng(SEED)
    for year in LATER_YEARS:
        train, test = block_masks(d, year)
        y = d.y[train].to_numpy().astype(int)
        if shuffle:
            y = rng.permutation(y)
        a, b = matrix_of(d[train], d[test])
        out[test] = new_estimator(name, params).fit(a, y).predict_proba(b)[:, 1]
    return out


def sensitivities(d: pd.DataFrame, chosen: str, best: dict[str, Any],
                  score: pd.Series) -> dict[str, Any]:
    params, feature_set = best[chosen]["params"], best[chosen]["feature_set"]
    later = d.modelled & d.filing_date.dt.year.isin(LATER_YEARS)

    def metrics(s: pd.Series, mask: pd.Series, y: pd.Series | None = None) -> dict[str, float]:
        target = d.y[mask] if y is None else y[mask]
        return {"rows": int(mask.sum()), "bankruptcies": int(target.sum()),
                "pr_auc": float(average_precision_score(target, s[mask])),
                "roc_auc": float(roc_auc_score(target, s[mask]))}

    def flags(train: pd.DataFrame, test: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        names = list(FEATURE_SETS[feature_set])
        return tuple(compute(g)[names].isna().to_numpy("float64") for g in (train, test))

    def with_income(train: pd.DataFrame, test: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        model = DistressModel(chosen, params, feature_set)
        model.fit(train, train.y.to_numpy())
        extra = []
        for g in (train, test):
            ta = g.total_assets
            more = np.column_stack([(g.unreliable_net_income / ta).clip(-5, 5),
                                    (g.unreliable_operating_income / ta).clip(-5, 5)])
            if model.imputer is not None:
                more = np.nan_to_num(more)
            extra.append(np.column_stack([model.matrix(g), more]))
        return extra[0], extra[1]

    strict_mask = d.filing_date.dt.year.isin(LATER_YEARS) & d.y_strict.notna()
    return {
        "later_blocks_reference": metrics(score, later),
        "missing_value_flags_only": metrics(
            later_scores_for(d, flags, chosen, params), later),
        "shuffled_training_labels": metrics(
            fit_scores(d, chosen, params, feature_set, LATER_YEARS, shuffle=True), later),
        "competing_events_counted_as_negative": metrics(score, strict_mask, d.y_strict),
        "without_companies_under_1m_usd": metrics(score, later & (d.total_assets >= 1e6)),
        "with_defective_income_fields_for_information": metrics(
            later_scores_for(d, with_income, chosen, params), later),
    }


def breakdowns(d: pd.DataFrame, score: pd.Series, alert: pd.Series) -> dict[str, Any]:
    later = d.modelled & d.filing_date.dt.year.isin(LATER_YEARS)
    x = d[later]
    keys = {
        "filing_year": x.filing_date.dt.year.astype(str),
        "sector": pd.cut(x.sic, [0, 999, 1499, 1799, 3999, 4999, 5199, 5999, 8999, 9999],
                         labels=["agriculture", "mining and oil", "construction", "manufacturing",
                                 "transport and utilities", "wholesale", "retail", "services",
                                 "other"]).astype(str),
        "total_assets": pd.cut(x.total_assets, [0, 1e6, 1e7, 1e8, 1e9, 1e10, np.inf],
                               labels=["<1m", "1-10m", "10-100m", "0.1-1bn", "1-10bn",
                                       ">10bn"]).astype(str),
        "warning_signs": warning_signs(x).astype(int).astype(str),
        "previous_year": np.where(x.prev_total_assets.notna(), "present", "absent"),
    }
    out: dict[str, Any] = {}
    for title, key in keys.items():
        out[title] = {}
        key = pd.Series(np.asarray(key), index=x.index)
        for value in sorted(key.unique()):
            index = key.index[key == value]
            y = d.y[index].to_numpy().astype(bool)
            v = confusion(y, alert[index].to_numpy(), np.ones(len(index)))
            entry: dict[str, Any] = {
                "rows": len(index), "bankruptcies": int(y.sum()), "alerts": int(alert[index].sum()),
                "alert_rate": v["alert_rate"], "false_positive_rate": v["false_positive_rate"]}
            if y.sum() >= 15:
                entry |= {"recall": v["recall"], "precision": v["precision"],
                          "pr_auc": float(average_precision_score(y, score[index]))}
            out[title][str(value)] = entry
    seen_before = pd.Series(False, index=d.index)
    for year in LATER_YEARS:
        train, test = block_masks(d, year)
        seen_before[test] = d.family[test].isin(set(d.family[train]))
    m = later & ~seen_before
    out["companies_unseen_in_training"] = {
        "rows": int(m.sum()), "bankruptcies": int(d.y[m].sum()),
        "pr_auc": float(average_precision_score(d.y[m], score[m])),
        "roc_auc": float(roc_auc_score(d.y[m], score[m])),
        "recall": confusion(d.y[m].to_numpy().astype(bool), alert[m].to_numpy(),
                            np.ones(int(m.sum())))["recall"],
    }
    return out


def errors(d: pd.DataFrame, alert: pd.Series) -> dict[str, Any]:
    later = d.modelled & d.filing_date.dt.year.isin(LATER_YEARS)
    register = pd.read_csv(DATA / "label-register-v2.csv", parse_dates=["petition_date"])
    petitions = register[register.claim_class == "accepted"].groupby("cik").petition_date.min()
    signs = warning_signs(d)

    def describe(index: pd.Index) -> dict[str, Any]:
        g = d.loc[index]
        gap = (g.petition_used - g.filing_date).dt.days
        return {
            "rows": len(g), "median_total_assets": float(g.total_assets.median()),
            "share_two_or_more_warning_signs": float((signs[index] >= 2).mean()),
            "share_no_warning_sign": float((signs[index] == 0).mean()),
            "share_negative_operating_cash_flow": float((g.operating_cash_flow < 0).mean()),
            "share_without_previous_year": float(g.prev_total_assets.isna().mean()),
            "median_days_to_petition": None if gap.isna().all() else float(gap.median()),
        }

    positive, negative = later & (d.y == 1), later & (d.y == 0)
    false = d.index[negative & alert]
    first = d.cik[false].map(petitions)
    return {
        "bankruptcies_found": describe(d.index[positive & alert]),
        "bankruptcies_missed": describe(d.index[positive & ~alert]),
        "false_alerts": describe(false) | {
            "share_that_petitioned_later_than_a_year": float(
                ((first - d.filing_date[false]).dt.days > 365).mean())},
        "correct_non_alerts": describe(d.index[negative & ~alert]),
    }


def evaluate() -> None:
    out = DATA / "evaluation-results.json"
    if out.exists():
        raise SystemExit("evaluation already written")
    searched = json.loads((DATA / "search-results.json").read_text())
    best, chosen = searched["best_per_model"], searched["chosen"]
    d = load()
    scores = all_out_of_time(d, best)
    _, probabilities, thresholds = calibrate(d, scores)
    named = {n: scores[n] for n in scores.columns}
    probs = {n: probabilities[n] for n in scores.columns}
    result: dict[str, Any] = {"chosen": chosen, "thresholds": thresholds}
    for period, years in (("selection_blocks_2015_2021", SELECTION_YEARS),
                          ("later_blocks_2022_2025q1", LATER_YEARS)):
        mask = d.modelled & d.filing_date.dt.year.isin(years)
        result[period] = period_report(d, mask, named, probs, thresholds, BOOTSTRAPS)
        print("reported", period, flush=True)
    result["pr_auc_by_year"] = {
        n: {int(year): float(average_precision_score(d.y[m], scores[n][m]))
            for year in (*SELECTION_YEARS, *LATER_YEARS)
            for m in [d.modelled & (d.filing_date.dt.year == year)]}
        for n in scores.columns}
    result["bankruptcies_by_year"] = {
        int(k): int(v) for k, v in d[d.modelled].groupby(d.filing_date.dt.year).y.sum().items()}
    result["company_separated"] = company_separated(
        d, best, {n: scores[n] for n in scores.columns}, BOOTSTRAPS)
    print("company separated done", flush=True)
    alert = probabilities[chosen] >= thresholds[chosen][PRIMARY]
    result["breakdowns_later_blocks"] = breakdowns(d, scores[chosen], alert)
    result["error_analysis_later_blocks"] = errors(d, alert)
    result["sensitivities"] = sensitivities(d, chosen, best, scores[chosen])
    predictions = d[["cik", "family", "filing_date", "label_status", "y"]].copy()
    for name in scores.columns:
        predictions[f"score_{name}"] = scores[name]
        predictions[f"probability_{name}"] = probabilities[name]
    predictions = predictions[d.filing_date.dt.year >= SELECTION_YEARS[0]]
    predictions.to_parquet(DATA / "evaluation-predictions.parquet", index=False)

    # the verdict rules of the protocol
    periods = ("selection_blocks_2015_2021", "later_blocks_2022_2025q1")
    beats = {p: all(result[p]["pr_auc_difference"][f"{chosen}_minus_{b}"]["ci95"][0] > 0
                    for b in BASELINES) for p in periods}
    later = result[periods[1]]["models"][chosen]["at_threshold"][PRIMARY]
    checks = {
        "beats_every_baseline_in_both_periods": beats,
        "later_recall_at_5pct_threshold": later["recall"],
        "later_realised_alert_rate": later["alert_rate"],
        "flags_only_roc_auc": result["sensitivities"]["missing_value_flags_only"]["roc_auc"],
        "companies_apart_pr_auc_vs_warning_signs": [
            result["company_separated"]["models"][chosen]["pr_auc"],
            result["company_separated"]["models"]["warning_signs"]["pr_auc"]],
    }
    if not all(beats.values()):
        verdict = "not sufficiently reliable for use"
    elif (checks["later_recall_at_5pct_threshold"] >= 0.40
          and checks["later_realised_alert_rate"] <= 0.08
          and checks["flags_only_roc_auc"] < 0.60
          and checks["companies_apart_pr_auc_vs_warning_signs"][0]
          > checks["companies_apart_pr_auc_vs_warning_signs"][1]):
        verdict = "suitable for further validation"
    else:
        verdict = "research-only"
    result["verdict_checks"], result["verdict"] = checks, verdict
    write_new(out, result)
    print("verdict", verdict, checks)


def finalize() -> None:
    if (MODELS / "model.joblib").exists():
        raise SystemExit("final model exists; not overwritten")
    searched = json.loads((DATA / "search-results.json").read_text())
    chosen = searched["chosen"]
    best = searched["best_per_model"][chosen]
    d = load()
    # calibration and thresholds: the chosen configuration's selection-block predictions
    oot = fit_scores(d, chosen, best["params"], best["feature_set"], SELECTION_YEARS)
    selection = d.modelled & d.filing_date.dt.year.isin(SELECTION_YEARS)
    train = d.modelled & (d.filing_date < FINAL_TRAIN_BEFORE)
    start = time.perf_counter()
    model = DistressModel(chosen, best["params"], best["feature_set"]).fit(
        d[train], d.y[train].to_numpy())
    seconds = time.perf_counter() - start
    model.calibrator = calibrator_for(chosen, oot[selection], d.y[selection])
    p = calibrated(chosen, model.calibrator, oot[selection]).to_numpy()
    model.thresholds = {str(r): threshold_for(p, r) for r in LEVELS}
    manifest = json.loads((DATA / "dataset-manifest.json").read_text())
    model.metadata = {
        "model_version": "final-v1", "research_only": True, "target": manifest["target"],
        "algorithm": chosen, "params": best["params"], "feature_set": best["feature_set"],
        "features": model.builder.feature_names_, "seed": SEED,
        "trained_on_filings_before": str(FINAL_TRAIN_BEFORE.date()),
        "training_rows": int(train.sum()), "training_bankruptcies": int(d.y[train].sum()),
        "thresholds": model.thresholds, "primary_alert_level": PRIMARY,
        "dataset_sha256": sha(DATA / "model-dataset.parquet"), "versions": versions(),
        "fit_seconds": round(seconds, 1),
    }
    MODELS.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, MODELS / "model.joblib", compress=3)
    reloaded = joblib.load(MODELS / "model.joblib")
    assert np.allclose(reloaded.probability(d[train].head(500)),
                       model.probability(d[train].head(500)))

    # filings after the training cut with complete outcomes: a look at the fitted model itself
    after = d.modelled & (d.filing_date >= FINAL_TRAIN_BEFORE)
    probability = model.probability(d[after])
    y = d.y[after].to_numpy().astype(bool)
    check = {
        "rows": int(after.sum()), "bankruptcies": int(y.sum()),
        "pr_auc": float(average_precision_score(y, probability)),
        "roc_auc": float(roc_auc_score(y, probability)),
        "brier": float(np.mean((probability - y) ** 2)),
        "brier_constant": float(np.mean((y.mean() - y) ** 2)),
        "mean_predicted": float(probability.mean()), "observed_rate": float(y.mean()),
        "at_threshold": {k: confusion(y, probability >= t, np.ones(len(y)))
                         for k, t in model.thresholds.items()},
    }

    # reserved cohort: scored once, no outcomes joined
    future = pd.read_parquet(DATA / "future-cohort.parquet")
    scored = future[["cik", "adsh", "filing_date"]].join(model.predict(future))
    scored["score_warning_signs"] = warning_signs(future)
    scored.to_csv(DATA / "future-cohort-predictions.csv", index=False)

    importance = explain(model, d[after])
    write_new(MODELS / "model-metadata.json", model.metadata | {
        "model_sha256": sha(MODELS / "model.joblib"),
        "model_bytes": (MODELS / "model.joblib").stat().st_size})
    write_new(DATA / "final-model-results.json", {
        "written_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "check_on_filings_after_training_cut": check, "global_importance": importance,
        "future_cohort": {
            "rows": len(scored), "alerts_by_level": {
                k: int((scored.probability >= t).sum()) for k, t in model.thresholds.items()},
            "predictions_sha256": sha(DATA / "future-cohort-predictions.csv"),
            "outcomes_complete_after": "2027-03-31"},
    })
    print(json.dumps({"check": check, "future_alerts": int(scored.alert.sum())}, default=float))


def explain(model: DistressModel, x: pd.DataFrame) -> dict[str, float]:
    """Mean absolute SHAP value per feature (log-odds, or probability for Random Forest)."""
    matrix = model.matrix(x)
    sample = matrix[np.random.default_rng(SEED).choice(len(matrix), min(1000, len(matrix)),
                                                       replace=False)]
    names = list(model.builder.feature_names_)
    if model.imputer is not None:
        names += [f"missing: {names[i]}" for i in model.imputer.indicator_.features_]
    if model.name == "LogisticRegression":
        values = (sample - sample.mean(axis=0)) * model.estimator.coef_[0]
    elif model.name == "CatBoost":
        values = model.estimator.get_feature_importance(
            catboost.Pool(sample), type="ShapValues")[:, :-1]
    else:
        import shap

        values = np.asarray(shap.TreeExplainer(model.estimator).shap_values(sample))
        if values.ndim == 3:
            values = values[:, :, 1]
    mean = np.abs(values).mean(axis=0)
    return {names[i]: float(mean[i]) for i in np.argsort(-mean)}


def main(stage: str) -> None:
    if stage == "freeze":
        if (HERE / "freeze.json").exists() or MODELS.exists():
            raise SystemExit("already frozen or models exist")
        unknown = [c for c in FEATURE_SETS["core_trend_sector"] if c not in DICTIONARY]
        assert not unknown
        write_new(HERE / "freeze.json", {
            "frozen_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "versions": versions(),
            "sha256": {p.relative_to(ROOT).as_posix(): sha(p) for p in
                       [*(HERE / n for n in FROZEN), DATA / "model-dataset.parquet",
                        DATA / "future-cohort.parquet", DATA / "label-register-v2.csv"]},
        })
        print((HERE / "freeze.json").read_text())
        return
    check_frozen()
    {"search": search, "evaluate": evaluate, "finalize": finalize}[stage]()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
