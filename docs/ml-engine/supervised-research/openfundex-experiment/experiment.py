"""OpenFundex controlled research experiment, exactly as in protocol-frozen.md.

Run from the repository root with the project .venv:

    python -B <this folder>/experiment.py dry-run   # shuffled labels, temporary output, no result
    python -B <this folder>/experiment.py freeze    # record hashes before any training
    python -B <this folder>/experiment.py select    # train and validation only
    python -B <this folder>/experiment.py test      # score the test years once

The application never imports this file. Existing outputs are never overwritten.
"""

from __future__ import annotations

import hashlib
import json
import platform
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import catboost
import joblib
import numpy as np
import pandas as pd
import sklearn
from catboost import CatBoostClassifier
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
AUDIT = HERE.parent / "deeper-audit"
sys.path.insert(0, str(AUDIT))
from audit_openfundex import CUTS, RAW, build, group_of  # noqa: E402

OUT = ROOT / "data" / "processed" / "supervised" / "openfundex"
MODELS = ROOT / "data" / "models" / "supervised" / "openfundex"
SEED = 42
BOOTSTRAPS = 2000
ALERT_RATES = (0.05, 0.10)  # share of ALL rows alerted, fixed on validation
CANDIDATES = ("HGB", "CatBoost")
BASELINES = ("size_only", "warning_signs", "logistic")
FITTED = ("logistic", *CANDIDATES)
FEATURES = (
    "size", "profitability", "operating_profitability", "liquidity", "working_capital", "cash",
    "equity", "current_liabilities", "accumulated_earnings", "turnover", "margin", "cash_flow",
    "receivables", "payables",
)
FROZEN_FILES = (
    HERE / "protocol-frozen.md", HERE / "experiment.py", AUDIT / "audit_openfundex.py",
    AUDIT / "sec-verification-all.csv", AUDIT / "audit-results.json",
    AUDIT / "training-protocol-draft-2.md",
)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_new(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=1)


# ------------------------------------------------------------------------------------ data
def ratio(num: pd.Series, den: pd.Series) -> pd.Series:
    return num / den.where(den > 0)


def features(x: pd.DataFrame) -> pd.DataFrame:
    ta = x.total_assets
    return pd.DataFrame({
        "size": np.log(ta),
        "profitability": ratio(x.net_income, ta),
        "operating_profitability": ratio(x.operating_income, ta),
        "liquidity": ratio(x.current_assets, x.current_liabilities),
        "working_capital": ratio(x.current_assets - x.current_liabilities, ta),
        "cash": ratio(x.cash_and_equivalents, ta),
        "equity": ratio(x.stockholders_equity, ta),
        "current_liabilities": ratio(x.current_liabilities, ta),
        "accumulated_earnings": ratio(x.retained_earnings, ta),
        "turnover": ratio(x.revenue, ta),
        "margin": ratio(x.net_income, x.revenue),
        "cash_flow": ratio(x.operating_cash_flow, ta),
        "receivables": ratio(x.accounts_receivable, ta),
        "payables": ratio(x.accounts_payable, ta),
    }, index=x.index)[list(FEATURES)]


def warning_signs(x: pd.DataFrame) -> pd.Series:
    """A missing sign counts as absent."""
    return ((x.net_income < 0).astype(int) + (x.stockholders_equity < 0).astype(int)
            + (x.current_liabilities > x.current_assets).astype(int)
            + (x.operating_cash_flow < 0).astype(int))


def load(shuffle: bool = False) -> pd.DataFrame:
    expected = json.loads((AUDIT / "audit-results.json").read_text())["files_sha256"]
    for part, digest in expected.items():
        if sha(RAW / f"{part}.parquet") != digest:
            raise SystemExit(f"{part}.parquet differs from the audited file")
    x = build()[1]
    verdicts = pd.read_csv(AUDIT / "sec-verification-all.csv")
    x = x[~x.cik.isin(verdicts.cik[verdicts.verdict != "confirmed"])].reset_index(drop=True)
    if (len(x), x.cik.nunique(), int(x.y.sum())) != (50950, 8581, 331):
        raise SystemExit("subset differs from the protocol")
    if shuffle:
        x["y"] = np.random.default_rng(0).permutation(x.y.to_numpy())
    return x


def window(x: pd.DataFrame, name: str, grouped: bool = False) -> pd.DataFrame:
    lo, hi = CUTS["B"][("train", "validation", "test").index(name)]
    g = x[x.filing_date.between(lo, hi)]
    return g[g.group == name] if grouped else g


