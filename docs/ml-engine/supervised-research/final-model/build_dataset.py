"""Build the versioned research dataset (final-v1). Trains and scores nothing; writes once.

    python -B <this folder>/build_dataset.py      (project .venv, from the repository root)

Reads, never changes: data/raw/openfundex, the reconciled event table, the new event list and the
earlier reviews. Writes data/processed/supervised/final-v1/.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
RESEARCH = HERE.parent
sys.path.insert(0, str(RESEARCH / "event-table"))
sys.path.insert(0, str(RESEARCH / "deeper-audit"))
sys.path.insert(0, str(HERE))
from audit_openfundex import CUTS, RAW, build, group_of  # noqa: E402
from build_table import ACCEPTED, SAME_EVENT_DAYS, ZANE, load  # noqa: E402
from distress_features import CURRENT, PREVIOUS  # noqa: E402
from label_updates import NEW_PETITIONS  # noqa: E402

OUT = ROOT / "data" / "processed" / "supervised" / "final-v1"
HORIZON = pd.Timedelta(days=365)
DEVELOPMENT_END = pd.Timestamp("2025-03-31")
FUTURE = (pd.Timestamp("2025-04-01"), pd.Timestamp("2026-03-31"))
EVENTS_KNOWN_TO = pd.Timestamp("2026-06-30")
#: columns that cannot exceed total assets
PARTS_OF_ASSETS = (
    "current_assets", "cash_and_equivalents", "accounts_receivable", "inventory",
    "property_plant_equipment", "goodwill", "intangible_assets",
)
NEVER_NEGATIVE = (*PARTS_OF_ASSETS, "total_liabilities", "current_liabilities",
                  "accounts_payable", "long_term_debt", "revenue", "interest_expense")
#: kept only so the effect of the source defect can be measured; never model inputs
UNRELIABLE = ("net_income", "operating_income")
IDENTICAL = ("period_end_date", "total_assets", "net_income", "stockholders_equity",
             "current_assets")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def claim_class(status: str, note: str) -> str:
    """accepted | unknown | competing (failed outside the definition) | not_an_event."""
    note = note.lower()
    if status in ACCEPTED:
        return "accepted"
    if status in ("single_source_unverified", "unresolved"):
        return "unknown"
    if status == "foreign_proceeding":
        return "not_an_event" if "parent" in note else "competing"
    if status == "not_a_petition_date":
        return "not_an_event"
    if any(w in note for w in ("subsidiar", "sponsor", "parent", "affiliate", "mislabelled",
                               "reports something else")):
        return "not_an_event"
    if any(w in note for w in ("receiver", "conservator", "custodian", "assignment")):
        return "competing"
    raise ValueError(f"unclassified claim: {status} / {note}")


def register() -> pd.DataFrame:
    """Version 2 of the label register: the reconciled table plus this task's readings."""
    t = pd.read_csv(RESEARCH / "event-table" / "bankruptcy-events.csv").fillna({"note": ""})
    t["petition_date"] = pd.to_datetime(t.petition_date)
    t["v1_status"] = t.status
    t["evidence"] = ""
    for cik, (date, url, text) in NEW_PETITIONS.items():
        day = pd.Timestamp(date)
        hit = (t.cik == cik) & (t.petition_date.isna()
                                | ((t.petition_date - day).abs().dt.days <= SAME_EVENT_DAYS))
        if not hit.any():
            raise ValueError(f"no register row to update for {cik}")
        t.loc[hit, ["status", "petition_date", "note", "evidence"]] = ["petition_read", day,
                                                                       text, url]
    # an undated claim adds nothing where the company already has an accepted petition
    has_accepted = set(t.cik[t.status.isin(ACCEPTED)])
    t = t[~(t.petition_date.isna() & t.cik.isin(has_accepted))].copy()

    ev = pd.read_parquet(ZANE / "bankruptcy_events.parquet")
    ev["cik"] = ev.cik.astype("int64")
    urls = {(c, pd.Timestamp(d)): u for c, d, u in
            zip(ev.cik, pd.to_datetime(ev.event_date), ev.source_url, strict=True)}
    for i, r in t[t.evidence == ""].iterrows():
        listed = pd.notna(r.new_list_date)
        url = urls.get((r.cik, pd.Timestamp(r.new_list_date))) if listed else None
        if url is None:
            day = "" if pd.isna(r.petition_date) else (
                r.petition_date + pd.Timedelta(days=60)).strftime("%Y%m%d")
            url = ("https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany"
                   f"&CIK={r.cik}&type=8-K&dateb={day}")
        t.loc[i, "evidence"] = url
    t["claim_class"] = [claim_class(s, n) for s, n in zip(t.status, t.note, strict=True)]
    return t.sort_values(["cik", "petition_date"]).reset_index(drop=True)


