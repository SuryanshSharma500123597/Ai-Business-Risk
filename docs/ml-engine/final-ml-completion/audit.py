"""The final diagnostic audit of audit-protocol.md. Re-tunes nothing; writes once.

    python -B <this folder>/audit.py          (project .venv, from the repository root)
    python -B <this folder>/audit.py quick    (fast code check, temporary output)

Reads both earlier experiments, never changes them. The application never imports this.
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import GroupKFold

HERE = Path(__file__).resolve().parent
RESEARCH = HERE.parent / "supervised-research"
for folder in (HERE, RESEARCH / "final-model", RESEARCH / "application-compatible"):
    sys.path.insert(0, str(folder))
import run as R  # noqa: E402
import train as T  # noqa: E402
from app_model import CURRENT, PREVIOUS, SEED, AppModel  # noqa: E402
from build_app_dataset import FIELD_MAP  # noqa: E402
from distress_features import CURRENT as FULL_CURRENT  # noqa: E402
from distress_features import PREVIOUS as FULL_PREVIOUS  # noqa: E402
from distress_model import DistressModel  # noqa: E402
from inputs import FLOWS, per_usd  # noqa: E402

ROOT = T.ROOT
OUT = ROOT / "data" / "processed" / "supervised" / "final-completion-v1"
SIZE_MODELS = ROOT / "data" / "models" / "supervised" / "currency-size-v1"
APP_MODELS = tuple(R.MODEL_ORDER)
SINGLE = ("ocf", "capex", "receivables", "lt_debt", "inventory", "payables",
          "total_liabilities", "interest_expense")
FOUR_OPTIONAL = ("ocf", "capex", "receivables", "lt_debt")
NOT_REQUIRED = (*FOUR_OPTIONAL, "inventory", "payables")
APP_UNAVAILABLE = ("retained_earnings", "property_plant_equipment", "goodwill",
                   "intangible_assets", "shares_outstanding")
DIVISIONS = ([0, 999, 1499, 1799, 3999, 4999, 5199, 5999, 8999, 9999],
             ["agriculture", "mining and oil", "construction", "manufacturing",
              "transport and utilities", "wholesale", "retail", "services", "other"])
QUICK = False


def aligned(path: Path, d: pd.DataFrame) -> pd.DataFrame:
    """Saved out-of-time predictions, indexed like the dataset."""
    p = pd.read_parquet(path)
    index = d.index[d.filing_date.dt.year >= T.SELECTION_YEARS[0]]
    assert len(p) == len(index)
    assert (p.cik.to_numpy() == d.cik[index].to_numpy()).all()
    assert np.array_equal(p.y.fillna(-1).to_numpy(), d.y[index].fillna(-1).to_numpy())
    p.index = index
    return p


class Scored:
    """One model: walk-forward fits for the later blocks plus its saved calibration."""

    def __init__(self, label: str, name: str, full: bool, d: pd.DataFrame,
                 saved: pd.DataFrame, best: dict, thresholds: dict,
                 usd_size: bool = False, score: pd.Series | None = None) -> None:
        self.label, self.name, self.full, self.d = label, name, full, d
        selection = d.modelled & d.filing_date.dt.year.isin(T.SELECTION_YEARS)
        reference = saved[f"score_{name}"] if score is None else score
        self.calibrator = T.calibrator_for(name, reference[selection], d.y[selection])
        self.threshold = (thresholds[name][T.PRIMARY] if score is None else T.threshold_for(
            T.calibrated(name, self.calibrator, reference[selection]).to_numpy(), 0.05))
        self.fits = []
        s = best[name]
        for year in T.LATER_YEARS:
            train, test = T.block_masks(d, year)
            model = (DistressModel(name, s["params"], s["feature_set"]) if full
                     else AppModel(name, s["params"], s["feature_set"], usd_size))
            model.fit(d[train], d.y[train].to_numpy())
            self.fits.append((d.index[test & d.modelled], model))
        self.reference = self.probability(d)
        if score is None:  # refitting must reproduce what was saved
            saved_p = saved.loc[self.reference.index, f"probability_{name}"]
            assert np.allclose(self.reference, saved_p, atol=1e-9), f"{label} not reproduced"

    def probability(self, frame: pd.DataFrame) -> pd.Series:
        parts = [pd.Series(model.raw_score(frame.loc[index]), index=index)
                 for index, model in self.fits]
        return T.calibrated(self.name, self.calibrator, pd.concat(parts))

    def y(self) -> np.ndarray:
        return self.d.y[self.reference.index].to_numpy().astype(bool)


def measure(y: np.ndarray, p: np.ndarray, threshold: float,
            reference: np.ndarray | None = None) -> dict[str, float]:
    alert = p >= threshold
    c = T.confusion(y, alert, np.ones(len(y)))
    out = {
        "pr_auc": float(average_precision_score(y, p)), "roc_auc": float(roc_auc_score(y, p)),
        "brier": float(np.mean((p - y) ** 2)), "mean_probability": float(p.mean()),
        **{k: c[k] for k in ("recall", "precision", "alert_rate", "false_positive_rate",
                             "tp", "fp", "fn")},
    }
    if reference is not None:
        before = reference >= threshold
        out |= {
            "share_of_alerts_lost": float((before & ~alert).sum() / max(before.sum(), 1)),
            "share_of_quiet_rows_newly_alerted": float(
                (~before & alert).sum() / max((~before).sum(), 1)),
            "bankruptcies_no_longer_alerted": int((y & before & ~alert).sum()),
            "median_absolute_probability_change": float(np.median(np.abs(p - reference))),
        }
    return out


def column(concept: str, full: bool) -> str:
    return FIELD_MAP.get(concept, concept) if full else concept


def remove(d: pd.DataFrame, concepts: tuple[str, ...], full: bool,
           rows: np.ndarray | None = None) -> pd.DataFrame:
    """Blank fields (this year and the previous one) on a copy. Fills in nothing."""
    out = d.copy()
    where = slice(None) if rows is None else rows
    for concept in concepts:
        names = ([c for c in out.columns if c.startswith("prev_") and out[c].dtype == "float64"]
                 if concept == "previous_year"
                 else [c for c in (column(concept, full), f"prev_{column(concept, full)}")
                       if c in out.columns])
        out.loc[where, names] = np.nan
    return out


def scenarios(full: bool) -> dict[str, tuple[str, ...]]:
    out = {f"no {c}": (c,) for c in SINGLE}
    out |= {
        "no previous year": ("previous_year",),
        "no cash flow, capex, receivables, long-term debt": FOUR_OPTIONAL,
        "none of the six not-required fields": NOT_REQUIRED,
        "required fields only, no previous year": (*NOT_REQUIRED, "previous_year"),
    }
    if full:
        out["without what the application does not store"] = APP_UNAVAILABLE
    return out


def tolerable(reference: dict[str, float], now: dict[str, float]) -> bool:
    return (now["pr_auc"] >= 0.9 * reference["pr_auc"]
            and reference["recall"] - now["recall"] < 0.05
            and abs(now["alert_rate"] - reference["alert_rate"]) < 0.01
            and now["share_of_alerts_lost"] < 0.10)


def robustness(models: list[Scored]) -> dict[str, Any]:
    out: dict[str, Any] = {"deliberate_removal": {}, "random_removal": {}}
    for m in models:
        y, base = m.y(), m.reference.to_numpy()
        reference = measure(y, base, m.threshold, base)
        table = {"as in the source": reference}
        for title, concepts in scenarios(m.full).items():
            p = m.probability(remove(m.d, concepts, m.full))[m.reference.index].to_numpy()
            table[title] = measure(y, p, m.threshold, base)
            table[title]["tolerable"] = tolerable(reference, table[title])
        out["deliberate_removal"][m.label] = table
        levels = {}
        for share in (0.2, 0.4, 0.6):
            runs = []
            for seed in range(1 if QUICK else 5):
                rng = np.random.default_rng(seed)
                altered = m.d.copy()
                for concept in CURRENT:
                    if concept == "total_assets":
                        continue
                    names = [c for c in (column(concept, m.full),
                                         f"prev_{column(concept, m.full)}")
                             if c in altered.columns]
                    altered.loc[rng.random(len(altered)) < share, names] = np.nan
                p = m.probability(altered)[m.reference.index].to_numpy()
                runs.append(measure(y, p, m.threshold, base))
            levels[str(share)] = {k: float(np.mean([r[k] for r in runs])) for k in runs[0]}
        out["random_removal"][m.label] = levels
        print("robustness", m.label, flush=True)
    return out


def natural_missingness(m: Scored) -> dict[str, Any]:
    """Blanks already in the source: nothing is removed here."""
    x, y = m.d.loc[m.reference.index], m.y()
    p = m.reference.to_numpy()
    present = x[list(CURRENT)].notna().sum(axis=1).to_numpy()

    def group(mask: np.ndarray) -> dict[str, float]:
        alert = p[mask] >= m.threshold
        c = T.confusion(y[mask], alert, np.ones(int(mask.sum())))
        return {"rows": int(mask.sum()), "bankruptcies": int(y[mask].sum()),
                "observed_rate": float(y[mask].mean()), "mean_probability": float(p[mask].mean()),
                "alert_rate": c["alert_rate"], "recall": c["recall"], "precision": c["precision"]}

    out: dict[str, Any] = {"by_inputs_present_of_14": {
        title: group((present >= lo) & (present <= hi))
        for title, lo, hi in (("9 or fewer", 0, 9), ("10-11", 10, 11), ("12-13", 12, 13),
                              ("all 14", 14, 14))}}
    out["by_field"] = {
        c: {"blank": group(x[c].isna().to_numpy()), "present": group(x[c].notna().to_numpy())}
        for c in (*SINGLE, "cash", "revenue")}
    negative = (x.ocf < 0).to_numpy()
    without = m.probability(remove(m.d, ("ocf",), False))[m.reference.index].to_numpy()
    out["removing_cash_flow_by_its_true_sign"] = {
        title: {"rows": int(mask.sum()), "bankruptcies": int(y[mask].sum()),
                "alert_rate_with": float((p[mask] >= m.threshold).mean()),
                "alert_rate_without": float((without[mask] >= m.threshold).mean()),
                "mean_probability_with": float(p[mask].mean()),
                "mean_probability_without": float(without[mask].mean())}
        for title, mask in (("negative cash flow", negative),
                            ("positive cash flow", (x.ocf >= 0).to_numpy()))}
    return out


def engine_robustness(d: pd.DataFrame, saved: pd.DataFrame, thresholds: dict) -> dict[str, Any]:
    """The application's deterministic score and the warning-sign count, same removals."""
    from backend.risk_engine.engine import QuantitativeRiskEngine

    engine = QuantitativeRiskEngine()
    index = d.index[d.modelled & d.filing_date.dt.year.isin(T.LATER_YEARS)]
    if QUICK:
        index = index[::20]
    selection = d.modelled & d.filing_date.dt.year.isin(T.SELECTION_YEARS)
    calibrator = T.calibrator_for("risk_engine", saved.score_risk_engine[selection],
                                  d.y[selection])
    fields = ("revenue", "total_assets", "total_liabilities", "current_assets",
              "current_liabilities", "equity", "cash", "ocf", "receivables", "inventory",
              "payables", "interest_expense", "lt_debt")

    def scores(frame: pd.DataFrame) -> pd.Series:
        values = []
        for row in frame.loc[index].to_dict("records"):
            period = {k: None if pd.isna(row[k]) else float(row[k]) for k in fields}
            period |= {"period_end": str(row["period_end_date"].date()), "frequency": "annual"}
            report = engine.evaluate_company({"profile": {"name": "x"}, "periods": [period]})
            values.append(report.composite.score)
        return pd.Series(values, index=index, dtype="float64")

    y = d.y[index].to_numpy().astype(bool)
    base_score = scores(d).fillna(saved.score_risk_engine.median())
    base = T.calibrated("risk_engine", calibrator, base_score).to_numpy()
    threshold = thresholds["risk_engine"][T.PRIMARY]
    out: dict[str, Any] = {"risk_engine": {"as in the source": measure(y, base, threshold, base)},
                           "warning_signs": {}}
    wanted = ("no ocf", "no cash flow, capex, receivables, long-term debt",
              "none of the six not-required fields")
    for title in wanted:
        s = scores(remove(d, scenarios(False)[title], False)).fillna(base_score.median())
        out["risk_engine"][title] = measure(
            y, T.calibrated("risk_engine", calibrator, s).to_numpy(), threshold, base)
    for title in ("as in the source", *wanted):
        frame = d if title == "as in the source" else remove(d, scenarios(False)[title], False)
        s = R.warning_signs(frame.loc[index])
        out["warning_signs"][title] = {"pr_auc": float(average_precision_score(y, s)),
                                       "roc_auc": float(roc_auc_score(y, s))}
    out["rows"] = len(index)
    return out