# ------------------------------------------------------------------------------------ models
def new_model(name: str) -> Any:
    if name == "HGB":
        return HistGradientBoostingClassifier(random_state=SEED)
    if name == "CatBoost":
        return CatBoostClassifier(random_seed=SEED, thread_count=4, verbose=False,
                                  allow_writing_files=False)
    return Pipeline([
        ("impute", SimpleImputer(strategy="median", keep_empty_features=True)),
        ("scale", StandardScaler()),
        ("clf", LogisticRegression(max_iter=5000, class_weight="balanced", random_state=SEED)),
    ])


def clip(f: pd.DataFrame, bounds: dict[str, list[float]]) -> np.ndarray:
    out = f.copy()
    for column, (lo, hi) in bounds.items():
        out[column] = out[column].clip(lo, hi)
    return out.to_numpy(dtype="float64")


def raw_score(name: str, bundle: dict[str, Any], x: pd.DataFrame) -> np.ndarray:
    if name == "size_only":
        return -np.log(x.total_assets.to_numpy(dtype="float64"))
    if name == "warning_signs":
        return warning_signs(x).to_numpy(dtype="float64")
    matrix = clip(features(x), bundle["bounds"])
    return bundle["models"][name].predict_proba(matrix)[:, 1]


def link(name: str, score: np.ndarray) -> np.ndarray:
    if name in FITTED:
        p = np.clip(score, 1e-6, 1 - 1e-6)
        score = np.log(p / (1 - p))
    return score.reshape(-1, 1)


def threshold_for(score: np.ndarray, rate: float) -> float:
    """Smallest observed score whose alert share (score >= it) does not exceed ``rate``."""
    values, counts = np.unique(score, return_counts=True)
    share = counts[::-1].cumsum()[::-1] / len(score)
    allowed = values[share <= rate]
    return float(allowed.min()) if len(allowed) else float(values.max() + 1)


def fit(train: pd.DataFrame, validation: pd.DataFrame) -> tuple[dict[str, Any], dict[str, Any]]:
    f = features(train)
    bounds = {c: [float(f[c].quantile(0.01)), float(f[c].quantile(0.99))]
              for c in FEATURES if c != "size"}
    bundle: dict[str, Any] = {"bounds": bounds, "models": {}, "calibrators": {},
                              "thresholds": {}, "fit_seconds": {}}
    matrix, y = clip(f, bounds), train.y.to_numpy().astype(int)
    for name in FITTED:
        start = time.perf_counter()
        bundle["models"][name] = new_model(name).fit(matrix, y)
        bundle["fit_seconds"][name] = time.perf_counter() - start
    summary = {}
    vy = validation.y.to_numpy().astype(int)
    for name in (*BASELINES, *CANDIDATES):
        s = raw_score(name, bundle, validation)
        bundle["calibrators"][name] = LogisticRegression(C=1e6, max_iter=5000).fit(
            link(name, s), vy)
        bundle["thresholds"][name] = {str(r): threshold_for(s, r) for r in ALERT_RATES}
        summary[name] = {
            "validation_average_precision": float(average_precision_score(vy, s)),
            "thresholds": bundle["thresholds"][name],
            "validation_alert_rate": {k: float((s >= t).mean())
                                      for k, t in bundle["thresholds"][name].items()},
        }
    gap = (summary["CatBoost"]["validation_average_precision"]
           - summary["HGB"]["validation_average_precision"])
    bundle["chosen"] = "CatBoost" if gap >= 0.02 else "HGB"
    return bundle, summary


# ------------------------------------------------------------------------------------ metrics
def point(y: np.ndarray, alert: np.ndarray, w: np.ndarray) -> dict[str, float]:
    tp, fp = float(w[alert & y].sum()), float(w[alert & ~y].sum())
    fn, tn = float(w[~alert & y].sum()), float(w[~alert & ~y].sum())
    return {
        "precision": tp / (tp + fp) if tp + fp else 0.0,
        "recall": tp / (tp + fn) if tp + fn else 0.0,
        "false_positive_rate": fp / (fp + tn) if fp + tn else 0.0,
        "specificity": tn / (fp + tn) if fp + tn else 0.0,
        "alert_rate": (tp + fp) / (tp + fp + fn + tn),
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
    }


