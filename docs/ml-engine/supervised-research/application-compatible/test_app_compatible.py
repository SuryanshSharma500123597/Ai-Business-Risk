"""Checks of the application-compatible dataset, features and saved models.

    .venv/Scripts/python.exe -m pytest <this folder> --no-cov

Not part of the application test suite. Skips what is not on this machine.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run as R  # noqa: E402
from app_model import DICTIONARY, RAW_COLUMNS, compute  # noqa: E402
from distress_features import compute as full_compute  # noqa: E402

from backend.data_engine.contracts import PeriodFinancials, Sector  # noqa: E402

built = pytest.mark.skipif(
    not (R.DATA / "model-dataset.parquet").exists(), reason="dataset not built on this machine")
fitted = pytest.mark.skipif(
    not (R.MODELS / "CatBoost.joblib").exists(), reason="models not on this machine")


def test_every_input_is_a_stored_application_field() -> None:
    for column in RAW_COLUMNS:
        if column != "sector":
            assert column.removeprefix("prev_") in PeriodFinancials.model_fields
    assert {s.value for s in Sector} == {"manufacturing", "retail", "services_saas"}


def test_no_research_only_or_defective_input() -> None:
    banned = ("retained", "goodwill", "intangible", "property", "shares", "sic", "net_income",
              "ebit", "bankrupt", "petition")
    assert not [c for c in RAW_COLUMNS if any(b in c for b in banned)]
    assert not [f for f in DICTIONARY if any(b in f for b in ("retained", "goodwill", "fixed",
                                                              "share_count", "net_income"))]


@built
def test_same_rows_and_labels_as_the_full_experiment() -> None:
    mine, full = R.load(), R.T.load()
    for column in ("cik", "filing_date", "label_status"):
        assert (mine[column].to_numpy() == full[column].to_numpy()).all()
    assert np.array_equal(mine.y.fillna(-1).to_numpy(), full.y.fillna(-1).to_numpy())
    assert "retained_earnings" not in mine.columns and "sic" not in mine.columns


@built
def test_shared_features_equal_the_full_experiment() -> None:
    mine, full = R.load().head(5000), R.T.load().head(5000)
    a, b = compute(mine), full_compute(full)
    renamed = {"long_term_debt_to_assets": "long_term_debt_to_assets"}
    shared = [c for c in a.columns if renamed.get(c, c) in b.columns
              and not c.startswith("sector_")]
    assert len(shared) == 28  # 27 shared ratios and changes, plus size
    for column in shared:
        assert np.allclose(a[column], b[column], equal_nan=True), column


@built
def test_future_cohort_carries_no_outcome() -> None:
    future = pd.read_parquet(R.DATA / "future-cohort.parquet")
    assert not {"y", "y_strict", "label_status", "petition_used"} & set(future.columns)


@fitted
def test_saved_models_reproduce_their_cohort_scores() -> None:
    import joblib

    future = pd.read_parquet(R.DATA / "future-cohort.parquet")
    saved = pd.read_csv(R.DATA / "future-cohort-predictions.csv")
    for name in R.MODEL_ORDER:
        meta = json.loads((R.MODELS / f"{name}.json").read_text())
        path = R.MODELS / f"{name}.joblib"
        assert R.T.sha(path) == meta["model_sha256"] and meta["research_only"] is True
        again = joblib.load(path).predict(future)
        assert np.allclose(again.probability, saved[f"probability_{name}"])