# ------------------------------------------------------------------------------- currency
def money_columns(full: bool) -> list[str]:
    current = [c for c in (FULL_CURRENT if full else CURRENT) if c != "shares_outstanding"]
    previous = [c for c in (FULL_PREVIOUS if full else PREVIOUS) if c != "shares_outstanding"]
    return [*current, *(f"prev_{c}" for c in previous)]


def restate(d: pd.DataFrame, factor: np.ndarray, full: bool) -> pd.DataFrame:
    out = d.copy()
    names = money_columns(full)
    out[names] = out[names].to_numpy() * factor[:, None]
    return out


def unit_handling(m: Scored) -> dict[str, Any]:
    """Amounts restated into INR and EUR. Arithmetic only: these are not Indian companies."""
    ends = m.d.period_end_date.dt.date
    y, base = m.y(), m.reference.to_numpy()
    out: dict[str, Any] = {"as reported in USD": measure(y, base, m.threshold, base)}
    for currency in ("INR", "EUR"):
        rate = np.array([per_usd(currency, day) if day.year >= 2009 else np.nan for day in ends])
        latest = per_usd(currency, pd.Timestamp("2026-09-30").date())
        cases = {
            f"{currency} restated back at the statement-date rate": rate / rate,
            f"{currency} fed without conversion": rate,
            f"{currency} converted at the September 2026 rate": rate / latest,
        }
        for title, factor in cases.items():
            p = m.probability(restate(m.d, factor, m.full))[m.reference.index].to_numpy()
            out[title] = measure(y, p, m.threshold, base)
        sample = rate[m.reference.index]
        out[f"{currency} rate range in the test rows"] = [float(np.nanmin(sample)),
                                                          float(np.nanmax(sample)), latest]
    return out


