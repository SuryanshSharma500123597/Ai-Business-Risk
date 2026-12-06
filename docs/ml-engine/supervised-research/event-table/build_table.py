"""Reconcile the three bankruptcy sources into one event table. Trains and scores nothing.

    python -B <this folder>/build_table.py      (project .venv, from the repository root)

Writes bankruptcy-events.csv and event-counts.json once; existing outputs are never overwritten.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
from verdicts import FOREIGN, IMPRECISE, NOT_OWN, PETITION, UNRESOLVED

HERE = Path(__file__).resolve().parent
AUDIT = HERE.parent / "deeper-audit"
sys.path.insert(0, str(AUDIT))
from audit_openfundex import CUTS, RAW  # noqa: E402
from sec_verdicts import NOT_REGISTRANT  # noqa: E402

ZANE = HERE.parent / "dataset-expansion" / "candidate-data" / "us-bankruptcy-dataset"
SAME_EVENT_DAYS = 60
EVENTS_KNOWN_TO = pd.Timestamp("2026-06-30")
ACCEPTED = ("petition_read", "petition_earlier_review", "petition_two_sources")


def load() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    a = pd.concat([pd.read_parquet(RAW / f"{p}.parquet")
                   for p in ("train", "validation", "test", "recent")], ignore_index=True)
    for c in ("filing_date", "period_end_date", "bankruptcy_date"):
        a[c] = pd.to_datetime(a[c])
    ev = pd.read_parquet(ZANE / "bankruptcy_events.parquet")
    ev["cik"], ev["event_date"] = ev.cik.astype("int64"), pd.to_datetime(ev.event_date)
    review = pd.read_csv(AUDIT / "sec-verification-all.csv")
    return a, ev, review


def near(x: pd.Timestamp, y: pd.Timestamp) -> bool:
    return abs((x - y).days) <= SAME_EVENT_DAYS


def company_rows(cik: int, of: pd.Timestamp | None, new: pd.DataFrame,
                 earlier: str | None) -> list[dict[str, object]]:
    """One row per claimed or confirmed petition of one company."""
    clusters: list[dict[str, object]] = [
        {"date": pd.Timestamp(d), "read": True} for d in PETITION.get(cik, [])]
    claims = [("openfundex", of, None)] if of is not None else []
    claims += [("new_list", r.event_date, r.chapter) for r in new.itertuples()]
    for source, date, chapter in claims:
        if pd.isna(date) and cik in PETITION:
            continue  # an undated claim adds nothing to a petition already read
        hit = next((c for c in clusters if pd.notna(date) and pd.notna(c["date"])
                    and near(c["date"], date)), None)
        if hit is None:
            hit = {"date": date, "read": False}
            clusters.append(hit)
        hit.setdefault(source, date)
        if pd.notna(chapter):
            hit["chapter"] = str(chapter)

    rows = []
    for c in clusters:
        in_of, in_new = "openfundex" in c, "new_list" in c
        # the date shown: read from the filing, else the new list's petition date, else OpenFundex
        date = c["date"] if c["read"] else c.get("new_list", c.get("openfundex"))
        rejected = FOREIGN.get(cik) or NOT_OWN.get(cik) or NOT_REGISTRANT.get(cik)
        concerns_claim = in_of or (of is None)
        note = ""
        if c["read"]:
            status, note = "petition_read", IMPRECISE.get(cik, "")
        elif cik in PETITION and not (in_of and in_new):
            status = "not_a_petition_date" if not in_new else "single_source_unverified"
        elif c.get("chapter") == "15":
            status, note = "foreign_proceeding", "US chapter 15 recognition case"
        elif rejected and concerns_claim:
            status = "foreign_proceeding" if cik in FOREIGN else "not_own_petition"
            note = rejected
        elif cik in UNRESOLVED and concerns_claim:
            status, note = "unresolved", UNRESOLVED[cik]
        elif earlier == "confirmed" and in_of:
            status = "petition_earlier_review"
        elif in_of and in_new:
            status = "petition_two_sources"
        else:
            status = "single_source_unverified"
        rows.append({
            "cik": cik, "petition_date": None if pd.isna(date) else date.date(),
            "status": status,
            "openfundex_date": c["openfundex"].date() if in_of else None,
            "new_list_date": None if not in_new or pd.isna(c["new_list"])
            else c["new_list"].date(),
            "new_list_chapter": c.get("chapter"), "earlier_review": earlier if in_of else None,
            "note": note,
        })
    return rows


def counts(a: pd.DataFrame, table: pd.DataFrame) -> dict[str, object]:
    """Positive companies on annual statements under the reconciled labels."""
    lag = (a.filing_date - a.period_end_date).dt.days
    x = a[(a.fiscal_quarter == "FY") & lag.between(0, 183) & a.sic.notna()
          & ~a.sic.between(6000, 6999) & (a.total_assets > 0)]
    x = x.sort_values(["cik", "period_end_date", "filing_date"]).drop_duplicates(
        ["cik", "period_end_date"])
    t = table.assign(d=pd.to_datetime(table.petition_date))
    accepted = t[t.status.isin(ACCEPTED) & t.d.notna()].groupby("cik").d.min()
    unverified = t[(t.status == "single_source_unverified") & t.d.notna()].groupby(
        "cik").d.min()
    doubtful = set(t.cik[t.status.isin(
        ("not_own_petition", "foreign_proceeding", "unresolved"))]) - set(accepted.index)
    doubtful |= set(t.cik[t.d.isna()])
    g = x[~x.cik.isin(doubtful)]
    window_end = g.filing_date + pd.Timedelta(days=365)
    first, unsure = g.cik.map(accepted), g.cik.map(unverified)
    keep = ~(first <= g.filing_date) & (window_end <= EVENTS_KNOWN_TO)
    # an unverified petition makes the row unknown, unless a confirmed one settles it first
    unknown = (unsure <= window_end) & ~(first <= unsure)
    dropped_unknown = int((keep & unknown).sum())
    g = g[keep & ~unknown].copy()
    gap = (g.cik.map(accepted) - g.filing_date).dt.days
    g["y"] = (gap > 0) & (gap <= 365)
    out: dict[str, object] = {
        "rows": len(g), "companies": int(g.cik.nunique()), "positive_rows": int(g.y.sum()),
        "positive_companies": int(g.cik[g.y].nunique()),
        "companies_excluded_as_doubtful": int(x.cik[x.cik.isin(doubtful)].nunique()),
        "rows_dropped_as_unknown": dropped_unknown,
    }
    for split, (lo, hi) in zip(("train", "validation", "test"), CUTS["B"], strict=True):
        part = g[g.filing_date.between(lo, hi)]
        out[split] = {"rows": len(part), "positive_companies": int(part.cik[part.y].nunique())}
    later = g[g.filing_date > "2025-03-31"]
    out["filed_after_used_test"] = {"rows": len(later), "positive_rows": int(later.y.sum())}
    return out


def main() -> None:
    table_path, counts_path = HERE / "bankruptcy-events.csv", HERE / "event-counts.json"
    if table_path.exists() or counts_path.exists():
        raise SystemExit("output exists; not overwritten")
    a, ev, review = load()
    of = a[a.bankruptcy_date.notna()].groupby("cik").bankruptcy_date.min()
    earlier = dict(zip(review.cik, review.verdict, strict=True))
    names = a.drop_duplicates("cik", keep="last").set_index("cik").company_name.to_dict()
    petitioner = ev.drop_duplicates("cik").set_index("cik").petitioner_name.to_dict()
    rows: list[dict[str, object]] = []
    for cik in sorted(set(of.index) | set(ev.cik) | set(PETITION)):
        new = ev[ev.cik == cik].sort_values("event_date")
        rows += company_rows(int(cik), of.get(cik), new, earlier.get(cik))
    table = pd.DataFrame(rows)
    table.insert(1, "company", [names.get(c, petitioner.get(c)) for c in table.cik])
    table.insert(2, "in_openfundex_files", table.cik.isin(set(a.cik)))
    table = table.sort_values(["cik", "petition_date"], na_position="last")
    table.to_csv(table_path, index=False)
    result = {
        "rows": len(table), "companies": int(table.cik.nunique()),
        "by_status": {str(k): int(v) for k, v in table.status.value_counts().items()},
        "companies_with_an_accepted_petition": int(
            table.cik[table.status.isin(ACCEPTED)].nunique()),
        "openfundex_dates_by_status": {
            str(k): int(v) for k, v in
            table[table.openfundex_date.notna()].status.value_counts().items()},
        "annual_statement_labels": counts(a, table),
    }
    counts_path.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
