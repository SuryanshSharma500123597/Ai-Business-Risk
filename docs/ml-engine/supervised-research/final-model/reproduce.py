"""Rebuild the dataset and the final model in a temporary folder and compare with the saved ones.

    python -B <this folder>/reproduce.py          (project .venv, from the repository root)
    python -B <this folder>/reproduce.py search   (also repeats the 48-setting search, ~10 min)

Overwrites nothing. Needs data/raw/openfundex and the downloaded event list in
dataset-expansion/candidate-data (neither is in Git).
"""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import sys
import tempfile
from pathlib import Path

import build_dataset as B
import numpy as np
import pandas as pd
import train as T


def main(also_search: bool) -> None:
    T.check_frozen()
    saved_data, saved_models = T.DATA, T.MODELS
    temporary = Path(tempfile.mkdtemp(prefix="final-v1-"))
    try:
        B.OUT = temporary / "data"
        with contextlib.redirect_stdout(io.StringIO()):
            B.main()
        for name in ("model-dataset.parquet", "future-cohort.parquet", "label-register-v2.csv"):
            assert T.sha(B.OUT / name) == T.sha(saved_data / name), f"{name} differs"
        print("dataset, future cohort and label register: identical")
        T.DATA, T.MODELS = B.OUT, temporary / "models"
        saved = json.loads((saved_data / "search-results.json").read_text())
        if also_search:
            with contextlib.redirect_stdout(io.StringIO()):
                T.search()
            again = json.loads((T.DATA / "search-results.json").read_text())
            assert again["chosen"] == saved["chosen"]
            for a, b in zip(again["all"], saved["all"], strict=True):
                assert np.isclose(a["weighted_pr_auc"], b["weighted_pr_auc"], atol=1e-9)
            print("search: identical scores and choice")
        else:
            shutil.copy(saved_data / "search-results.json", T.DATA / "search-results.json")
        with contextlib.redirect_stdout(io.StringIO()):
            T.finalize()
        columns = ["probability", "alert"]
        a = pd.read_csv(T.DATA / "future-cohort-predictions.csv")[columns]
        b = pd.read_csv(saved_data / "future-cohort-predictions.csv")[columns]
        assert np.allclose(a.probability, b.probability, atol=1e-12)
        assert (a.alert == b.alert).all()
        print("refitted final model: same predictions for the future cohort")
        old = json.loads((saved_models / "model.json").read_text())
        new = json.loads((T.MODELS / "model-metadata.json").read_text())
        assert np.allclose(list(new["thresholds"].values()), list(old["thresholds"].values()))
        print("thresholds: identical")
    finally:
        shutil.rmtree(temporary, ignore_errors=True)


if __name__ == "__main__":
    main(sys.argv[1:] == ["search"])