def currency(d: pd.DataFrame, saved: pd.DataFrame, best: dict,
             app_results: dict) -> tuple[dict[str, Any], pd.Series]:
    s = best["CatBoost"]
    with_size = R.fit_scores(d, "CatBoost", s["params"], s["feature_set"], R.YEARS, usd_size=True)
    selection = d.modelled & d.filing_date.dt.year.isin(T.SELECTION_YEARS)
    calibrator = T.calibrator_for("CatBoost", with_size[selection], d.y[selection])
    p_size = pd.Series(np.nan, index=d.index)
    scored = with_size.notna()
    p_size[scored] = T.calibrated("CatBoost", calibrator, with_size[scored])
    p_none = saved.probability_CatBoost
    t_size = T.threshold_for(p_size[selection].to_numpy(), 0.05)
    t_none = app_results["thresholds"]["CatBoost"][T.PRIMARY]
    out: dict[str, Any] = {"periods": {}}
    for title, years in R.PERIODS:
        mask = d.modelled & d.filing_date.dt.year.isin(years)
        y = d.y[mask].to_numpy().astype(bool)
        entry = {}
        for label, p, t in (("without size", p_none, t_none), ("with USD size", p_size, t_size)):
            values = p[mask].to_numpy()
            table, ece = T.reliability(y, values)
            entry[label] = measure(y, values, t) | {"ece": ece,
                                                    "highest_group": table[-1]}
        entry["brier_of_constant"] = float(np.mean((y.mean() - y) ** 2))
        entry["pr_auc_gain"] = R.paired(
            y, T.draws(d.family[mask].to_numpy(), T.BOOTSTRAPS),
            with_size[mask].to_numpy(), saved.score_CatBoost[mask].to_numpy())
        out["periods"][title] = entry
    m = d[d.modelled].reset_index(drop=True)
    folds = list(GroupKFold(n_splits=5, shuffle=True, random_state=SEED).split(
        m, m.y, groups=m.family))
    apart = {}
    for size in (False, True):
        score = np.full(len(m), np.nan)
        for train, test in folds:
            model = AppModel("CatBoost", s["params"], s["feature_set"], size).fit(
                m.iloc[train], m.y.iloc[train].to_numpy())
            score[test] = model.raw_score(m.iloc[test])
        apart[size] = score
    y = m.y.to_numpy().astype(bool)
    if not QUICK:
        assert np.isclose(average_precision_score(y, apart[False]),
                          app_results["companies_apart"]["CatBoost"]["pr_auc"])
    out["companies_apart"] = {
        "without size": {"pr_auc": float(average_precision_score(y, apart[False])),
                         "roc_auc": float(roc_auc_score(y, apart[False]))},
        "with USD size": {"pr_auc": float(average_precision_score(y, apart[True])),
                          "roc_auc": float(roc_auc_score(y, apart[True]))},
        "pr_auc_gain": R.paired(y, T.draws(m.family.to_numpy(), T.BOOTSTRAPS), apart[True],
                                apart[False]),
    }
    later = out["periods"]["later_blocks_2022_2025q1"]["pr_auc_gain"]["ci95"][0]
    out["size_helps_under_the_fixed_rule"] = bool(
        later > 0 and out["companies_apart"]["pr_auc_gain"]["ci95"][0] > 0)
    print("currency", out["size_helps_under_the_fixed_rule"], flush=True)
    return out, with_size


