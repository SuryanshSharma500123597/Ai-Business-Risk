"""Rebuild the dataset and the four models in a temporary folder and compare with the saved ones.

    python -B <this folder>/reproduce.py          (project .venv, from the repository root)

Overwrites nothing. Needs the final-v1 data (not in Git). The search is not repeated.
"""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import tempfile
from pathlib import Path

import build_app_dataset as B
import numpy as np
import pandas as pd
import run as R


def main() -> None:
    record = json.loads((R.HERE / "freeze.json").read_text())
    for name, digest in record["sha256"].items():
        assert R.T.sha(R.ROOT / name) == digest, f"{name} changed after the freeze"
    saved_data, saved_models = R.DATA, R.MODELS
    temporary = Path(tempfile.mkdtemp(prefix="app-v1-"))
    try:
        B.OUT = temporary / "data"
        with contextlib.redirect_stdout(io.StringIO()):
            B.main()
        for name in ("model-dataset.parquet", "future-cohort.parquet"):
            assert R.T.sha(B.OUT / name) == R.T.sha(saved_data / name), f"{name} differs"
        print("dataset and future cohort: identical")
        R.DATA, R.MODELS = B.OUT, temporary / "models"
        shutil.copy(saved_data / "search-results.json", R.DATA / "search-results.json")
        with contextlib.redirect_stdout(io.StringIO()):
            R.finalize()
        a = pd.read_csv(R.DATA / "future-cohort-predictions.csv")
        b = pd.read_csv(saved_data / "future-cohort-predictions.csv")
        for name in R.MODEL_ORDER:
            assert np.allclose(a[f"probability_{name}"], b[f"probability_{name}"], atol=1e-12)
            old = json.loads((saved_models / f"{name}.json").read_text())["thresholds"]
            new = json.loads((R.MODELS / f"{name}.json").read_text())["thresholds"]
            assert np.allclose(list(new.values()), list(old.values()))
            print(f"{name}: same predictions and thresholds")
    finally:
        shutil.rmtree(temporary, ignore_errors=True)


if __name__ == "__main__":
    main()
