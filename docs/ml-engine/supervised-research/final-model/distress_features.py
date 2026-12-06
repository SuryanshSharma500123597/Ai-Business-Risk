"""Features of the research bankruptcy model, computed from one annual statement and the one before.

Importable by training, scoring and anyone loading the saved pipeline. All inputs are raw amounts in
one currency; ``prev_*`` columns hold the previous annual statement as it was first filed (may be
blank). A ratio is blank when an input is blank or its denominator is not positive. Nothing is
imputed here.

Net income and operating income are deliberately **not** inputs: in the source data some annual rows
hold fourth-quarter amounts for them (see the data audit). Profitability is measured by operating
cash flow and by retained earnings and their change, which match the filings.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin

CURRENT = (
    "total_assets", "current_assets", "cash_and_equivalents", "accounts_receivable", "inventory",
    "property_plant_equipment", "goodwill", "intangible_assets", "total_liabilities",
    "current_liabilities", "accounts_payable", "long_term_debt", "stockholders_equity",
    "retained_earnings", "revenue", "interest_expense",
    "operating_cash_flow", "capex", "shares_outstanding",
)
PREVIOUS = (
    "total_assets", "current_assets", "cash_and_equivalents", "current_liabilities",
    "stockholders_equity", "retained_earnings", "revenue", "operating_cash_flow",
    "shares_outstanding",
)
RAW_COLUMNS = (*CURRENT, *(f"prev_{c}" for c in PREVIOUS), "sic")

SECTORS = (
    ("agriculture", 0, 999), ("mining_oil_gas", 1000, 1499), ("construction", 1500, 1799),
    ("manufacturing", 2000, 3999), ("transport_utilities", 4000, 4999),
    ("wholesale", 5000, 5199), ("retail", 5200, 5999), ("services", 7000, 8999),
)


def _ratio(num: pd.Series, den: pd.Series) -> pd.Series:
    return num / den.where(den > 0)


def _flag(condition: pd.Series, known: pd.Series) -> pd.Series:
    return condition.astype("float64").where(known)


#: name -> (group, formula, interpretation)
DICTIONARY: dict[str, tuple[str, str, str]] = {
    "size_log_assets": ("core", "ln(total_assets)", "company size"),
    "current_ratio": ("core", "current_assets / current_liabilities", "liquidity"),
    "cash_to_assets": ("core", "cash_and_equivalents / total_assets", "liquidity"),
    "cash_to_current_liabilities": (
        "core", "cash_and_equivalents / current_liabilities", "immediate liquidity"),
    "working_capital_to_assets": (
        "core", "(current_assets - current_liabilities) / total_assets", "working capital"),
    "equity_to_assets": ("core", "stockholders_equity / total_assets", "solvency"),
    "negative_equity": ("core", "1 if stockholders_equity < 0", "solvency"),
    "liabilities_to_assets": ("core", "total_liabilities / total_assets", "leverage"),
    "current_liabilities_to_assets": (
        "core", "current_liabilities / total_assets", "short-term obligations"),
    "long_term_debt_to_assets": ("core", "long_term_debt / total_assets", "debt burden"),
    "interest_to_assets": ("core", "interest_expense / total_assets", "debt service burden"),
    "retained_earnings_to_assets": (
        "core", "retained_earnings / total_assets", "accumulated profit or deficit"),
    "ocf_margin": ("core", "operating_cash_flow / revenue", "cash profitability"),
    "asset_turnover": ("core", "revenue / total_assets", "activity"),
    "ocf_to_assets": ("core", "operating_cash_flow / total_assets", "cash flow"),
    "ocf_to_current_liabilities": (
        "core", "operating_cash_flow / current_liabilities", "cash coverage of obligations"),
    "free_cash_flow_to_assets": (
        "core", "(operating_cash_flow - |capex|) / total_assets", "cash flow after investment"),
    "years_of_cash": (
        "core", "cash / -operating_cash_flow when it is negative, else blank", "cash runway"),
    "receivables_to_assets": ("core", "accounts_receivable / total_assets", "asset quality"),
    "inventory_to_assets": ("core", "inventory / total_assets", "asset quality"),
    "payables_to_assets": ("core", "accounts_payable / total_assets", "supplier funding"),
    "fixed_assets_to_assets": ("core", "property_plant_equipment / total_assets", "asset mix"),
    "goodwill_intangibles_to_assets": (
        "core", "(goodwill + intangible_assets, blank only if both blank) / total_assets",
        "asset quality"),
    "assets_growth": ("trend", "total_assets / prev_total_assets - 1", "growth or shrinkage"),
    "revenue_growth": ("trend", "revenue / prev_revenue - 1", "sales trend"),
    "equity_change_to_assets": (
        "trend", "(equity - prev_equity) / prev_total_assets", "capital trend"),
    "cash_change_to_assets": ("trend", "(cash - prev_cash) / prev_total_assets", "cash trend"),
    "retained_earnings_change_to_assets": (
        "trend", "(retained_earnings - prev_retained_earnings) / prev_total_assets",
        "profit less distributions over the year"),
    "ocf_change_to_assets": (
        "trend", "(ocf - prev_ocf) / prev_total_assets", "operating cash trend"),
    "current_ratio_change": ("trend", "current_ratio - previous current_ratio", "liquidity trend"),
    "share_count_growth": (
        "trend", "shares_outstanding / prev_shares_outstanding - 1", "dilution (or reverse split)"),
    "cash_burn_two_years": (
        "trend", "1 if operating_cash_flow < 0 in both years", "persistent cash consumption"),
    "has_previous_year": ("trend", "1 if a previous annual statement exists", "history length"),
    **{f"sector_{name}": ("sector", f"1 if SIC in {lo}-{hi}", "industry")
       for name, lo, hi in SECTORS},
}

FEATURE_SETS: dict[str, tuple[str, ...]] = {
    "core": tuple(k for k, v in DICTIONARY.items() if v[0] == "core"),
    "core_trend": tuple(k for k, v in DICTIONARY.items() if v[0] in ("core", "trend")),
    "core_trend_sector": tuple(DICTIONARY),
}


def compute(x: pd.DataFrame) -> pd.DataFrame:
    """All features, in dictionary order."""
    missing = [c for c in RAW_COLUMNS if c not in x.columns]
    if missing:
        raise ValueError(f"missing input columns: {missing}")
    v = x[list(RAW_COLUMNS)].apply(pd.to_numeric, errors="coerce").astype("float64")
    ta, cl, rev = v.total_assets, v.current_liabilities, v.revenue
    ocf, eq = v.operating_cash_flow, v.stockholders_equity
    cash, pta = v.cash_and_equivalents, v.prev_total_assets
    current_ratio = _ratio(v.current_assets, cl)
    intangibles = v[["goodwill", "intangible_assets"]].sum(axis=1, min_count=1)
    f: dict[str, pd.Series] = {
        "size_log_assets": np.log(ta.where(ta > 0)),
        "current_ratio": current_ratio,
        "cash_to_assets": _ratio(cash, ta),
        "cash_to_current_liabilities": _ratio(cash, cl),
        "working_capital_to_assets": _ratio(v.current_assets - cl, ta),
        "equity_to_assets": _ratio(eq, ta),
        "negative_equity": _flag(eq < 0, eq.notna()),
        "liabilities_to_assets": _ratio(v.total_liabilities, ta),
        "current_liabilities_to_assets": _ratio(cl, ta),
        "long_term_debt_to_assets": _ratio(v.long_term_debt, ta),
        "interest_to_assets": _ratio(v.interest_expense, ta),
        "retained_earnings_to_assets": _ratio(v.retained_earnings, ta),
        "ocf_margin": _ratio(ocf, rev),
        "asset_turnover": _ratio(rev, ta),
        "ocf_to_assets": _ratio(ocf, ta),
        "ocf_to_current_liabilities": _ratio(ocf, cl),
        "free_cash_flow_to_assets": _ratio(ocf - v.capex.abs(), ta),
        "years_of_cash": _ratio(cash, -ocf),
        "receivables_to_assets": _ratio(v.accounts_receivable, ta),
        "inventory_to_assets": _ratio(v.inventory, ta),
        "payables_to_assets": _ratio(v.accounts_payable, ta),
        "fixed_assets_to_assets": _ratio(v.property_plant_equipment, ta),
        "goodwill_intangibles_to_assets": _ratio(intangibles, ta),
        "assets_growth": _ratio(ta, pta) - 1,
        "revenue_growth": _ratio(rev, v.prev_revenue) - 1,
        "equity_change_to_assets": _ratio(eq - v.prev_stockholders_equity, pta),
        "cash_change_to_assets": _ratio(cash - v.prev_cash_and_equivalents, pta),
        "retained_earnings_change_to_assets": _ratio(
            v.retained_earnings - v.prev_retained_earnings, pta),
        "ocf_change_to_assets": _ratio(ocf - v.prev_operating_cash_flow, pta),
        "current_ratio_change": current_ratio
        - _ratio(v.prev_current_assets, v.prev_current_liabilities),
        "share_count_growth": _ratio(v.shares_outstanding, v.prev_shares_outstanding) - 1,
        "cash_burn_two_years": _flag((ocf < 0) & (v.prev_operating_cash_flow < 0),
                                     ocf.notna() & v.prev_operating_cash_flow.notna()),
        "has_previous_year": pta.notna().astype("float64"),
    }
    for name, lo, hi in SECTORS:
        f[f"sector_{name}"] = v.sic.between(lo, hi).astype("float64")
    out = pd.DataFrame(f, index=x.index)[list(DICTIONARY)]
    return out.replace([np.inf, -np.inf], np.nan)


class FeatureBuilder(BaseEstimator, TransformerMixin):
    """Raw columns -> features, clipped to the training 1st and 99th percentiles."""

    def __init__(self, feature_set: str = "core_trend", clip: bool = True) -> None:
        self.feature_set = feature_set
        self.clip = clip

    def fit(self, x: pd.DataFrame, y: Any = None) -> FeatureBuilder:
        f = compute(x)[list(FEATURE_SETS[self.feature_set])]
        self.lower_ = f.quantile(0.01)
        self.upper_ = f.quantile(0.99)
        self.feature_names_ = list(f.columns)
        return self

    def transform(self, x: pd.DataFrame) -> np.ndarray:
        f = compute(x)[self.feature_names_]
        if self.clip:
            keep = [c for c in self.feature_names_
                    if DICTIONARY[c][0] != "sector" and c not in
                    ("negative_equity", "cash_burn_two_years", "has_previous_year",
                     "size_log_assets")]
            f[keep] = f[keep].clip(self.lower_[keep], self.upper_[keep], axis=1)
        return f.to_numpy(dtype="float64")

    def get_feature_names_out(self, input_features: Any = None) -> np.ndarray:
        return np.array(self.feature_names_, dtype=object)