def save_size_candidate(d: pd.DataFrame, with_size: pd.Series, best: dict,
                        folder: Path, data_folder: Path) -> dict[str, Any]:
    """Only when the fixed rule says size helps: a second candidate for the future test."""
    s = best["CatBoost"]
    selection = d.modelled & d.filing_date.dt.year.isin(T.SELECTION_YEARS)
    train = d.modelled & (d.filing_date < T.FINAL_TRAIN_BEFORE)
    model = AppModel("CatBoost", s["params"], s["feature_set"], True).fit(
        d[train], d.y[train].to_numpy())
    model.calibrator = T.calibrator_for("CatBoost", with_size[selection], d.y[selection])
    p = T.calibrated("CatBoost", model.calibrator, with_size[selection]).to_numpy()
    model.thresholds = {str(r): T.threshold_for(p, r) for r in T.LEVELS}
    model.metadata = {
        "model": "CatBoost", "dataset": "openfundex-application-compatible-v1-usd-size",
        "research_only": True, "params": s["params"], "feature_set": s["feature_set"],
        "feature_names": model.features, "amounts": "US dollars",
        "dataset_sha256": T.sha(R.DATA / "model-dataset.parquet"),
        "trained_on_filings_before": str(T.FINAL_TRAIN_BEFORE.date()),
        "training_rows": int(train.sum()), "training_bankruptcies": int(d.y[train].sum()),
        "thresholds": model.thresholds, "primary_alert_level": T.PRIMARY, "seed": SEED,
        "versions": T.versions(),
    }
    folder.mkdir(parents=True)
    path = folder / "CatBoost.joblib"
    joblib.dump(model, path, compress=3)
    T.write_new(folder / "CatBoost.json", model.metadata | {"model_sha256": T.sha(path)})
    future = pd.read_parquet(R.DATA / "future-cohort.parquet")
    scored = future[["cik", "adsh", "filing_date"]].join(model.predict(future))
    out = data_folder / "currency-size-cohort-predictions.csv"
    scored.to_csv(out, index=False)
    return {"model_sha256": T.sha(path), "predictions_sha256": T.sha(out),
            "alerts_at_5pct": int(scored.alert.sum())}