def clean(f: pd.DataFrame, log: dict[str, int]) -> pd.DataFrame:
    """Blank values that cannot be true. Uses only the row itself."""
    f = f.copy()
    for column in NEVER_NEGATIVE:
        bad = f[column] < 0
        log[f"negative_{column}"] = int(bad.sum())
        f.loc[bad, column] = np.nan
    for column in PARTS_OF_ASSETS:
        bad = f[column] > f.total_assets * 1.001
        log[f"{column}_above_total_assets"] = int(bad.sum())
        f.loc[bad, column] = np.nan
    bad = f.shares_outstanding <= 0
    log["shares_not_positive"] = int(bad.sum())
    f.loc[bad, "shares_outstanding"] = np.nan
    return f


def families(f: pd.DataFrame) -> tuple[dict[int, int], pd.Series]:
    """Companies that file identical statements (parent and co-registrant) form one family."""
    parent: dict[int, int] = {}

    def root(c: int) -> int:
        while parent.setdefault(c, c) != c:
            c = parent[c] = parent[parent[c]]
        return c

    known = f.dropna(subset=["net_income", "stockholders_equity"])
    known = known[known.total_assets > 1e6]
    duplicate = pd.Series(False, index=f.index)
    for _, g in known.groupby(list(IDENTICAL), dropna=False):
        if g.cik.nunique() < 2:
            continue
        members = sorted(g.cik)
        for other in members[1:]:
            a, b = root(members[0]), root(other)
            parent[max(a, b)] = min(a, b)
        duplicate[g.index[g.cik != members[0]]] = True
    return {int(c): root(int(c)) for c in f.cik.unique()}, duplicate


def previous_year(rows: pd.DataFrame, history: pd.DataFrame) -> pd.DataFrame:
    """The annual statement ending 300-430 days earlier, filed before this one."""
    left = rows[["cik", "period_end_date", "filing_date"]].reset_index()
    right = history[["cik", "period_end_date", "filing_date", *PREVIOUS]].rename(
        columns={"period_end_date": "prev_period_end", "filing_date": "prev_filing_date",
                 **{c: f"prev_{c}" for c in PREVIOUS}})
    m = left.merge(right, on="cik")
    gap = (m.period_end_date - m.prev_period_end).dt.days
    m = m[gap.between(300, 430) & (m.prev_filing_date < m.filing_date)]
    m = m.assign(off=((m.period_end_date - m.prev_period_end).dt.days - 365).abs())
    m = m.sort_values(["index", "off"]).drop_duplicates("index").set_index("index")
    return m[["prev_period_end", "prev_filing_date", *(f"prev_{c}" for c in PREVIOUS)]]


def label(rows: pd.DataFrame, reg: pd.DataFrame) -> pd.DataFrame:
    by_class: dict[str, dict[int, list[pd.Timestamp]]] = {}
    for name in ("accepted", "unknown", "competing"):
        part = reg[(reg.claim_class == name) & reg.petition_date.notna()]
        by_class[name] = {int(c): sorted(g) for c, g in part.groupby("cik").petition_date}
    undated = set(reg.cik[(reg.claim_class == "unknown") & reg.petition_date.isna()])
    status, y, y_strict, event = [], [], [], []
    for cik, filed in zip(rows.cik, rows.filing_date, strict=True):
        end = filed + HORIZON
        accepted = by_class["accepted"].get(cik, [])
        unknown = by_class["unknown"].get(cik, [])
        competing = by_class["competing"].get(cik, [])
        first = accepted[0] if accepted else None
        value: float = np.nan
        strict: float = np.nan
        used = pd.NaT
        if first is not None and first <= filed:
            name = "excluded_post_petition"
        elif any(d <= filed for d in competing):
            name = "excluded_post_distress"
        elif cik in undated or any(d <= filed for d in unknown):
            name = "excluded_unknown_history"
        elif filed > FUTURE[1]:
            name = "excluded_after_future_cohort"
        elif filed >= FUTURE[0]:
            name = "reserved_future"  # no outcome is attached to these rows
        elif first is not None and first <= end:
            name, value, strict, used = "positive", 1.0, 1.0, first
        elif any(filed < d <= end for d in unknown):
            name = "excluded_unknown_window"
        elif any(filed < d <= end for d in competing):
            name, strict = "excluded_competing_window", 0.0
        elif end > EVENTS_KNOWN_TO:
            name = "excluded_not_observable"
        else:
            name, value, strict = "negative", 0.0, 0.0
        status.append(name)
        y.append(value)
        y_strict.append(strict)
        event.append(used)
    return rows.assign(label_status=status, y=y, y_strict=y_strict, petition_used=event)