def company_weights(cik: np.ndarray, n: int) -> list[np.ndarray]:
    ids, index = np.unique(cik, return_inverse=True)
    rng = np.random.default_rng(SEED)
    return [np.bincount(rng.integers(0, len(ids), len(ids)), minlength=len(ids))[index]
            .astype("float64") for _ in range(n)]


def interval(values: list[float]) -> list[float]:
    return [float(np.percentile(values, 2.5)), float(np.percentile(values, 97.5))]


def evaluate(bundle: dict[str, Any], x: pd.DataFrame, bootstraps: int) -> dict[str, Any]:
    y = x.y.to_numpy().astype(bool)
    weights = company_weights(x.cik.to_numpy(), bootstraps)
    out: dict[str, Any] = {"rows": len(x), "companies": int(x.cik.nunique()),
                           "positives": int(y.sum()), "no_skill_average_precision": float(y.mean()),
                           "models": {}}
    ap_draws: dict[str, list[float]] = {}
    one = np.ones(len(y))
    for name in (*BASELINES, *CANDIDATES):
        start = time.perf_counter()
        s = raw_score(name, bundle, x)
        seconds = time.perf_counter() - start
        p = bundle["calibrators"][name].predict_proba(link(name, s))[:, 1]
        ap_draws[name] = [average_precision_score(y, s, sample_weight=w) for w in weights]
        roc = [roc_auc_score(y, s, sample_weight=w) for w in weights]
        brier = [float(np.average((p - y) ** 2, weights=w)) for w in weights]
        at = {}
        for key, t in bundle["thresholds"][name].items():
            alert = s >= t
            draws = [point(y, alert, w) for w in weights]
            value = point(y, alert, one)
            at[key] = value | {
                "alerts_per_bankruptcy_found": (value["tp"] + value["fp"]) / value["tp"]
                if value["tp"] else None,
                "ci95": {m: interval([d[m] for d in draws]) for m in
                         ("precision", "recall", "false_positive_rate", "specificity",
                          "alert_rate")},
            }
        edges = np.unique(np.quantile(p, np.linspace(0, 1, 11)))
        index = np.clip(np.searchsorted(edges, p, side="right") - 1, 0, max(len(edges) - 2, 0))
        table = [{"rows": int((index == b).sum()), "mean_predicted": float(p[index == b].mean()),
                  "observed_rate": float(y[index == b].mean()),
                  "positives": int(y[index == b].sum())} for b in np.unique(index)]
        out["models"][name] = {
            "average_precision": float(average_precision_score(y, s)),
            "average_precision_ci95": interval(ap_draws[name]),
            "roc_auc": float(roc_auc_score(y, s)), "roc_auc_ci95": interval(roc),
            "brier": float(np.mean((p - y) ** 2)), "brier_ci95": interval(brier),
            "brier_of_constant_validation_free_base_rate": float(np.mean((y.mean() - y) ** 2)),
            "expected_calibration_error": float(sum(
                r["rows"] * abs(r["mean_predicted"] - r["observed_rate"]) for r in table) / len(y)),
            "mean_predicted": float(p.mean()), "calibration_table": table,
            "at_alert_rate": at, "predict_seconds": seconds,
        }
    out["average_precision_difference"] = {
        f"{c}_minus_{b}": {
            "difference": out["models"][c]["average_precision"]
            - out["models"][b]["average_precision"],
            "ci95": interval([i - j for i, j in zip(ap_draws[c], ap_draws[b], strict=True)]),
        } for c in CANDIDATES for b in BASELINES
    }
    return out


