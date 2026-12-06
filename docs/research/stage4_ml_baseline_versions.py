r"""Which engine version reproduces the supervised research's deterministic baseline.

    python -B -P docs/research/stage4_ml_baseline_versions.py scores ENGINE_ROOT OUTPUT.parquet
    python -B -P docs/research/stage4_ml_baseline_versions.py compare OUTPUT.json NAME=FILE ...

``scores`` computes the composite for every research row exactly as ``train.engine_scores`` does,
with the engine under ENGINE_ROOT. No label column is read, no outcome is joined and the frozen
research files are only read. Run from the repository root. Refuses to overwrite.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd

DATA = Path("data/processed/supervised/final-v1")
SETS = {"development": "model-dataset.parquet", "future_cohort": "future-cohort.parquet"}
FIELDS = {
    "revenue": "revenue", "total_assets": "total_assets",
    "total_liabilities": "total_liabilities", "current_assets": "current_assets",
    "current_liabilities": "current_liabilities", "equity": "stockholders_equity",
    "cash": "cash_and_equivalents", "ocf": "operating_cash_flow",
    "receivables": "accounts_receivable", "inventory": "inventory",
    "payables": "accounts_payable", "interest_expense": "interest_expense",
    "lt_debt": "long_term_debt",
}


def scores(engine_root: str, target: str) -> None:
    sys.path.insert(0, str(Path(engine_root).resolve()))
    from backend.risk_engine.engine import QuantitativeRiskEngine

    engine = QuantitativeRiskEngine()
    frames = []
    for name, file in SETS.items():
        table = pd.read_parquet(DATA / file, columns=[*FIELDS.values(), "period_end_date"])
        values = []
        for row in table.to_dict("records"):
            period: dict[str, Any] = {
                k: None if pd.isna(row[v]) else float(row[v]) for k, v in FIELDS.items()
            }
            period |= {"period_end": str(row["period_end_date"].date()), "frequency": "annual"}
            report = engine.evaluate_company({"profile": {"name": "x"}, "periods": [period]})
            values.append(report.composite.score)
        frames.append(
            pd.DataFrame({"set": name, "row": range(len(table)),
                          "score": pd.Series(values, dtype="float64")})
        )
    out = Path(target)
    if out.exists():
        raise SystemExit(f"{out} exists; not overwritten")
    pd.concat(frames).to_parquet(out)


def compare(target: str, pairs: list[str]) -> None:
    found = {name: pd.read_parquet(file) for name, file in (p.split("=", 1) for p in pairs)}
    cached = pd.read_parquet(DATA / "risk-engine-scores.parquet").score.reset_index(drop=True)
    result: dict[str, Any] = {"cached_rows": len(cached), "versions": {}}
    reference = next(iter(found))
    for name, table in found.items():
        entry: dict[str, Any] = {}
        for part in SETS:
            mine = table[table["set"] == part].score.reset_index(drop=True)
            base = found[reference][found[reference]["set"] == part].score.reset_index(drop=True)
            gap = (mine - base).abs()
            entry[part] = {
                "rows": len(mine),
                "unscored": int(mine.isna().sum()),
                f"rows_differing_from_{reference}": int((gap > 1e-9).sum()),
                "largest_difference": float(gap.max()),
                "rank_correlation": float(mine.rank().corr(base.rank())),
            }
        development = table[table["set"] == "development"].score.reset_index(drop=True)
        if len(development) == len(cached):
            filled = development.fillna(development.median())
            entry["rows_differing_from_the_saved_research_baseline"] = int(
                ((filled - cached).abs() > 1e-9).sum()
            )
        result["versions"][name] = entry
    out = Path(target)
    if out.exists():
        raise SystemExit(f"{out} exists; not overwritten")
    out.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    if len(sys.argv) < 4 or sys.argv[1] not in ("scores", "compare"):
        raise SystemExit(__doc__)
    if sys.argv[1] == "scores":
        scores(sys.argv[2], sys.argv[3])
    else:
        compare(sys.argv[2], sys.argv[3:])
