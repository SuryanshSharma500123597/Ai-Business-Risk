"""Score a table of annual statements with the saved research model.

    python -B <this folder>/score.py INPUT.parquet|INPUT.csv OUTPUT.csv

The input needs the raw columns listed in distress_features.RAW_COLUMNS (``prev_*`` may be blank).
Research only: the output is an estimate from an unvalidated model, not a risk rating, and the model
is not valid for companies that already filed for bankruptcy, for financial companies, for interim
periods or for companies outside US SEC filing. The output file is never overwritten.
"""

from __future__ import annotations

import sys
from pathlib import Path

import joblib
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
MODEL = HERE.parents[3] / "data" / "models" / "supervised" / "final-v1" / "model.joblib"


def main(source: str, target: str) -> None:
    path, out = Path(source), Path(target)
    if out.exists():
        raise SystemExit(f"{out} exists; not overwritten")
    table = pd.read_parquet(path) if path.suffix == ".parquet" else pd.read_csv(path)
    model = joblib.load(MODEL)  # our own file; never load a model file from an untrusted source
    keep = [c for c in ("cik", "adsh", "filing_date") if c in table.columns]
    result = table[keep].join(model.predict(table))
    result.to_csv(out, index=False)
    print(f"{len(result)} rows scored, {int(result.alert.sum())} alerts -> {out}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2])