def groups(bundle: dict[str, Any], x: pd.DataFrame, train: pd.DataFrame) -> dict[str, Any]:
    """Breakdowns for the chosen model at the 5% alert-rate threshold, and every model's AP."""
    chosen = bundle["chosen"]
    s = raw_score(chosen, bundle, x)
    alert = s >= bundle["thresholds"][chosen]["0.05"]
    y = x.y.to_numpy().astype(bool)
    signs = warning_signs(x).to_numpy()
    cuts = np.quantile(train.total_assets, [0.2, 0.4, 0.6, 0.8])
    keys = {
        "sector": pd.cut(x.sic, [0, 999, 1499, 1799, 3999, 4999, 5199, 5999, 8999, 9999],
                         labels=["agriculture", "mining and oil", "construction", "manufacturing",
                                 "transport and utilities", "wholesale", "retail", "services",
                                 "other"]).astype(str).to_numpy(),
        "filing_year": x.filing_date.dt.year.to_numpy(),
        "size_quintile_of_train": np.searchsorted(cuts, x.total_assets.to_numpy()) + 1,
        "warning_signs": signs,
        "zero_or_two_plus_signs": np.where(signs == 0, "zero", np.where(signs >= 2, "two+", "one")),
    }
    out: dict[str, Any] = {}
    for title, key in keys.items():
        out[title] = {}
        for value in np.unique(key):
            m = key == value
            v = point(y[m], alert[m], np.ones(int(m.sum())))
            entry: dict[str, Any] = {"rows": int(m.sum()), "positives": int(y[m].sum()),
                                     "alerts": int(alert[m].sum()),
                                     "false_positive_rate": v["false_positive_rate"]}
            if y[m].sum() >= 20:
                entry |= {"recall": v["recall"], "precision": v["precision"],
                          "average_precision": float(average_precision_score(y[m], s[m]))}
            out[title][str(value)] = entry
    unseen = x[~x.cik.isin(set(train.cik))]
    out["companies_unseen_in_train"] = {
        "rows": len(unseen), "positives": int(unseen.y.sum()),
        "average_precision": {
            n: float(average_precision_score(unseen.y.astype(int), raw_score(n, bundle, unseen)))
            for n in (*BASELINES, *CANDIDATES)},
    }
    return out


def permutation(bundle: dict[str, Any], x: pd.DataFrame, repeats: int) -> dict[str, float]:
    name = bundle["chosen"]
    model = bundle["models"][name]
    matrix, y = clip(features(x), bundle["bounds"]), x.y.to_numpy().astype(int)
    base = average_precision_score(y, model.predict_proba(matrix)[:, 1])
    rng = np.random.default_rng(SEED)
    drops = {}
    for i, column in enumerate(FEATURES):
        values = []
        for _ in range(repeats):
            shuffled = matrix.copy()
            shuffled[:, i] = rng.permutation(shuffled[:, i])
            values.append(base - average_precision_score(y, model.predict_proba(shuffled)[:, 1]))
        drops[column] = float(np.mean(values))
    return dict(sorted(drops.items(), key=lambda kv: -kv[1]))


def ablations(bundle: dict[str, Any], train: pd.DataFrame, test: pd.DataFrame,
              top: list[str]) -> dict[str, Any]:
    """Refit the chosen model type on train: missing-value flags only, and without each of the
    three features that mattered most on VALIDATION."""
    name = bundle["chosen"]
    y, ty = train.y.to_numpy().astype(int), test.y.to_numpy().astype(int)

    def scored(a: np.ndarray, b: np.ndarray) -> dict[str, float]:
        p = new_model(name).fit(a, y).predict_proba(b)[:, 1]
        return {"roc_auc": float(roc_auc_score(ty, p)),
                "average_precision": float(average_precision_score(ty, p))}

    flags = [features(g).isna().to_numpy(dtype="float64") for g in (train, test)]
    full = [clip(features(g), bundle["bounds"]) for g in (train, test)]
    out: dict[str, Any] = {"missing_flags_only": scored(*flags), "without": {}}
    for column in top:
        keep = [i for i, c in enumerate(FEATURES) if c != column]
        out["without"][column] = scored(full[0][:, keep], full[1][:, keep])
    return out


def criteria(result: dict[str, Any]) -> dict[str, Any]:
    chosen = result["chosen"]
    test = result["test"]
    differences = {b: test["average_precision_difference"][f"{chosen}_minus_{b}"]
                   for b in BASELINES}
    recall = test["models"][chosen]["at_alert_rate"]["0.05"]["recall"]
    flags = result["ablations"]["missing_flags_only"]["roc_auc"]
    unseen = result["groups"]["companies_unseen_in_train"]["average_precision"]
    return {
        "1_beats_every_baseline_with_interval_above_zero": {
            "passed": all(d["ci95"][0] > 0 for d in differences.values()), "values": differences},
        "2_recall_at_5pct_alert_rate_threshold_at_least_0.40": {
            "passed": recall >= 0.40, "value": recall},
        "3_missing_flags_only_roc_auc_below_0.60": {"passed": flags < 0.60, "value": flags},
        "4_unseen_companies_ap_not_below_any_baseline": {
            "passed": all(unseen[chosen] >= unseen[b] for b in BASELINES), "values": unseen},
    }