# ------------------------------------------------------------------------------- periods
def periods(d: pd.DataFrame, models: list[Scored]) -> dict[str, Any]:
    modelled = d[d.modelled]
    lag = (modelled.filing_date - modelled.period_end_date).dt.days
    out: dict[str, Any] = {
        "days_from_period_end_to_filing": {
            str(q): float(lag.quantile(q)) for q in (0.05, 0.25, 0.5, 0.75, 0.95)},
        "fed_as_annual": {},
    }
    for m in models:
        y, base = m.y(), m.reference.to_numpy()
        table = {"annual": measure(y, base, m.threshold, base)}
        for title, divisor in (("monthly amounts fed as annual", 12.0),
                               ("quarterly amounts fed as annual", 4.0)):
            altered = m.d.copy()
            for concept in FLOWS:
                for name in (column(concept, m.full), f"prev_{column(concept, m.full)}"):
                    if name in altered.columns:
                        altered[name] = altered[name] / divisor
            p = m.probability(altered)[m.reference.index].to_numpy()
            table[title] = measure(y, p, m.threshold, base)
        out["fed_as_annual"][m.label] = table
    return out


# ------------------------------------------------------------------------------- groups
def group_keys(x: pd.DataFrame, sic: pd.Series) -> dict[str, pd.Series]:
    present = x[list(CURRENT)].notna().sum(axis=1)
    two = (sic // 100).astype(int)
    return {
        "size": pd.cut(x.total_assets, [0, 1e7, 1e8, 1e9, 1e10, np.inf], right=False,
                       labels=["under 10m", "10-100m", "100m-1bn", "1-10bn", "10bn and over"])
        .astype(str),
        "industry": pd.cut(sic, DIVISIONS[0], labels=DIVISIONS[1]).astype(str),
        "two_digit_sic": two.astype(str),
        "filing_year": x.filing_date.dt.year.astype(str),
        "inputs_present_of_14": pd.cut(present, [0, 9, 11, 13, 14],
                                       labels=["9 or fewer", "10-11", "12-13", "all 14"])
        .astype(str),
        "year_end": pd.Series(np.where(x.period_end_date.dt.month == 12, "December", "other"),
                              index=x.index),
        "previous_year": pd.Series(np.where(x.prev_total_assets.notna(), "present", "absent"),
                                   index=x.index),
    }


def groups(d: pd.DataFrame, sic: pd.Series, saved: dict[str, pd.DataFrame],
           thresholds: dict[str, float]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for label, p in saved.items():
        out[label] = {}
        for period, years in (("out_of_time_2015_2025q1", R.YEARS),
                              ("later_blocks_2022_2025q1", T.LATER_YEARS)):
            index = d.index[d.modelled & d.filing_date.dt.year.isin(years)]
            x = d.loc[index]
            y_all = x.y.to_numpy().astype(bool)
            prob = p.loc[index, "probability_CatBoost"].to_numpy()
            score = p.loc[index, "score_CatBoost"].to_numpy()
            alert = prob >= thresholds[label]
            tables: dict[str, Any] = {}
            for title, key in group_keys(x, sic[index]).items():
                tables[title] = {}
                key = key.to_numpy()
                for value in sorted(set(key)):
                    m = key == value
                    y = y_all[m]
                    if title == "two_digit_sic" and y.sum() < 20:
                        continue
                    c = T.confusion(y, alert[m], np.ones(int(m.sum())))
                    entry: dict[str, Any] = {
                        "rows": int(m.sum()), "bankruptcies": int(y.sum()),
                        "observed_rate": float(y.mean()), "mean_probability": float(prob[m].mean()),
                        "alert_rate": c["alert_rate"],
                        "false_positive_rate": c["false_positive_rate"],
                        "recall": c["recall"], "precision": c["precision"],
                        "share_of_all_bankruptcies_found": float(
                            (y & alert[m]).sum() / max((y_all & alert).sum(), 1)),
                    }
                    if y.sum() >= 20:
                        weights = T.draws(x.family.to_numpy()[m], 100 if QUICK else 1000)
                        entry |= {
                            "pr_auc": float(average_precision_score(y, score[m])),
                            "lift_over_prevalence": float(
                                average_precision_score(y, score[m]) / y.mean()),
                            "roc_auc": float(roc_auc_score(y, score[m])),
                            "roc_auc_ci95": T.interval(
                                [roc_auc_score(y, score[m], sample_weight=w) for w in weights]),
                        }
                    tables[title][value] = entry
            out[label][period] = tables
        print("groups", label, flush=True)
    return out


def stress_transfer(d: pd.DataFrame, sic: pd.Series, best: dict,
                    saved: pd.DataFrame) -> dict[str, Any]:
    """Train without a population, then test on it; compare with the normal model."""
    s = best["CatBoost"]
    division = pd.cut(sic, DIVISIONS[0], labels=DIVISIONS[1]).astype(str)
    cases = {f"trained without {name}": ((division == name), (division != name))
             for name in ("manufacturing", "services")}
    cases["trained only on assets of 100m or more"] = (d.total_assets < 1e8, d.total_assets >= 1e8)
    out = {}
    for title, (target, allowed) in cases.items():
        score = pd.Series(np.nan, index=d.index)
        for year in T.LATER_YEARS:
            train, test = T.block_masks(d, year)
            train, test = train & allowed, test & target & d.modelled
            model = AppModel("CatBoost", s["params"], s["feature_set"]).fit(
                d[train], d.y[train].to_numpy())
            score[test] = model.raw_score(d[test])
        mask = score.notna()
        y = d.y[mask].to_numpy().astype(bool)
        out[title] = {"rows": int(mask.sum()), "bankruptcies": int(y.sum())} | {
            k: v for k, v in R.paired(
                y, T.draws(d.family[mask].to_numpy(), T.BOOTSTRAPS), score[mask].to_numpy(),
                saved.score_CatBoost[mask].to_numpy()).items()}
    print("transfer", flush=True)
    return out


# ------------------------------------------------------------------------------- cost
def costs(d: pd.DataFrame, saved: dict[str, tuple[pd.Series, float]]) -> dict[str, Any]:
    mask = d.modelled & d.filing_date.dt.year.isin(T.LATER_YEARS)
    y = d.y[mask].to_numpy().astype(bool)
    n = len(y)
    out: dict[str, Any] = {}
    for label, (p, threshold) in saved.items():
        c = T.confusion(y, p[mask].to_numpy() >= threshold, np.ones(n))
        out[label] = {
            "per_1000_company_years": {
                "alerts": 1000 * (c["tp"] + c["fp"]) / n, "true_alerts": 1000 * c["tp"] / n,
                "false_alerts": 1000 * c["fp"] / n, "missed": 1000 * c["fn"] / n},
            "false_alerts_per_true_alert": c["fp"] / c["tp"] if c["tp"] else None,
            "net_benefit_per_1000_if_a_caught_case_is_worth_r_false_alerts": {
                str(r): 1000 * (c["tp"] - c["fp"] / r) / n for r in (10, 20, 35, 50)},
        }
    out["alert_everyone"] = {
        "net_benefit_per_1000_if_a_caught_case_is_worth_r_false_alerts": {
            str(r): float(1000 * (y.sum() - (~y).sum() / r) / n) for r in (10, 20, 35, 50)}}
    return out


def compute_cost(d: pd.DataFrame, full_d: pd.DataFrame) -> dict[str, Any]:
    out = {}
    paths = {"full CatBoost": (T.MODELS / "model.joblib", full_d),
             **{f"app {n}": (R.MODELS / f"{n}.joblib", d) for n in APP_MODELS}}
    for label, (path, frame) in paths.items():
        start = time.perf_counter()
        model = joblib.load(path)
        load = time.perf_counter() - start
        one, batch = frame.iloc[[1000]], frame.iloc[:10000]
        times = []
        for _ in range(5 if QUICK else 100):
            start = time.perf_counter()
            model.predict(one)
            times.append(time.perf_counter() - start)
        start = time.perf_counter()
        model.predict(batch)
        out[label] = {"file_bytes": path.stat().st_size, "load_seconds": load,
                      "one_company_median_ms": 1000 * float(np.median(times)),
                      "ten_thousand_rows_seconds": time.perf_counter() - start}
    return out


def main(quick: bool) -> None:
    global QUICK
    QUICK = quick
    out_folder, size_folder = OUT, SIZE_MODELS
    if quick:
        temporary = Path(tempfile.mkdtemp())
        out_folder, size_folder = temporary, temporary / "models"
        T.BOOTSTRAPS = 20
    result_path = out_folder / "audit-results.json"
    if result_path.exists():
        raise SystemExit("audit already run")
    out_folder.mkdir(parents=True, exist_ok=True)

    d, full_d = R.load(), T.load()
    assert (d.cik.to_numpy() == full_d.cik.to_numpy()).all()
    saved = aligned(R.DATA / "evaluation-predictions.parquet", d)
    full_saved = aligned(T.DATA / "evaluation-predictions.parquet", full_d)
    saved, full_saved = saved.reindex(d.index), full_saved.reindex(d.index)
    app_results = json.loads((R.DATA / "evaluation-results.json").read_text())
    full_results = json.loads((T.DATA / "evaluation-results.json").read_text())
    best = json.loads((R.DATA / "search-results.json").read_text())["best_per_model"]
    full_best = json.loads((T.DATA / "search-results.json").read_text())["best_per_model"]
    names = ("CatBoost",) if quick else APP_MODELS

    models = [Scored("full CatBoost", "CatBoost", True, full_d, full_saved, full_best,
                     full_results["thresholds"])]
    models += [Scored(f"app {n}", n, False, d, saved, best, app_results["thresholds"])
               for n in names]
    app = models[[m.label for m in models].index("app CatBoost")]
    print("refits reproduce the saved predictions", flush=True)
    result: dict[str, Any] = {"later_rows": len(app.reference),
                              "later_bankruptcies": int(app.y().sum())}
    result["robustness"] = robustness(models)
    result["natural_missingness_app_catboost"] = natural_missingness(app)
    result["robustness_baselines"] = engine_robustness(d, saved, app_results["thresholds"])
    print("baselines", flush=True)

    result["currency"], with_size = currency(d, saved, best, app_results)
    size_model = Scored("app CatBoost with USD size", "CatBoost", False, d, saved, best,
                        app_results["thresholds"], usd_size=True, score=with_size)
    result["currency"]["unit_handling"] = {
        m.label: unit_handling(m) for m in (models[0], size_model, app)}
    if result["currency"]["size_helps_under_the_fixed_rule"]:
        result["currency"]["second_candidate"] = save_size_candidate(
            d, with_size, best, size_folder, out_folder)
    result["periods"] = periods(d, models)
    print("periods", flush=True)

    sic = full_d.sic
    thresholds = {"app": app_results["thresholds"]["CatBoost"][T.PRIMARY],
                  "full": full_results["thresholds"]["CatBoost"][T.PRIMARY]}
    result["groups"] = groups(d, sic, {"app": saved, "full": full_saved}, thresholds)
    result["transfer"] = stress_transfer(d, sic, best, saved)
    result["costs"] = costs(d, {
        "full CatBoost": (full_saved.probability_CatBoost, thresholds["full"]),
        **{f"app {n}": (saved[f"probability_{n}"],
                        app_results["thresholds"][n][T.PRIMARY]) for n in APP_MODELS},
        "app risk score": (saved.probability_risk_engine,
                           app_results["thresholds"]["risk_engine"][T.PRIMARY])})
    result["compute"] = compute_cost(d, full_d)
    T.write_new(result_path, result)
    print("written", result_path, flush=True)


if __name__ == "__main__":
    main(sys.argv[1:] == ["quick"])
