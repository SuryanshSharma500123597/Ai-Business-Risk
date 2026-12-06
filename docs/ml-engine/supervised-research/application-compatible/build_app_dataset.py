"""Cut the final-v1 dataset down to what the application can supply. Trains nothing; writes once.

    python -B <this folder>/build_app_dataset.py     (project .venv, from the repository root)

Same rows, labels, dates and exclusions as final-v1. Columns the application cannot supply are not
written at all, and the kept ones take the application's field names. final-v1 is only read.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from app_model import CURRENT, PREVIOUS, RAW_COLUMNS

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SOURCE = ROOT / "data" / "processed" / "supervised" / "final-v1"
OUT = ROOT / "data" / "processed" / "supervised" / "application-compatible-v1"
#: application field -> research column
FIELD_MAP = {
    "total_assets": "total_assets", "current_assets": "current_assets",
    "cash": "cash_and_equivalents", "receivables": "accounts_receivable",
    "inventory": "inventory", "total_liabilities": "total_liabilities",
    "current_liabilities": "current_liabilities", "payables": "accounts_payable",
    "lt_debt": "long_term_debt", "equity": "stockholders_equity", "revenue": "revenue",
    "interest_expense": "interest_expense", "ocf": "operating_cash_flow", "capex": "capex",
}
IDS = ("cik", "family", "adsh", "period_end_date", "filing_date")
OUTCOMES = ("label_status", "y", "y_strict", "petition_used")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def app_sector(sic: pd.Series) -> pd.Series:
    """The application offers three sectors; any other industry gets none of them."""
    out = pd.Series(None, index=sic.index, dtype="object")
    out[sic.between(2000, 3999)] = "manufacturing"
    out[sic.between(5200, 5999)] = "retail"
    out[sic.between(7000, 8999)] = "services_saas"
    return out


def reduce(source: pd.DataFrame, keep: tuple[str, ...]) -> pd.DataFrame:
    out = source[list(keep)].copy()
    for app, research in FIELD_MAP.items():
        out[app] = source[research].astype("float64")
    for app in PREVIOUS:
        out[f"prev_{app}"] = source[f"prev_{FIELD_MAP[app]}"].astype("float64")
    out["sector"] = app_sector(source.sic)
    # amounts the application refuses when negative were already blanked in final-v1
    assert not (out[["total_assets", "revenue", "cash"]] < 0).any().any()
    return out[[*keep, *RAW_COLUMNS]]


def main() -> None:
    if (OUT / "dataset-manifest.json").exists():
        raise SystemExit("dataset exists; not overwritten")
    assert set(FIELD_MAP) == set(CURRENT)
    manifest = json.loads((SOURCE / "dataset-manifest.json").read_text())
    for name in ("model-dataset.parquet", "future-cohort.parquet"):
        if sha(SOURCE / name) != manifest["sha256"][name]:
            raise SystemExit(f"final-v1 {name} differs from its manifest")
    development = pd.read_parquet(SOURCE / "model-dataset.parquet")
    future = pd.read_parquet(SOURCE / "future-cohort.parquet")
    d = reduce(development, (*IDS, *OUTCOMES))
    f = reduce(future, IDS)
    assert len(d) == len(development) and np.array_equal(
        d.y.fillna(-1).to_numpy(), development.y.fillna(-1).to_numpy())
    OUT.mkdir(parents=True, exist_ok=True)
    d.to_parquet(OUT / "model-dataset.parquet", index=False)
    f.to_parquet(OUT / "future-cohort.parquet", index=False)
    (OUT / ".gitignore").write_text("*.parquet\n", encoding="utf-8")
    modelled = d[d.label_status.isin(["positive", "negative"])]
    result = {
        "dataset_version": "application-compatible-v1", "derived_from": "final-v1",
        "rows": len(d), "modelled_rows": len(modelled),
        "companies": int(modelled.cik.nunique()), "bankruptcies": int(modelled.y.sum()),
        "future_cohort_rows": len(f), "field_map": FIELD_MAP,
        "blank_share_modelled": {c: round(float(modelled[c].isna().mean()), 4)
                                 for c in RAW_COLUMNS},
        "sector_counts_modelled": {str(k): int(v) for k, v in
                                   modelled.sector.fillna("none of the three").value_counts()
                                   .items()},
        "source_sha256": {n: manifest["sha256"][n] for n in
                          ("model-dataset.parquet", "future-cohort.parquet")},
        "sha256": {p.name: sha(p) for p in sorted(OUT.glob("*.parquet"))},
    }
    (OUT / "dataset-manifest.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