# ------------------------------------------------------------------------------------ stages
def run_test(bundle: dict[str, Any], x: pd.DataFrame, bootstraps: int) -> dict[str, Any]:
    train, validation, test = (window(x, n) for n in ("train", "validation", "test"))
    validation_importance = permutation(bundle, validation, 5)
    result: dict[str, Any] = {
        "chosen": bundle["chosen"],
        "test": evaluate(bundle, test, bootstraps),
        "groups": groups(bundle, test, train),
        "permutation_importance": {"validation": validation_importance,
                                   "test": permutation(bundle, test, 5)},
        "ablations": ablations(bundle, train, test, list(validation_importance)[:3]),
    }
    result["criteria"] = criteria(result)
    # secondary diagnostic only: companies kept apart; not part of any criterion
    parts = [window(x, n, grouped=True) for n in ("train", "validation", "test")]
    grouped, summary = fit(parts[0], parts[1])
    result["company_separated_diagnostic"] = {
        "chosen_there": grouped["chosen"], "validation": summary,
        "counts": [{"rows": len(g), "positives": int(g.y.sum())} for g in parts],
        "test": evaluate(grouped, parts[2], bootstraps),
    }
    return result


def check_frozen() -> None:
    record = json.loads((HERE / "freeze.json").read_text())
    for name, digest in record["sha256"].items():
        if sha(ROOT / name) != digest:
            raise SystemExit(f"{name} changed after the freeze")


def versions() -> dict[str, str]:
    return {"python": platform.python_version(), "scikit-learn": sklearn.__version__,
            "numpy": np.__version__, "pandas": pd.__version__, "catboost": catboost.__version__}


def main(stage: str) -> None:
    if stage == "dry-run":
        x = load(shuffle=True)
        assert all(x.group == x.cik.map(group_of))
        bundle, _ = fit(window(x, "train"), window(x, "validation"))
        result = run_test(bundle, x, 20)
        path = Path(tempfile.mkdtemp()) / "dry.json"
        write_new(path, result)
        print("dry run completed on shuffled labels; output discarded:", path)
    elif stage == "freeze":
        if OUT.exists() or MODELS.exists():
            raise SystemExit("outputs already exist")
        write_new(HERE / "freeze.json", {
            "frozen_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "versions": versions(),
            "sha256": {p.relative_to(ROOT).as_posix(): sha(p) for p in FROZEN_FILES},
        })
        print((HERE / "freeze.json").read_text())
    elif stage == "select":
        check_frozen()
        if (OUT / "selection.json").exists() or (MODELS / "bundle.joblib").exists():
            raise SystemExit("selection exists; not overwritten")
        x = load()
        train, validation = window(x, "train"), window(x, "validation")
        del x  # the test years are not touched in this stage
        bundle, summary = fit(train, validation)
        MODELS.mkdir(parents=True, exist_ok=True)
        joblib.dump(bundle, MODELS / "bundle.joblib")
        digest = sha(MODELS / "bundle.joblib")
        raw = json.loads((AUDIT / "audit-results.json").read_text())["files_sha256"]
        for name in FITTED:
            joblib.dump(bundle["models"][name], MODELS / f"{name}.joblib")
            write_new(MODELS / f"{name}.json", {
                "model": name, "dataset": "openfundex", "dataset_sha256": raw,
                "feature_names": list(FEATURES), "model_sha256": sha(MODELS / f"{name}.joblib"),
                "versions": versions(), "research_only": True,
            })
        write_new(OUT / "selection.json", {
            "written_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "chosen": bundle["chosen"], "bundle_sha256": digest, "models": summary,
            "fit_seconds": bundle["fit_seconds"], "clip_bounds": bundle["bounds"],
            "counts": {"train": [len(train), int(train.y.sum())],
                       "validation": [len(validation), int(validation.y.sum())]},
        })
        print((OUT / "selection.json").read_text())
    elif stage == "test":
        check_frozen()
        if (OUT / "test-results.json").exists():
            raise SystemExit("the test years were already scored")
        selection = json.loads((OUT / "selection.json").read_text())
        if sha(MODELS / "bundle.joblib") != selection["bundle_sha256"]:
            raise SystemExit("models changed after selection")
        bundle = joblib.load(MODELS / "bundle.joblib")
        result = run_test(bundle, load(), BOOTSTRAPS)
        result["scored_at_utc"] = datetime.now(UTC).isoformat(timespec="seconds")
        result["selection_sha256"] = sha(OUT / "selection.json")
        write_new(OUT / "test-results.json", result)
        print("written", OUT / "test-results.json")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
