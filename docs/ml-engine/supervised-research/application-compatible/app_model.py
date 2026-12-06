"""Features and model that use only what the application stores today. Research only.

Inputs carry the application's own field names (``backend/data_engine/contracts.py``,
``PeriodFinancials``) for one **annual** period, the same fields of the previous annual period as
``prev_*`` (may be blank) and the company's ``sector``. Amounts may be in any single currency: every
feature is a ratio, a flag or a change. Nothing is imputed when features are built.

The estimators and search grid are those of the frozen full-feature experiment, imported unchanged.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "final-model"))
from distress_model import GRIDS, MODEL_ORDER, SEED, logit, new_estimator  # noqa: E402
from sklearn.impute import SimpleImputer  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402

__all__ = ["GRIDS", "MODEL_ORDER", "SEED", "AppModel", "compute", "logit", "new_estimator"]

CURRENT = (
    "total_assets", "current_assets", "cash", "receivables", "inventory", "total_liabilities",
    "current_liabilities", "payables", "lt_debt", "equity", "revenue", "interest_expense", "ocf",
    "capex",
)
PREVIOUS = ("total_assets", "current_assets", "cash", "current_liabilities", "equity", "revenue",
            "ocf")
APP_SECTORS = ("manufacturing", "retail", "services_saas")
RAW_COLUMNS = (*CURRENT, *(f"prev_{c}" for c in PREVIOUS), "sector")


def _ratio(num: pd.Series, den: pd.Series) -> pd.Series:
    return num / den.where(den > 0)


def _flag(condition: pd.Series, known: pd.Series) -> pd.Series:
    return condition.astype("float64").where(known)


#: name -> (group, formula)
DICTIONARY: dict[str, tuple[str, str]] = {
    "current_ratio": ("core", "current_assets / current_liabilities"),
    "cash_to_assets": ("core", "cash / total_assets"),
    "cash_to_current_liabilities": ("core", "cash / current_liabilities"),
    "working_capital_to_assets": ("core", "(current_assets - current_liabilities) / total_assets"),
    "equity_to_assets": ("core", "equity / total_assets"),
    "negative_equity": ("core", "1 if equity < 0"),
    "liabilities_to_assets": ("core", "total_liabilities / total_assets"),
    "current_liabilities_to_assets": ("core", "current_liabilities / total_assets"),
    "long_term_debt_to_assets": ("core", "lt_debt / total_assets"),
    "interest_to_assets": ("core", "interest_expense / total_assets"),
    "ocf_margin": ("core", "ocf / revenue"),
    "asset_turnover": ("core", "revenue / total_assets"),
    "ocf_to_assets": ("core", "ocf / total_assets"),
    "ocf_to_current_liabilities": ("core", "ocf / current_liabilities"),
    "free_cash_flow_to_assets": ("core", "(ocf - abs(capex)) / total_assets"),
    "years_of_cash": ("core", "cash / -ocf when ocf < 0, else blank"),
    "receivables_to_assets": ("core", "receivables / total_assets"),
    "inventory_to_assets": ("core", "inventory / total_assets"),
    "payables_to_assets": ("core", "payables / total_assets"),
    "assets_growth": ("trend", "total_assets / prev_total_assets - 1"),
    "revenue_growth": ("trend", "revenue / prev_revenue - 1"),
    "equity_change_to_assets": ("trend", "(equity - prev_equity) / prev_total_assets"),
    "cash_change_to_assets": ("trend", "(cash - prev_cash) / prev_total_assets"),
    "ocf_change_to_assets": ("trend", "(ocf - prev_ocf) / prev_total_assets"),
    "current_ratio_change": ("trend", "current_ratio - previous current_ratio"),
    "cash_burn_two_years": ("trend", "1 if ocf < 0 in both years"),
    "has_previous_year": ("trend", "1 if a previous annual period exists"),
    "sector_manufacturing": ("sector", "1 if sector is manufacturing"),
    "sector_retail": ("sector", "1 if sector is retail"),
    "sector_services_saas": ("sector", "1 if sector is services_saas"),
    # needs an amount in US dollars; used only by the informational variant, never selected
    "size_log_assets": ("usd_only", "ln(total_assets in USD)"),
}
FEATURE_SETS: dict[str, tuple[str, ...]] = {
    "core": tuple(k for k, v in DICTIONARY.items() if v[0] == "core"),
    "core_trend": tuple(k for k, v in DICTIONARY.items() if v[0] in ("core", "trend")),
    "core_trend_sector": tuple(k for k, v in DICTIONARY.items() if v[0] != "usd_only"),
}
FLAGS = ("negative_equity", "cash_burn_two_years", "has_previous_year", "size_log_assets",
         *(f"sector_{s}" for s in APP_SECTORS))


def compute(x: pd.DataFrame) -> pd.DataFrame:
    """All features, in dictionary order."""
    missing = [c for c in RAW_COLUMNS if c not in x.columns]
    if missing:
        raise ValueError(f"missing input columns: {missing}")
    v = x[[c for c in RAW_COLUMNS if c != "sector"]].apply(
        pd.to_numeric, errors="coerce").astype("float64")
    ta, cl, rev, ocf, cash, eq = (v.total_assets, v.current_liabilities, v.revenue, v.ocf,
                                  v.cash, v.equity)
    pta = v.prev_total_assets
    current_ratio = _ratio(v.current_assets, cl)
    f: dict[str, pd.Series] = {
        "current_ratio": current_ratio,
        "cash_to_assets": _ratio(cash, ta),
        "cash_to_current_liabilities": _ratio(cash, cl),
        "working_capital_to_assets": _ratio(v.current_assets - cl, ta),
        "equity_to_assets": _ratio(eq, ta),
        "negative_equity": _flag(eq < 0, eq.notna()),
        "liabilities_to_assets": _ratio(v.total_liabilities, ta),
        "current_liabilities_to_assets": _ratio(cl, ta),
        "long_term_debt_to_assets": _ratio(v.lt_debt, ta),
        "interest_to_assets": _ratio(v.interest_expense, ta),
        "ocf_margin": _ratio(ocf, rev),
        "asset_turnover": _ratio(rev, ta),
        "ocf_to_assets": _ratio(ocf, ta),
        "ocf_to_current_liabilities": _ratio(ocf, cl),
        "free_cash_flow_to_assets": _ratio(ocf - v.capex.abs(), ta),
        "years_of_cash": _ratio(cash, -ocf),
        "receivables_to_assets": _ratio(v.receivables, ta),
        "inventory_to_assets": _ratio(v.inventory, ta),
        "payables_to_assets": _ratio(v.payables, ta),
        "assets_growth": _ratio(ta, pta) - 1,
        "revenue_growth": _ratio(rev, v.prev_revenue) - 1,
        "equity_change_to_assets": _ratio(eq - v.prev_equity, pta),
        "cash_change_to_assets": _ratio(cash - v.prev_cash, pta),
        "ocf_change_to_assets": _ratio(ocf - v.prev_ocf, pta),
        "current_ratio_change": current_ratio
        - _ratio(v.prev_current_assets, v.prev_current_liabilities),
        "cash_burn_two_years": _flag((ocf < 0) & (v.prev_ocf < 0),
                                     ocf.notna() & v.prev_ocf.notna()),
        "has_previous_year": pta.notna().astype("float64"),
        **{f"sector_{s}": (x["sector"] == s).astype("float64") for s in APP_SECTORS},
        "size_log_assets": np.log(ta.where(ta > 0)),
    }
    out = pd.DataFrame(f, index=x.index)[list(DICTIONARY)]
    return out.replace([np.inf, -np.inf], np.nan)


class AppModel:
    """Same preprocessing as the full-feature model, on application features only."""

    def __init__(self, name: str, params: dict[str, Any], feature_set: str,
                 usd_size: bool = False) -> None:
        self.name = name
        self.params = dict(params)
        self.feature_set = feature_set
        self.features = list(FEATURE_SETS[feature_set]) + (["size_log_assets"] if usd_size else [])
        self.calibrator: LogisticRegression | None = None
        self.thresholds: dict[str, float] = {}
        self.metadata: dict[str, Any] = {}

    def _clipped(self, x: pd.DataFrame) -> np.ndarray:
        f = compute(x)[self.features]
        keep = [c for c in self.features if c not in FLAGS]
        f[keep] = f[keep].clip(self.lower_[keep], self.upper_[keep], axis=1)
        return f.to_numpy(dtype="float64")

    def fit(self, x: pd.DataFrame, y: np.ndarray) -> AppModel:
        f = compute(x)[self.features]
        self.lower_, self.upper_ = f.quantile(0.01), f.quantile(0.99)
        matrix = self._clipped(x)
        self.imputer = self.scaler = None
        if self.name in ("LogisticRegression", "RandomForest"):
            self.imputer = SimpleImputer(strategy="median", add_indicator=True,
                                         keep_empty_features=True).fit(matrix)
            matrix = self.imputer.transform(matrix)
        if self.name == "LogisticRegression":
            self.scaler = StandardScaler().fit(matrix)
            matrix = self.scaler.transform(matrix)
        self.estimator = new_estimator(self.name, self.params).fit(matrix, y.astype(int))
        return self

    def matrix(self, x: pd.DataFrame) -> np.ndarray:
        matrix = self._clipped(x)
        if self.imputer is not None:
            matrix = self.imputer.transform(matrix)
        if self.scaler is not None:
            matrix = self.scaler.transform(matrix)
        return matrix

    def raw_score(self, x: pd.DataFrame) -> np.ndarray:
        return self.estimator.predict_proba(self.matrix(x))[:, 1]

    def probability(self, x: pd.DataFrame) -> np.ndarray:
        if self.calibrator is None:
            raise ValueError("model has no calibrator")
        return self.calibrator.predict_proba(logit(self.raw_score(x)))[:, 1]

    def predict(self, x: pd.DataFrame, alert_level: str = "0.05") -> pd.DataFrame:
        p = self.probability(x)
        coverage = compute(x)[self.features].notna().mean(axis=1).to_numpy()
        return pd.DataFrame({"probability": p, "alert": p >= self.thresholds[alert_level],
                             "feature_coverage": coverage}, index=x.index)
