"""How many positives each labelling rule gives on OpenFundex annual statements. Trains nothing.

    python -B <this folder>/expansion_counts.py      (project .venv, from the repository root)

Writes expansion-counts.json once.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
AUDIT = HERE.parent / "deeper-audit"
sys.path.insert(0, str(AUDIT))
from audit_openfundex import CUTS, RAW  # noqa: E402

ZANE = HERE / "candidate-data" / "us-bankruptcy-dataset"
#: SEC review errors found on 2026-12-05 by comparing with the new event list: subsidiaries only
LATER_FOUND_WRONG = {1031296, 1623595, 1281774}
EVENTS_KNOWN_TO = pd.Timestamp("2026-06-30")


def main() -> None:
    out = HERE / "expansion-counts.json"
    if out.exists():
        raise SystemExit("output exists; not overwritten")
    a = pd.concat([pd.read_parquet(RAW / f"{p}.parquet")
                   for p in ("train", "validation", "test", "recent")], ignore_index=True)
    for c in ("filing_date", "period_end_date", "bankruptcy_date"):
        a[c] = pd.to_datetime(a[c])
    lag = (a.filing_date - a.period_end_date).dt.days
    x = a[(a.fiscal_quarter == "FY") & lag.between(0, 183) & a.sic.notna()
          & ~a.sic.between(6000, 6999) & (a.total_assets > 0)]
    x = x.sort_values(["cik", "period_end_date", "filing_date"]).drop_duplicates(
        ["cik", "period_end_date"])

    ev = pd.read_parquet(ZANE / "bankruptcy_events.parquet")
    ev["cik"], ev["event_date"] = ev.cik.astype("int64"), pd.to_datetime(ev.event_date)
    verdicts = pd.read_csv(AUDIT / "sec-verification-all.csv", parse_dates=[
        "dataset_bankruptcy_date"])
    confirmed = verdicts[(verdicts.verdict == "confirmed")
                         & ~verdicts.cik.isin(LATER_FOUND_WRONG)]
    new = {c: sorted(g) for c, g in ev.groupby("cik").event_date}
    old = {r.cik: [r.dataset_bankruptcy_date] for r in confirmed.itertuples()}
    union = {c: sorted(set(new.get(c, []) + old.get(c, []))) for c in {*new, *old}}
    #: companies whose OpenFundex label was rejected or never reviewed, and that no source confirms
    doubtful = set(a.cik[a.bankruptcy_date.notna()]) - set(union)

    result: dict[str, object] = {
        "annual_statements_rows": len(x), "companies": int(x.cik.nunique()),
        "companies_with_a_dated_label_but_no_confirmed_event": len(doubtful),
    }
    for name, events in (("new_event_list_only", new), ("union_with_sec_review", union)):
        first = pd.Series({c: d[0] for c, d in events.items()})
        g = x[~x.cik.isin(doubtful)].copy()
        event = g.cik.map(first)
        # stop at the first known petition; keep only fully observable one-year windows
        g = g[~(event <= g.filing_date) & (g.filing_date + pd.Timedelta(days=365)
                                           <= EVENTS_KNOWN_TO)].copy()
        gap = (g.cik.map(first) - g.filing_date).dt.days
        g["y"] = (gap > 0) & (gap <= 365)
        entry: dict[str, object] = {
            "rows": len(g), "companies": int(g.cik.nunique()),
            "positive_companies": int(g.cik[g.y].nunique()),
        }
        for split, (lo, hi) in zip(("train", "validation", "test"), CUTS["B"], strict=True):
            part = g[g.filing_date.between(lo, hi)]
            entry[split] = {"rows": len(part),
                            "positive_companies": int(part.cik[part.y].nunique())}
        later = g[g.filing_date > "2025-03-31"]
        entry["filed_after_used_test"] = {
            "rows": len(later), "positives": int(later.y.sum()),
            "last_filing": str(later.filing_date.max().date())}
        result[name] = entry
    absent = set(ev.cik) - set(a.cik)
    result["event_companies_with_no_statement_here"] = {
        "companies": len(absent),
        "events_2009_onwards": int(ev[ev.cik.isin(absent) & (ev.event_date >= "2009-01-01")]
                                   .cik.nunique()),
    }
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