def against_original(data: pd.DataFrame, reg: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    """What changed relative to the labels of the finished experiment, split by split."""
    review = pd.read_csv(RESEARCH / "deeper-audit" / "sec-verification-all.csv")
    old = build()[1]
    old = old[~old.cik.isin(review.cik[review.verdict != "confirmed"])]
    new = data[["cik", "period_end_date", "filing_date", "label_status", "y"]]
    m = old[["cik", "company_name", "period_end_date", "filing_date", "y"]].rename(
        columns={"y": "original_y"}).merge(
        new, on=["cik", "period_end_date", "filing_date"], how="left")
    m["label_status"] = m.label_status.fillna("removed_duplicate_statement")
    changed = m[((m.original_y) & (m.label_status != "positive"))
                | ((~m.original_y) & (m.label_status != "negative"))].copy()
    notes = reg.sort_values("petition_date").groupby("cik").apply(
        lambda g: " | ".join(
            f"{'' if pd.isna(d) else d.date()} {s}{': ' + n if n else ''}"
            for d, s, n in zip(g.petition_date, g.status, g.note, strict=True)),
        include_groups=False)
    source = reg.sort_values("petition_date").groupby("cik").evidence.agg(" ".join)
    changed["reason"] = changed.cik.map(notes).fillna("")
    changed["sources"] = changed.cik.map(source).fillna("")
    impact: dict[str, Any] = {}
    for title, grouped in (("temporal", False), ("company_separated", True)):
        for split, (lo, hi) in zip(("train", "validation", "test"), CUTS["B"], strict=True):
            part = m[m.filing_date.between(lo, hi)]
            if grouped:
                part = part[part.cik.map(group_of) == split]
            impact[f"{title}_{split}"] = {
                "original_rows": len(part), "original_positives": int(part.original_y.sum()),
                "positive_no_longer": int((part.original_y
                                           & (part.label_status != "positive")).sum()),
                "negative_now_positive": int((~part.original_y
                                              & (part.label_status == "positive")).sum()),
                "rows_now_excluded": int((~part.label_status.isin(
                    ["positive", "negative"])).sum()),
            }
    before = set(old.cik[old.y])
    after = set(data.cik[data.label_status == "positive"])
    impact["bankrupt_companies"] = {
        "original": len(before), "version_2": len(after), "removed": len(before - after),
        "added": len(after - before), "kept": len(before & after),
        "removed_ciks": sorted(int(c) for c in before - after),
        "added_ciks": sorted(int(c) for c in after - before),
    }
    return changed.sort_values(["cik", "filing_date"]), impact


def main() -> None:
    if (OUT / "dataset-manifest.json").exists():
        raise SystemExit("final-v1 exists; not overwritten")
    OUT.mkdir(parents=True, exist_ok=True)
    full, _, _ = load()
    reg = register()
    log: dict[str, int] = {}
    steps: list[tuple[str, int, int]] = []

    def step(name: str, f: pd.DataFrame) -> pd.DataFrame:
        steps.append((name, len(f), int(f.cik.nunique())))
        return f

    x = step("all full rows", full)
    x = step("annual (FY) only", x[x.fiscal_quarter == "FY"])
    history = x.sort_values(["cik", "period_end_date", "filing_date"]).drop_duplicates(
        ["cik", "period_end_date"])
    lag = (x.filing_date - x.period_end_date).dt.days
    x = step("filed 0-183 days after period end", x[lag.between(0, 183)])
    x = step("first filing per company and period",
             x.sort_values(["cik", "period_end_date", "filing_date"]).drop_duplicates(
                 ["cik", "period_end_date"]))
    x = step("non-financial with a SIC code", x[x.sic.notna() & ~x.sic.between(6000, 6999)])
    x = step("total assets positive", x[x.total_assets > 0])
    x = x.reset_index(drop=True)
    family, duplicate = families(x)
    x = step("identical co-registrant statements removed", x[~duplicate]).reset_index(drop=True)
    x = clean(x, log)
    history = clean(history, {})
    x = x.join(previous_year(x, history))
    x["family"] = x.cik.map(family)
    x = label(x, reg)

    ids = ["cik", "family", "company_name", "adsh", "sic", "period_end_date", "filing_date",
           "prev_period_end", "prev_filing_date"]
    raw = [*CURRENT, *(f"prev_{c}" for c in PREVIOUS)]
    x = x.assign(**{f"unreliable_{c}": x[c] for c in UNRELIABLE})
    usable = x[x.filing_date <= DEVELOPMENT_END]
    development = usable[usable.label_status.isin(
        ["positive", "negative", "excluded_competing_window"])]
    development = development[[*ids, *raw, *(f"unreliable_{c}" for c in UNRELIABLE),
                               "label_status", "y", "y_strict", "petition_used"]]
    future = x[x.label_status == "reserved_future"][[*ids, *raw]]

    changed, impact = against_original(x, reg)
    reg.to_csv(OUT / "label-register-v2.csv", index=False)
    changed.to_csv(OUT / "label-corrections.csv", index=False)
    x[["cik", "period_end_date", "filing_date", "label_status"]].to_csv(
        OUT / "row-status.csv", index=False)
    development.sort_values(["filing_date", "cik"]).to_parquet(
        OUT / "model-dataset.parquet", index=False)
    future.sort_values(["filing_date", "cik"]).to_parquet(
        OUT / "future-cohort.parquet", index=False)
    (OUT / ".gitignore").write_text("*.parquet\nrow-status.csv\n", encoding="utf-8")

    modelled = development[development.label_status != "excluded_competing_window"]
    positive = modelled[modelled.y == 1]
    manifest = {
        "dataset_version": "final-v1",
        "target": "own US chapter 7/11 petition within 365 days after the annual filing date",
        "development_filings": [str(development.filing_date.min().date()),
                                str(DEVELOPMENT_END.date())],
        "future_cohort_filings": [str(d.date()) for d in FUTURE],
        "events_assumed_known_to": str(EVENTS_KNOWN_TO.date()),
        "steps": [{"step": s, "rows": r, "companies": c} for s, r, c in steps],
        "values_blanked": {k: v for k, v in log.items() if v},
        "row_status_up_to_2025_03": {
            str(k): int(v) for k, v in usable.label_status.value_counts().items()},
        "modelled": {
            "rows": len(modelled), "companies": int(modelled.cik.nunique()),
            "families": int(modelled.family.nunique()),
            "positive_rows": int(modelled.y.sum()),
            "negative_rows": int((modelled.y == 0).sum()),
            "bankrupt_companies": int(positive.cik.nunique()),
            "bankrupt_families": int(positive.family.nunique()),
            "distinct_petitions": int(positive.drop_duplicates(
                ["family", "petition_used"]).shape[0]),
            "with_previous_year": int(modelled.prev_total_assets.notna().sum()),
        },
        "competing_event_rows_kept_for_sensitivity": int(
            (development.label_status == "excluded_competing_window").sum()),
        "future_cohort": {"rows": len(future), "companies": int(future.cik.nunique())},
        "register": {
            "rows": len(reg), "companies": int(reg.cik.nunique()),
            "claim_class": {str(k): int(v) for k, v in reg.claim_class.value_counts().items()},
            "companies_with_an_accepted_petition": int(
                reg.cik[reg.claim_class == "accepted"].nunique()),
        },
        "change_from_original_experiment": impact,
        "sha256": {
            **{f"openfundex/{p}.parquet": sha(RAW / f"{p}.parquet")
               for p in ("train", "validation", "test", "recent")},
            "event-table/bankruptcy-events.csv": sha(
                RESEARCH / "event-table" / "bankruptcy-events.csv"),
            **{p.name: sha(p) for p in sorted(OUT.glob("*.parquet"))},
            "label-register-v2.csv": sha(OUT / "label-register-v2.csv"),
        },
    }
    (OUT / "dataset-manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in manifest.items() if k != "sha256"}))


if __name__ == "__main__":
    main()
