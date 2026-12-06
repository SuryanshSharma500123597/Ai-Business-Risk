"""The independent test of the reserved reports. It cannot run before 1 June 2027.

    python -B <this folder>/evaluate_future.py register     # once: fingerprint the saved items
    python -B <this folder>/evaluate_future.py verify       # any time; uses no outcomes
    python -B <this folder>/evaluate_future.py selftest     # random fake labels, nothing is kept
    python -B <this folder>/evaluate_future.py evaluate LABELS.csv     # once, from 2027-06-01

Criteria are those of ../supervised-research/final-model/future-test-plan.md, unchanged; the
application-compatible CatBoost is judged by the same four, as fixed in its report.

LABELS.csv is prepared in 2027 without looking at any prediction, with columns
``cik, petition_date, claim_class, evidence``. claim_class is accepted, unknown, competing,
not_an_event or none_found. **Every cohort company needs at least one row**: a company nobody
checked is not treated as healthy.
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
RESEARCH = HERE.parent / "supervised-research"
for folder in (RESEARCH / "final-model", RESEARCH / "application-compatible"):
    sys.path.insert(0, str(folder))
SUPERVISED = ROOT / "data" / "processed" / "supervised"
MODEL_ROOT = ROOT / "data" / "models" / "supervised"
OUT = SUPERVISED / "final-completion-v1"
NOT_BEFORE = date(2027, 6, 1)
HORIZON = pd.Timedelta(days=365)
COHORT = (pd.Timestamp("2025-04-01"), pd.Timestamp("2026-03-31"))
BOOTSTRAPS = 2000
CLASSES = ("accepted", "unknown", "competing", "not_an_event", "none_found")
APP_MODELS = ("CatBoost", "HGB", "RandomForest", "LogisticRegression")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def registered_files() -> list[Path]:
    files = [
        SUPERVISED / "final-v1" / "future-cohort.parquet",
        SUPERVISED / "final-v1" / "future-cohort-predictions.csv",
        SUPERVISED / "application-compatible-v1" / "future-cohort.parquet",
        SUPERVISED / "application-compatible-v1" / "future-cohort-predictions.csv",
        MODEL_ROOT / "final-v1" / "model.joblib",
        *(MODEL_ROOT / "application-compatible-v1" / f"{n}.joblib" for n in APP_MODELS),
        RESEARCH / "final-model" / "future-test-plan.md",
        RESEARCH / "application-compatible" / "README.md",
    ]
    second = (OUT / "currency-size-cohort-predictions.csv",
              MODEL_ROOT / "currency-size-v1" / "CatBoost.joblib")
    return files + [p for p in second if p.exists()]


def check_registration() -> None:
    record = json.loads((HERE / "preregistration.json").read_text(encoding="utf-8"))
    for name, digest in record["sha256"].items():
        if sha(ROOT / name) != digest:
            raise SystemExit(f"{name} changed after pre-registration")


def match_outcomes(rows: pd.DataFrame, claims: pd.DataFrame) -> pd.Series:
    """positive / negative / excluded_*, by the rules of the label register."""
    by: dict[str, dict[int, list[pd.Timestamp]]] = {}
    for name in ("accepted", "unknown", "competing"):
        part = claims[(claims.claim_class == name) & claims.petition_date.notna()]
        by[name] = {int(c): sorted(g) for c, g in part.groupby("cik").petition_date}
    undated = set(claims.cik[(claims.claim_class == "unknown") & claims.petition_date.isna()])
    out = []
    for cik, filed in zip(rows.cik, rows.filing_date, strict=True):
        end = filed + HORIZON
        accepted = by["accepted"].get(cik, [])
        first = accepted[0] if accepted else None
        unknown, competing = by["unknown"].get(cik, []), by["competing"].get(cik, [])
        if first is not None and first <= filed:
            out.append("excluded_post_petition")
        elif any(d <= filed for d in competing):
            out.append("excluded_post_distress")
        elif cik in undated or any(d <= filed for d in unknown):
            out.append("excluded_unknown_history")
        elif first is not None and first <= end:
            out.append("positive")
        elif any(filed < d <= end for d in unknown):
            out.append("excluded_unknown_window")
        elif any(filed < d <= end for d in competing):
            out.append("excluded_competing_window")
        else:
            out.append("negative")
    return pd.Series(out, index=rows.index)


def verify() -> dict[str, Any]:
    """Completeness and reproducibility. Reads no outcome."""
    check_registration()
    full = pd.read_parquet(SUPERVISED / "final-v1" / "future-cohort.parquet")
    app = pd.read_parquet(SUPERVISED / "application-compatible-v1" / "future-cohort.parquet")
    saved = {
        "full": pd.read_csv(SUPERVISED / "final-v1" / "future-cohort-predictions.csv"),
        "app": pd.read_csv(
            SUPERVISED / "application-compatible-v1" / "future-cohort-predictions.csv"),
    }
    assert full.adsh.is_unique and app.adsh.is_unique
    assert (full.adsh.to_numpy() == app.adsh.to_numpy()).all()
    for table in saved.values():
        assert (table.adsh.to_numpy() == full.adsh.to_numpy()).all()
        assert (table.cik.to_numpy() == full.cik.to_numpy()).all()
        assert (pd.to_datetime(table.filing_date).to_numpy() == full.filing_date.to_numpy()).all()
        probabilities = table[[c for c in table if c.startswith("probability")]]
        assert probabilities.notna().all().all()
        assert ((probabilities >= 0) & (probabilities <= 1)).all().all()
    assert full.filing_date.between(*COHORT).all()
    forbidden = {"y", "y_strict", "label_status", "petition_used", "bankruptcy_date",
                 "is_bankrupt"}
    for table in (full, app, *saved.values()):
        assert not forbidden & set(table.columns)

    model = joblib.load(MODEL_ROOT / "final-v1" / "model.joblib")
    assert np.allclose(model.predict(full).probability, saved["full"].probability, atol=1e-12)
    for name in APP_MODELS:
        model = joblib.load(MODEL_ROOT / "application-compatible-v1" / f"{name}.joblib")
        assert np.allclose(model.predict(app).probability,
                           saved["app"][f"probability_{name}"], atol=1e-12)

    development = pd.read_parquet(SUPERVISED / "final-v1" / "model-dataset.parquet")
    register = pd.read_csv(SUPERVISED / "final-v1" / "label-register-v2.csv",
                           parse_dates=["petition_date"])
    matched = match_outcomes(development, register)
    differing = int((matched != development.label_status).sum())
    assert differing == 0, f"label matching differs on {differing} development rows"

    today = date.today()
    return {
        "checked_on": str(today),
        "reports": len(full), "companies": int(full.cik.nunique()),
        "companies_with_more_than_one_report": int((full.cik.value_counts() > 1).sum()),
        "filing_dates": [str(full.filing_date.min().date()), str(full.filing_date.max().date())],
        "last_outcome_window_closes": str((full.filing_date.max() + HORIZON).date()),
        "predictions_complete_and_reproduced": True,
        "outcome_columns_present": False,
        "label_matching_reproduces_development_labels": True,
        "status": "PENDING: outcomes not mature" if today < NOT_BEFORE else "ready to evaluate",
    }


def engine_scores(cohort: pd.DataFrame) -> np.ndarray:
    sys.path.insert(0, str(ROOT))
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
    values = []
    for row in cohort.to_dict("records"):
        period = {k: None if pd.isna(row[v]) else float(row[v]) for k, v in fields.items()}
        period |= {"period_end": str(row["period_end_date"].date()), "frequency": "annual"}
        report = engine.evaluate_company({"profile": {"name": "x"}, "periods": [period]})
        values.append(report.composite.score)
    out = pd.Series(values, dtype="float64")
    return out.fillna(out.median()).to_numpy()


def weights_for(cik: np.ndarray, n: int) -> list[np.ndarray]:
    ids, index = np.unique(cik, return_inverse=True)
    rng = np.random.default_rng(42)
    return [np.bincount(rng.integers(0, len(ids), len(ids)), minlength=len(ids))[index]
            .astype("float64") for _ in range(n)]


def judge(y: np.ndarray, cik: np.ndarray, probability: np.ndarray, alert: np.ndarray,
          baselines: dict[str, np.ndarray], bootstraps: int) -> dict[str, Any]:
    weights = weights_for(cik, bootstraps)
    mine = np.array([average_precision_score(y, probability, sample_weight=w) for w in weights])
    differences = {}
    for name, score in baselines.items():
        other = np.array([average_precision_score(y, score, sample_weight=w) for w in weights])
        differences[name] = {
            "difference": float(average_precision_score(y, probability)
                                - average_precision_score(y, score)),
            "ci95": [float(np.percentile(mine - other, q)) for q in (2.5, 97.5)]}
    tp, fp = int((alert & y).sum()), int((alert & ~y).sum())
    fn, tn = int((~alert & y).sum()), int((~alert & ~y).sum())
    brier, constant = float(np.mean((probability - y) ** 2)), float(np.mean((y.mean() - y) ** 2))
    companies = int(len(np.unique(cik[y])))
    metrics = {
        "pr_auc": float(average_precision_score(y, probability)),
        "roc_auc": float(roc_auc_score(y, probability)), "brier": brier,
        "brier_of_constant": constant, "recall": tp / (tp + fn), "alert_rate": float(alert.mean()),
        "precision": tp / (tp + fp) if tp + fp else 0.0,
        "false_positive_rate": fp / (fp + tn), "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "bankrupt_companies": companies, "pr_auc_differences": differences,
    }
    passed = {
        "1_beats_warning_signs_and_risk_score": all(d["ci95"][0] > 0
                                                    for d in differences.values()),
        "2_recall_0.40_with_alert_rate_at_most_0.10":
            metrics["recall"] >= 0.40 and metrics["alert_rate"] <= 0.10,
        "3_brier_below_constant": brier < constant,
        "4_at_least_20_bankruptcies": companies >= 20,
    }
    verdict = ("inconclusive" if not passed["4_at_least_20_bankruptcies"]
               else "passed" if all(passed.values()) else "failed")
    return metrics | {"criteria": passed, "verdict": verdict}


def score_cohort(claims: pd.DataFrame, bootstraps: int) -> dict[str, Any]:
    full = pd.read_parquet(SUPERVISED / "final-v1" / "future-cohort.parquet")
    predictions = pd.read_csv(SUPERVISED / "final-v1" / "future-cohort-predictions.csv")
    app = pd.read_csv(SUPERVISED / "application-compatible-v1" / "future-cohort-predictions.csv")
    if not set(claims.claim_class) <= set(CLASSES):
        raise SystemExit(f"claim_class must be one of {CLASSES}")
    unchecked = set(full.cik) - set(claims.cik)
    if unchecked:
        raise SystemExit(f"{len(unchecked)} cohort companies have no row: they were not checked")
    status = match_outcomes(full, claims)
    keep = status.isin(["positive", "negative"]).to_numpy()
    y = (status[keep] == "positive").to_numpy()
    cik = full.cik[keep].to_numpy()
    baselines = {"warning_signs": predictions.score_warning_signs.to_numpy()[keep],
                 "risk_score": engine_scores(full)[keep]}
    candidates = {
        "full CatBoost": (predictions.probability, predictions.alert),
        **{f"app {n}": (app[f"probability_{n}"], app[f"alert_{n}"]) for n in APP_MODELS},
    }
    second = OUT / "currency-size-cohort-predictions.csv"
    if second.exists():
        table = pd.read_csv(second)
        candidates["app CatBoost with USD size"] = (table.probability, table.alert)
    results = {}
    for name, (p, alert) in candidates.items():
        entry = judge(y, cik, p.to_numpy()[keep], alert.to_numpy()[keep].astype(bool),
                      baselines, bootstraps)
        if name not in ("full CatBoost", "app CatBoost"):
            entry["verdict"] = "reported only (not a pre-registered candidate)"
        results[name] = entry
    return {"rows": int(keep.sum()), "excluded": {
        str(k): int(v) for k, v in status[~keep].value_counts().items()}, "models": results}


def main(argv: list[str]) -> None:
    stage = argv[0] if argv else ""
    if stage == "register":
        out = HERE / "preregistration.json"
        with out.open("x", encoding="utf-8") as handle:
            json.dump({"registered_on": str(date.today()), "evaluate_not_before": str(NOT_BEFORE),
                       "sha256": {p.relative_to(ROOT).as_posix(): sha(p)
                                  for p in registered_files()}}, handle, indent=1)
        print("registered", out)
    elif stage == "verify":
        print(json.dumps(verify(), indent=1))
    elif stage == "selftest":
        cohort = pd.read_parquet(SUPERVISED / "final-v1" / "future-cohort.parquet")
        ciks = np.unique(cohort.cik)
        rng = np.random.default_rng(0)
        fake = rng.choice(ciks, 80, replace=False)
        claims = pd.DataFrame({"cik": ciks, "petition_date": pd.NaT, "claim_class": "none_found"})
        claims.loc[claims.cik.isin(fake), "claim_class"] = "accepted"
        dates = cohort.groupby("cik").filing_date.max() + pd.Timedelta(days=100)
        claims["petition_date"] = claims.cik.map(dates).where(claims.cik.isin(fake))
        result = score_cohort(claims, 50)
        print("SELF-TEST ON RANDOM FAKE LABELS - NOT A RESULT; nothing is saved")
        print({k: v["verdict"] for k, v in result["models"].items()}, result["rows"])
    elif stage == "evaluate":
        if date.today() < NOT_BEFORE:
            raise SystemExit(f"outcomes are not mature: not before {NOT_BEFORE}")
        out = OUT / "future-evaluation-result.json"
        if out.exists():
            raise SystemExit("the test has already been run once")
        check_registration()
        claims = pd.read_csv(argv[1], parse_dates=["petition_date"])
        result = score_cohort(claims, BOOTSTRAPS) | {
            "evaluated_on": str(date.today()), "labels_sha256": sha(Path(argv[1]))}
        with out.open("x", encoding="utf-8") as handle:
            json.dump(result, handle, indent=1)
        print(json.dumps({k: v["verdict"] for k, v in result["models"].items()}))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
