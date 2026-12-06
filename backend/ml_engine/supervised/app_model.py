"""Inference half of the research ``app_model`` (docs/ml-engine/supervised-research).

The saved files are pickled ``app_model.AppModel`` objects. This is the same preprocessing, copied
so that the application never imports research code; ``tests/unit/test_bankruptcy_models.py``
checks that features and scores are identical. Do not change a formula here: the saved estimators
were fitted on exactly these.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

CURRENT = (
    "total_assets", "current_assets", "cash", "receivables", "inventory", "total_liabilities",
    "current_liabilities", "payables", "lt_debt", "equity", "revenue", "interest_expense", "ocf",
    "capex",
)
PREVIOUS = ("total_assets", "current_assets", "cash", "current_liabilities", "equity", "revenue",
            "ocf")
APP_SECTORS = ("manufacturing", "retail", "services_saas")
RAW_COLUMNS = (*CURRENT, *(f"prev_{c}" for c in PREVIOUS), "sector")
FLAGS = ("negative_equity", "cash_burn_two_years", "has_previous_year", "size_log_assets",
         *(f"sector_{s}" for s in APP_SECTORS))


def _ratio(num: pd.Series, den: pd.Series) -> pd.Series:
    return num / den.where(den > 0)


def _flag(condition: pd.Series, known: pd.Series) -> pd.Series:
    return condition.astype("float64").where(known)


def compute(x: pd.DataFrame) -> pd.DataFrame:
    """All features, in the research dictionary's order."""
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
    out = pd.DataFrame(f, index=x.index)
    return out.replace([np.inf, -np.inf], np.nan)


class AppModel:
    """A fitted model as saved: clipping bounds, imputer, scaler, estimator, calibrator."""

    features: list[str]
    lower_: pd.Series
    upper_: pd.Series
    imputer: Any
    scaler: Any
    estimator: Any
    calibrator: Any
    thresholds: dict[str, float]

    def matrix(self, x: pd.DataFrame) -> np.ndarray:
        f = compute(x)[self.features]
        keep = [c for c in self.features if c not in FLAGS]
        f[keep] = f[keep].clip(self.lower_[keep], self.upper_[keep], axis=1)
        matrix = f.to_numpy(dtype="float64")
        if self.imputer is not None:
            matrix = self.imputer.transform(matrix)
        if self.scaler is not None:
            matrix = self.scaler.transform(matrix)
        return matrix

    def probability(self, x: pd.DataFrame) -> np.ndarray:
        if self.calibrator is None:
            raise ValueError("model has no calibrator")
        raw = np.clip(self.estimator.predict_proba(self.matrix(x))[:, 1], 1e-6, 1 - 1e-6)
        logit = np.log(raw / (1 - raw)).reshape(-1, 1)
        return self.calibrator.predict_proba(logit)[:, 1]
