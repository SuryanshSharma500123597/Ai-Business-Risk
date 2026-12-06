"""Verify the local datasets and measure their data-quality and leakage indicators.

    python -m backend.external_data.supervised.audit_datasets

Read-only on every data file. Writes aggregate counts and column names only (no raw values) to
data/processed/supervised/research/dataset-audit.json and refuses to overwrite it. Nothing is
cleaned in place, no label is inferred and no model is saved. V4FinBench is not opened.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import rankdata

from backend.external_data.supervised.datasets import POLISH_APP_FEATURES, REPO_ROOT, SPECS
from backend.external_data.supervised.diagnose_polish import mean_ap, near_copy_groups
from backend.external_data.uci_bankruptcy import TARGET_COLUMN, sha256_file

RAW = REPO_ROOT / "data" / "raw"
OUT = REPO_ROOT / "data" / "processed" / "supervised" / "research" / "dataset-audit.json"
KAGGLE_BANKRUPTCY = RAW / "kaggle" / "bankruptcy" / "Bankruptcy.csv"
STATEMENTS = RAW / "kaggle" / "financial statements" / "Financial Statements.csv"

#: identities that follow from the UCI Polish attribute definitions; each holds row by row
#: when the two attributes mean what the audit assumes
POLISH_IDENTITIES = {
    "Attr10 = 1 - Attr2": lambda a: (a["Attr10"], 1 - a["Attr2"]),
    "Attr17 = 1 / Attr2": lambda a: (a["Attr17"], 1 / a["Attr2"]),
    "Attr8 = Attr10 / Attr2": lambda a: (a["Attr8"], a["Attr10"] / a["Attr2"]),
    "Attr3 = (Attr4 - 1) * Attr51": lambda a: (a["Attr3"], (a["Attr4"] - 1) * a["Attr51"]),
    "Attr50 = Attr4 * Attr51 / Attr2": lambda a: (
        a["Attr50"], a["Attr4"] * a["Attr51"] / a["Attr2"]
    ),
    "Attr63 = Attr9 / Attr51": lambda a: (a["Attr63"], a["Attr9"] / a["Attr51"]),
    "Attr63 = Attr36 / Attr51": lambda a: (a["Attr63"], a["Attr36"] / a["Attr51"]),
    "Attr23 = Attr1 / Attr36": lambda a: (a["Attr23"], a["Attr1"] / a["Attr36"]),
    "Attr9 = Attr36": lambda a: (a["Attr9"], a["Attr36"]),
    "Attr62 = 365 / Attr63": lambda a: (a["Attr62"], 365 / a["Attr63"]),
    "Attr61 = 365 / Attr44": lambda a: (a["Attr61"], 365 / a["Attr44"]),
    "Attr60 = 365 / Attr20": lambda a: (a["Attr60"], 365 / a["Attr20"]),
    "Attr23 = Attr1 / Attr9": lambda a: (a["Attr23"], a["Attr1"] / a["Attr9"]),
    "Attr47 = Attr20 / (1 - Attr56)": lambda a: (a["Attr47"], a["Attr20"] / (1 - a["Attr56"])),
    "Attr32 = Attr62 / (1 - Attr56)": lambda a: (a["Attr32"], a["Attr62"] / (1 - a["Attr56"])),
    "Attr52 = Attr32": lambda a: (a["Attr52"], a["Attr32"]),
    "Attr52 = Attr32 / 365": lambda a: (a["Attr52"], a["Attr32"] / 365),
    "Attr46 - Attr40 = Attr63 / Attr61": lambda a: (
        a["Attr46"] - a["Attr40"], a["Attr63"] / a["Attr61"]
    ),
    "Attr46 = Attr4 - Attr63 / Attr60": lambda a: (
        a["Attr46"], a["Attr4"] - a["Attr63"] / a["Attr60"]
    ),
}


def identity_shares(frame: pd.DataFrame) -> dict[str, dict[str, float]]:
    """Share of comparable rows on which each identity holds within 1%."""
    out = {}
    for name, build in POLISH_IDENTITIES.items():
        with np.errstate(divide="ignore", invalid="ignore"):
            left, right = build(frame)
        both = np.isfinite(left) & np.isfinite(right) & (right != 0)
        holds = np.abs(left[both] - right[both]) <= 0.01 * np.abs(right[both])
        out[name] = {"rows": int(both.sum()), "share": round(float(holds.mean()), 4)}
    return out


def auc(y: np.ndarray, x: np.ndarray) -> float:
    positives = int(y.sum())
    negatives = len(y) - positives
    if not positives or not negatives:
        return float("nan")
    u = rankdata(x)[y == 1].sum() - positives * (positives + 1) / 2
    return float(u / (positives * negatives))


def single_feature_auc(frame: pd.DataFrame, y: np.ndarray, top: int = 10) -> dict[str, float]:
    """ROC-AUC of each column alone, either direction, on its non-missing rows."""
    scores = {}
    for name in frame.columns:
        x = frame[name].to_numpy(dtype="float64")
        known = np.isfinite(x)
        value = auc(y[known], x[known])
        if np.isfinite(value):
            scores[name] = max(value, 1 - value)
    return {k: round(scores[k], 4) for k in sorted(scores, key=scores.__getitem__)[::-1][:top]}


def outliers(frame: pd.DataFrame) -> dict[str, Any]:
    """Cells more than 10 interquartile ranges from the column median. Reported, never removed."""
    x = frame.to_numpy(dtype="float64")
    median = np.nanmedian(x, axis=0)
    iqr = np.nanpercentile(x, 75, axis=0) - np.nanpercentile(x, 25, axis=0)
    flag = (np.abs(x - median) > 10 * iqr) & (iqr > 0)
    return {
        "cells_share": round(float(flag.mean()), 4),
        "rows_with_any_share": round(float(flag.any(axis=1).mean()), 4),
        "columns_with_abs_value_over_1e6": int((np.nanmax(np.abs(x), axis=0) > 1e6).sum()),
    }


def quality(features: pd.DataFrame, y: np.ndarray | None) -> dict[str, Any]:
    """Measurements shared by every dataset. ``features`` holds numeric columns only."""
    x = features.to_numpy(dtype="float64")
    missing = np.isnan(x)
    groups = near_copy_groups(x)
    sizes = Counter(groups.tolist())
    repeated = features.duplicated(keep=False).to_numpy()
    out: dict[str, Any] = {
        "rows": int(len(features)),
        "numeric_features": int(features.shape[1]),
        "missing_cells_pct": round(float(missing.mean() * 100), 3),
        "rows_with_missing": int(missing.any(axis=1).sum()),
        "columns_over_10pct_missing": [
            n for n, share in zip(features.columns, missing.mean(axis=0), strict=True)
            if share > 0.10
        ],
        "repeated_feature_vectors_extra_rows": int(features.duplicated().sum()),
        "constant_columns": [n for n in features if features[n].nunique(dropna=False) <= 1],
        "infinite_cells": int(np.isinf(x).sum()),
        "near_copy_linked_rows": int(sum(s for s in sizes.values() if s > 1)),
        "outliers": outliers(features),
    }
    if y is None:
        return out
    counts = Counter(y.tolist())
    conflicting = 0
    if repeated.any():
        labelled = features[repeated].assign(_y=y[repeated])
        conflicting = int(
            (labelled.groupby(list(features.columns), dropna=False)["_y"].nunique() > 1).sum()
        )
    gap = missing[y == 1].mean(axis=0) - missing[y == 0].mean(axis=0)
    names = list(features.columns)
    out |= {
        "negatives": int(counts[0]),
        "positives": int(counts[1]),
        "positive_rate": round(float(y.mean()), 5),
        "conflicting_label_groups": conflicting,
        "linked_positive_rows": int(sum(int(y[i]) for i, g in enumerate(groups) if sizes[g] > 1)),
        "top_single_feature_roc_auc": single_feature_auc(features, y),
        "missing_count_roc_auc": round(auc(y, missing.sum(axis=1).astype(float)), 4)
        if missing.any() else None,
        "largest_missing_share_gaps_positive_minus_negative": {
            names[i]: round(float(gap[i]), 3) for i in np.argsort(-np.abs(gap))[:5] if gap[i] != 0
        },
    }
    return out


def read_arff(path: Path) -> pd.DataFrame:
    lines = path.read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip().lower() == "@data")
    names = [line.split()[1] for line in lines[:start] if line.lower().startswith("@attribute")]
    rows = [line.split(",") for line in lines[start + 1 :] if line.strip()]
    return pd.DataFrame(rows, columns=names).replace("?", np.nan).astype("float64")


def file_facts(path: Path) -> dict[str, Any]:
    return {
        "path": path.relative_to(REPO_ROOT).as_posix(),
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
    }


def audit_taiwanese() -> dict[str, Any]:
    spec = SPECS["uci_taiwanese"]
    frame = pd.read_csv(spec.path)
    y = frame[TARGET_COLUMN].to_numpy()
    features = frame.drop(columns=TARGET_COLUMN).rename(columns=str.strip)
    out = file_facts(spec.path) | {
        "pinned_sha256_matches": sha256_file(spec.path) == spec.sha256,
        "target": TARGET_COLUMN,
        "exact_duplicate_rows": int(frame.duplicated().sum()),
        "feature_names": list(features.columns),
    } | quality(features, y)
    kept = features.drop(columns=out["constant_columns"])
    groups = near_copy_groups(kept.to_numpy())
    out["hgb_ap_5fold"] = mean_ap(kept.to_numpy(), y)
    out["hgb_ap_5fold_near_copies_kept_together"] = mean_ap(kept.to_numpy(), y, groups)
    return out


def audit_polish() -> dict[str, Any]:
    files: dict[str, Any] = {}
    vectors = []
    for year in (1, 2, 3, 4, 5):
        spec = SPECS[f"uci_polish_{year}year"]
        raw = read_arff(spec.path)
        frame = raw.drop_duplicates(ignore_index=True)
        features, y = frame.drop(columns="class"), frame["class"].to_numpy().astype(int)
        vectors.append(raw.drop(columns="class").drop_duplicates())
        files[f"{year}year"] = file_facts(spec.path) | {
            "pinned_sha256_matches": sha256_file(spec.path) == spec.sha256,
            "years_ahead": 6 - year,
            "rows_in_file": int(len(raw)),
            "exact_duplicate_rows_removed": int(len(raw) - len(frame)),
            "conflicting_label_groups_in_file": int(
                (raw.groupby([c for c in raw if c != "class"], dropna=False)["class"]
                 .nunique() > 1).sum()
            ),
            "identities": identity_shares(features),
            "app25_rows_with_any_missing": int(
                features[list(POLISH_APP_FEATURES)].isna().any(axis=1).sum()
            ),
        } | quality(features, y)
    pooled = pd.concat(vectors, ignore_index=True)
    return {"files": files, "feature_vectors_shared_between_files": int(pooled.duplicated().sum())}


def audit_kaggle_bankruptcy() -> dict[str, Any]:
    frame = pd.read_csv(KAGGLE_BANKRUPTCY)
    features = frame.drop(columns="ID")
    out = file_facts(KAGGLE_BANKRUPTCY) | {
        "target": None,
        "exact_duplicate_rows": int(frame.duplicated().sum()),
    } | quality(features, None)

    def keys(table: pd.DataFrame) -> set[tuple[str, ...]]:
        values = table[list(features.columns)].to_numpy(dtype="float64")
        return {tuple(f"{v:.4g}" for v in row) for row in values}

    # counts only: no Polish label is read or attached to any Kaggle row
    own = [tuple(f"{v:.4g}" for v in row) for row in features.to_numpy(dtype="float64")]
    out["rows_matching_a_polish_row_to_4_figures"] = {
        f"{year}year": sum(k in found for k in own)
        for year in (1, 2, 3, 4, 5)
        for found in [keys(read_arff(SPECS[f"uci_polish_{year}year"].path))]
    }
    return out


def audit_statements() -> dict[str, Any]:
    frame = pd.read_csv(STATEMENTS)
    frame = frame.rename(columns=str.strip)
    numeric = frame.select_dtypes("number").drop(columns="Year", errors="ignore")
    return file_facts(STATEMENTS) | {
        "target": None,
        "columns": list(frame.columns),
        "exact_duplicate_rows": int(frame.duplicated().sum()),
        "companies": int(frame["Company"].nunique()),
        "years": [int(frame["Year"].min()), int(frame["Year"].max())],
    } | quality(numeric, None)


def main() -> None:
    if OUT.exists():
        raise SystemExit(f"{OUT} exists; not overwritten")
    report = {
        "uci_taiwanese": audit_taiwanese(),
        "uci_polish": audit_polish(),
        "kaggle_bankruptcy": audit_kaggle_bankruptcy(),
        "kaggle_financial_statements": audit_statements(),
        "slovak_sme": "no local file found under data/raw",
        "v4finbench": "excluded from this program; not opened",
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("written", OUT)


if __name__ == "__main__":
    main()
