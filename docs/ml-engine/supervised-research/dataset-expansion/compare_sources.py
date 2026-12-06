"""Read-only comparison of OpenFundex with two candidate datasets. Trains and scores nothing.

    python -I -B <this folder>/compare_sources.py      (project .venv, from the repository root)

Candidate files sit in candidate-data/ (ignored by Git). Writes comparison-results.json once.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
AUDIT = HERE.parent / "deeper-audit"
sys.path.insert(0, str(AUDIT))
from audit_openfundex import RAW, build  # noqa: E402

ZANE = HERE / "candidate-data" / "us-bankruptcy-dataset"
SOWIDE = HERE / "candidate-data" / "sowide" / "american_bankruptcy_dataset.csv"


def pct(x: float) -> float:
    return round(100 * float(x), 2)


def main() -> None:
    out = HERE / "comparison-results.json"
    if out.exists():
        raise SystemExit("output exists; not overwritten")
    res: dict[str, object] = {}

    # ------------------------------------------------------------------ OpenFundex
    full = pd.concat([pd.read_parquet(RAW / f"{p}.parquet")
                      for p in ("train", "validation", "test", "recent")], ignore_index=True)
    sub = build()[1]
    verdicts = pd.read_csv(AUDIT / "sec-verification-all.csv")
    clean = sub[~sub.cik.isin(verdicts.cik[verdicts.verdict != "confirmed"])]
    of_all, of_sub = set(full.cik), set(clean.cik)
    of_listed = set(full.cik[full.bankruptcy_date.notna()])
    of_pos = set(clean.cik[clean.y])
    res["openfundex"] = {
        "all_companies": len(of_all), "all_rows": len(full),
        "companies_with_any_bankruptcy_date": len(of_listed),
        "audited_subset_rows": len(clean), "audited_subset_companies": len(of_sub),
        "audited_confirmed_positive_companies": len(of_pos),
    }

    # ------------------------------------------------------------------ US Bankruptcy Dataset
    cm = pd.read_parquet(ZANE / "company_months.parquet")
    co = pd.read_parquet(ZANE / "companies.parquet")
    ev = pd.read_parquet(ZANE / "bankruptcy_events.parquet")
    for frame in (cm, co, ev):
        frame["cik"] = frame.cik.astype("int64")
    ev["event_date"] = pd.to_datetime(ev.event_date)
    z_all = set(cm.cik)
    z_pos = set(cm.cik[cm.bankrupt_within_12m == 1])
    z_events = set(ev.cik)
    res["us_bankruptcy_dataset"] = {
        "rows_company_months": len(cm), "companies": len(z_all),
        "positive_rows": int(cm.bankrupt_within_12m.sum()), "positive_companies": len(z_pos),
        "event_rows": len(ev), "event_companies": len(z_events),
        "event_years": {str(k): int(v) for k, v in
                        ev.event_date.dt.year.value_counts().sort_index().items()},
        "event_columns": list(ev.columns),
        "duplicate_company_months": int(cm.duplicated(["cik", "month_end"]).sum()),
        "distinct_annual_statements": int(
            cm.drop_duplicates(["cik", "annual_period_end"]).shape[0])
        if "annual_period_end" in cm else None,
        "columns": list(cm.columns),
    }
    res["overlap"] = {
        "companies_in_both": len(z_all & of_all),
        "companies_only_in_new": len(z_all - of_all),
        "companies_in_new_and_audited_openfundex_subset": len(z_all & of_sub),
        "companies_in_new_not_in_audited_subset": len(z_all - of_sub),
        "new_positive_companies_also_confirmed_openfundex_positive": len(z_pos & of_pos),
        "new_positive_companies_not_openfundex_positive": len(z_pos - of_pos),
        "of_which_absent_from_all_openfundex": len(z_pos - of_all),
        "of_which_in_openfundex_with_no_bankruptcy_date": len((z_pos & of_all) - of_listed),
        "event_companies_in_openfundex_files": len(z_events & of_all),
        "event_companies_openfundex_has_no_date_for": len((z_events & of_all) - of_listed),
        "event_companies_absent_from_openfundex_files": len(z_events - of_all),
        "openfundex_dated_companies_without_any_event_in_new": len(of_listed - z_events),
    }
    # independent check of the SEC review: is each reviewed company in the new event list?
    check = {}
    for name, g in verdicts.groupby("verdict"):
        ids = set(g.cik)
        near = 0
        for r in g.itertuples():
            dates = ev.event_date[ev.cik == r.cik]
            near += bool((abs((dates - pd.Timestamp(r.dataset_bankruptcy_date)).dt.days) <= 60)
                         .any())
        check[name] = {"companies": len(ids), "company_in_new_events": len(ids & z_events),
                       "event_within_60_days": near}
    res["cross_check_of_sec_review"] = check
    # negatives of one source against events of the other
    negatives = clean[~clean.y]
    first = ev.groupby("cik").event_date.apply(list).to_dict()
    gap_hit = [any(0 < (d - f).days <= 365 for d in first.get(c, []))
               for c, f in zip(negatives.cik, negatives.filing_date, strict=True)]
    res["openfundex_negative_rows_with_event_within_365_days"] = {
        "rows": int(np.sum(gap_hit)), "companies": int(negatives.cik[gap_hit].nunique())}

    # ------------------------------------------------------------------ value agreement
    fy = full[(full.fiscal_quarter == "FY")].copy()
    fy["end"] = pd.to_datetime(fy.period_end_date)
    z = cm.drop_duplicates(["cik", "balance_sheet_period_end"]).copy()
    z["end"] = pd.to_datetime(z.balance_sheet_period_end)
    z = z.rename(columns={c: f"new_{c}" for c in z.columns if c not in ("cik", "end")})
    m = z.merge(fy.drop_duplicates(["cik", "end"]), on=["cik", "end"], how="inner")
    pairs = {
        "log_total_assets": np.log(m.total_assets.where(m.total_assets > 0)),
        "liabilities_to_assets": m.total_liabilities / m.total_assets,
        "cash_to_assets": m.cash_and_equivalents / m.total_assets,
        "current_ratio": m.current_assets / m.current_liabilities,
        "equity_to_assets": m.stockholders_equity / m.total_assets,
    }
    agree = {}
    for column, theirs in pairs.items():
        both = m["new_" + column].notna() & theirs.notna() & np.isfinite(theirs)
        a, b = m["new_" + column][both].astype(float), theirs[both].astype(float)
        close = np.abs(a - b) <= 0.01 * np.maximum(np.abs(a), 1e-9)
        agree[column] = {"compared": int(both.sum()), "within_1pct": pct(close.mean())}
    res["balance_sheet_agreement_same_company_and_date"] = agree

    # ------------------------------------------------------------------ sowide
    s = pd.read_csv(SOWIDE)
    failed = s.status_label.eq("failed")
    per = s.groupby("company_name").status_label.agg(lambda v: (v == "failed").sum())
    res["sowide"] = {
        "rows": len(s), "companies": int(s.company_name.nunique()),
        "years": [int(s.fyear.min()), int(s.fyear.max())],
        "failed_rows": int(failed.sum()),
        "companies_with_failed_rows": int(s.company_name[failed].nunique()),
        "max_failed_rows_per_company": int(per.max()),
        "median_failed_rows_per_failed_company": float(per[per > 0].median()),
        "missing_cells": int(s.isna().sum().sum()),
        "exact_duplicate_rows": int(s.duplicated().sum()),
        "duplicate_feature_vectors": int(
            s.duplicated([c for c in s.columns if c.startswith("X")]).sum()),
        "duplicate_company_year": int(s.duplicated(["company_name", "fyear"]).sum()),
        "columns": list(s.columns),
        "negative_total_assets": int((s.X10 <= 0).sum()),
        "ebit_identity_X4_minus_X3_equals_X12_within_1pct": pct(
            (np.abs(s.X4 - s.X3 - s.X12) <= 0.01 * np.abs(s.X12).clip(lower=1e-9)).mean()),
        "X9_equals_X16": pct((s.X9 == s.X16).mean()),
        "companies_by_year_failed": {
            str(k): int(v) for k, v in s[failed].groupby("fyear").size().items()},
    }
    res["sha256"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in [*ZANE.glob("*.parquet"), SOWIDE]}

    # ------------------------------------------------------------------ expansion funnel
    dated = full[full.bankruptcy_date.notna()]
    res["openfundex_dated_companies_funnel"] = {
        "with_a_bankruptcy_date": len(of_listed),
        "with_any_annual_row": int(dated.cik[dated.fiscal_quarter == "FY"].nunique()),
        "positive_in_audited_subset_before_sec_review": int(sub.cik[sub.y].nunique()),
        "financial_sic_among_dated": int(dated.cik[dated.sic.between(6000, 6999)].nunique()),
    }
    out.write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps(res))


if __name__ == "__main__":
    main()
