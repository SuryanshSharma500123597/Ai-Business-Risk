"""Deeper read-only audit of the local OpenFundex files. Trains and scores no model.

    python -B <this folder>/audit_openfundex.py     (project .venv, from the repository root)

Reads data/raw/openfundex/*.parquet (full files) and writes audit-results.json and sec-sample.csv
beside this script. Existing outputs are never overwritten.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd
from scipy.stats import rankdata

HERE = Path(__file__).resolve().parent
RAW = HERE.parents[3] / "data" / "raw" / "openfundex"
PARTS = ("train", "validation", "test", "recent")
SEED = 42
MAX_LAG_DAYS = 183
DATA_END = pd.Timestamp("2026-03-31")  # latest filing date held
CORE = ["total_assets", "total_liabilities", "stockholders_equity", "current_assets",
        "current_liabilities", "revenue", "net_income"]
INPUTS = [*CORE, "cash_and_equivalents", "retained_earnings", "operating_income",
          "accounts_receivable", "inventory", "accounts_payable", "interest_expense",
          "operating_cash_flow", "cost_of_revenue", "gross_profit", "capex", "long_term_debt",
          "income_tax_expense", "depreciation_amortization", "dividends_paid", "free_cash_flow"]
#: temporal cuts on filing date; each window after the first starts more than 365 days
#: after the previous one ends, so no outcome window reaches into the next period
CUTS = {
    "A": (("2010-01-01", "2016-12-31"), ("2018-01-01", "2019-12-31"),
          ("2021-01-01", "2025-03-31")),
    "B": (("2010-01-01", "2017-12-31"), ("2019-01-01", "2020-12-31"),
          ("2022-01-01", "2025-03-31")),
}


def pct(x: float) -> float:
    return round(100 * float(x), 2)


def counts(g: pd.DataFrame) -> dict[str, object]:
    y = g.y
    return {"rows": len(g), "companies": int(g.cik.nunique()), "positive_rows": int(y.sum()),
            "positive_companies": int(g[y].cik.nunique()),
            "rate_pct": pct(y.mean()) if len(g) else None}


def group_of(cik: int) -> str:
    """Stable 60/20/20 company group from a hash of the CIK; the label plays no part."""
    v = int(hashlib.sha256(f"{SEED}:{cik}".encode()).hexdigest(), 16) % 10
    return "train" if v < 6 else "validation" if v < 8 else "test"


def build() -> tuple[pd.DataFrame, pd.DataFrame, list[dict[str, object]]]:
    a = pd.concat([pd.read_parquet(RAW / f"{p}.parquet") for p in PARTS], ignore_index=True)
    for c in ("filing_date", "period_end_date", "bankruptcy_date"):
        a[c] = pd.to_datetime(a[c])
    steps: list[dict[str, object]] = [{"step": "all full rows", "rows": len(a),
                                       "companies": int(a.cik.nunique())}]

    def keep(x: pd.DataFrame, mask: pd.Series, step: str) -> pd.DataFrame:
        out = x[mask]
        steps.append({"step": step, "rows": len(out), "removed": len(x) - len(out),
                      "companies": int(out.cik.nunique())})
        return out

    x = keep(a, a.fiscal_quarter == "FY", "annual (FY) only")
    lag = (x.filing_date - x.period_end_date).dt.days
    x = keep(x, lag.between(0, MAX_LAG_DAYS), f"filed 0 to {MAX_LAG_DAYS} days after period end")
    x = x.sort_values(["cik", "period_end_date", "filing_date", "adsh"])
    x = keep(x, ~x.duplicated(["cik", "period_end_date"]), "first filing per company and period")
    x = keep(x, ~(x.bankruptcy_date <= x.filing_date), "filed before any known bankruptcy")
    x = keep(x, x.filing_date + pd.Timedelta(days=365) <= DATA_END, "full 365 days observable")
    x = keep(x, x.sic.notna() & ~x.sic.between(6000, 6999), "non-financial with a SIC code")
    x = keep(x, x.total_assets > 0, "total assets positive")
    x = x.copy()
    gap = (x.bankruptcy_date - x.filing_date).dt.days
    x["y"] = (gap > 0) & (gap <= 365)
    x["group"] = x.cik.map(group_of)
    x["year"] = x.filing_date.dt.year
    return a, x, steps


def splits(x: pd.DataFrame) -> dict[str, object]:
    out: dict[str, object] = {}
    for name, windows in CUTS.items():
        for grouped in (False, True):
            parts = {}
            for split, (lo, hi) in zip(("train", "validation", "test"), windows, strict=True):
                g = x[x.filing_date.between(lo, hi)]
                parts[split] = g[g.group == split] if grouped else g
            entry: dict[str, object] = {
                s: counts(g) | {"filed": [str(g.filing_date.min().date()),
                                          str(g.filing_date.max().date())]}
                for s, g in parts.items()
            }
            ids = {s: set(g.cik) for s, g in parts.items()}
            entry["shared_companies"] = {
                f"{p}/{q}": len(ids[p] & ids[q])
                for p, q in (("train", "validation"), ("train", "test"), ("validation", "test"))
            }
            out[f"{name}_{'company_grouped' if grouped else 'temporal_only'}"] = entry
    return out


def health(x: pd.DataFrame, a: pd.DataFrame) -> dict[str, object]:
    need = ["net_income", "stockholders_equity", "current_assets", "current_liabilities",
            "operating_cash_flow"]
    c = x.dropna(subset=need)
    flags = {
        "loss": c.net_income < 0,
        "negative_equity": c.stockholders_equity < 0,
        "current_liabilities_exceed_current_assets": c.current_liabilities > c.current_assets,
        "negative_operating_cash_flow": c.operating_cash_flow < 0,
    }
    n = sum(f.astype(int) for f in flags.values())
    out: dict[str, object] = {"rows_with_all_four_signals": counts(c)}
    for label, mask in (("positive", c.y), ("negative", ~c.y)):
        out[label] = {k: pct(f[mask].mean()) for k, f in flags.items()}
        out[label]["number_of_signals_0_to_4"] = {
            int(i): pct((n[mask] == i).mean()) for i in range(5)}
    out["positive_rate_by_number_of_signals"] = {
        int(i): {"rows": int((n == i).sum()), "positives": int(c.y[n == i].sum()),
                 "rate_pct": pct(c.y[n == i].mean())} for i in range(5)}
    # negatives whose company stops filing: outcome not actually established
    last = a.groupby("cik").filing_date.max()
    neg = x[~x.y & (x.filing_date <= DATA_END - pd.Timedelta(days=730))]
    gone = (neg.cik.map(last) - neg.filing_date).dt.days < 270
    out["negatives_with_no_later_filing"] = {"rows": len(neg), "no_later_filing": int(gone.sum()),
                                             "pct": pct(gone.mean())}
    out["positive_rows_beyond_365_days"] = int(
        ((x.bankruptcy_date - x.filing_date).dt.days > 365).sum())
    return out


def auc(score: pd.Series, y: pd.Series) -> float:
    """Rank AUC of one raw quantity (nothing is fitted)."""
    r = rankdata(score)
    p = int(y.sum())
    return round(float((r[y.to_numpy()].sum() - p * (p + 1) / 2) / (p * (len(y) - p))), 3)


def missing_and_sector(x: pd.DataFrame) -> dict[str, object]:
    y = x.y
    fields = {}
    for c in [*INPUTS, "ticker"]:
        m = x[c].isna()
        fields[c] = {
            "missing_pos_pct": pct(m[y].mean()), "missing_neg_pct": pct(m[~y].mean()),
            "rate_when_missing_pct": pct(y[m].mean()) if m.any() else None,
            "rate_when_present_pct": pct(y[~m].mean()) if (~m).any() else None,
        }
    def table(key: pd.Series) -> dict[str, object]:
        return {str(k): counts(g) for k, g in x.groupby(key, observed=True)}

    n_missing = x[INPUTS].isna().sum(axis=1)
    division = pd.cut(
        x.sic, [0, 999, 1499, 1799, 3999, 4999, 5199, 5999, 8999, 9999],
        labels=["agriculture", "mining and oil", "construction", "manufacturing",
                "transport and utilities", "wholesale", "retail", "services", "other"])
    major = x.sic // 100
    top = x.groupby(major).y.sum().sort_values(ascending=False).head(8)
    return {
        "fields": fields,
        "rank_auc_of_missing_count": auc(n_missing, y),
        "rank_auc_of_ticker_missing": auc(x.ticker.isna().astype(int), y),
        "rank_auc_of_total_assets_small": auc(-x.total_assets, y),
        "by_missing_core_count": table(x[CORE].isna().sum(axis=1)),
        "by_sector": table(division),
        "top_sic_major_groups_by_positives": {
            str(int(k)): {"positives": int(v), "rate_pct": pct(x[major == k].y.mean())}
            for k, v in top.items()},
        "by_filing_year": table(x.year),
        "by_total_assets_quintile": table(pd.qcut(x.total_assets, 5,
                                                  labels=["q1", "q2", "q3", "q4", "q5"])),
    }


def quality(x: pd.DataFrame) -> dict[str, object]:
    def share(mask: pd.Series, base: pd.Series) -> dict[str, object]:
        return {"rows": int((mask & base).sum()), "of": int(base.sum()),
                "pct": pct((mask & base).sum() / base.sum())}

    def has(*cols: str) -> pd.Series:
        return x[list(cols)].notna().all(axis=1)

    ta = x.total_assets
    eq_gap = (ta - x.total_liabilities - x.stockholders_equity).abs() / ta
    gp_gap = (x.revenue - x.cost_of_revenue - x.gross_profit).abs() / x.revenue.abs()
    prev = x.sort_values(["cik", "period_end_date"]).groupby("cik").total_assets.shift()
    jump = (ta / prev.reindex(x.index)).where(prev.reindex(x.index) > 0)
    checks = {
        "assets_differ_from_liabilities_plus_equity_over_1pct": share(
            eq_gap > 0.01, has("total_liabilities", "stockholders_equity")),
        "assets_differ_from_liabilities_plus_equity_over_10pct": share(
            eq_gap > 0.10, has("total_liabilities", "stockholders_equity")),
        "current_assets_exceed_total_assets": share(x.current_assets > ta * 1.001,
                                                    has("current_assets")),
        "cash_exceeds_current_assets": share(
            x.cash_and_equivalents > x.current_assets * 1.001,
            has("cash_and_equivalents", "current_assets")),
        "current_liabilities_exceed_total_liabilities": share(
            x.current_liabilities > x.total_liabilities * 1.001,
            has("current_liabilities", "total_liabilities")),
        "gross_profit_identity_off_over_1pct": share(
            gp_gap > 0.01, has("revenue", "cost_of_revenue", "gross_profit")),
        "negative_revenue": share(x.revenue < 0, has("revenue")),
        "zero_revenue": share(x.revenue == 0, has("revenue")),
        "total_assets_under_100k_usd": share(ta < 1e5, has("total_assets")),
        "total_assets_changed_100x_or_more_year_on_year": share(
            (jump >= 100) | (jump <= 0.01), jump.notna()),
        "total_debt_equals_long_term_debt": share(
            x.total_debt == x.long_term_debt, has("total_debt", "long_term_debt")),
        "capex_negative": share(x.capex < 0, has("capex")),
    }
    for col in ("accounts_receivable", "inventory", "total_liabilities", "current_assets"):
        checks[f"negative_{col}"] = share(x[col] < 0, has(col))
    ratios = {}
    for col in ("current_ratio", "debt_to_equity", "roa", "gross_margin", "net_margin"):
        v = x[col].dropna()
        ratios[col] = {"p1": float(v.quantile(0.01)), "median": float(v.median()),
                       "p99": float(v.quantile(0.99)), "max_abs": float(v.abs().max())}
    complete = x[CORE].notna().all(axis=1)
    return {"checks": checks, "stored_ratios": ratios,
            "complete_core_seven": {"all": counts(x[complete]), "incomplete": counts(x[~complete])}}


def main() -> None:
    results, sample = HERE / "audit-results.json", HERE / "sec-sample.csv"
    if results.exists() or sample.exists():
        raise SystemExit("outputs exist; not overwritten")
    a, x, steps = build()
    payload = {
        "files_sha256": {p: hashlib.sha256((RAW / f"{p}.parquet").read_bytes()).hexdigest()
                         for p in PARTS},
        "exclusion_steps": steps,
        "subset": counts(x),
        "relabelled_against_publisher": {
            "publisher_true_now_false": int(((x.target_bankrupt_1y == True) & ~x.y).sum()),  # noqa: E712
            "publisher_false_now_true": int(((x.target_bankrupt_1y == False) & x.y).sum()),  # noqa: E712
        },
        "splits": splits(x),
        "health": health(x, a),
        "missing_and_sector": missing_and_sector(x),
        "quality": quality(x),
    }
    results.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    pos = (x[x.y].drop_duplicates("cik")
           .sample(n=16, random_state=SEED)
           .sort_values("bankruptcy_date"))
    pos[["cik", "company_name", "filing_date", "bankruptcy_date", "bankruptcy_chapter"]].to_csv(
        sample, index=False, date_format="%Y-%m-%d")
    print(json.dumps({k: payload[k] for k in ("exclusion_steps", "subset",
                                              "relabelled_against_publisher", "splits", "health")}))
    m = payload["missing_and_sector"]
    print(json.dumps(m))
    print(json.dumps(payload["quality"]))
    print(sample.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
