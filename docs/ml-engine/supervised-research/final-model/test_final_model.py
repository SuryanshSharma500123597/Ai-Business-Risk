"""Checks of the final research dataset, splits and saved model.

    .venv/Scripts/python.exe -m pytest docs/ml-engine/supervised-research/final-model

Not part of the application test suite. Skips what is not on this machine (data is not in Git).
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
import train as T  # noqa: E402
from distress_features import FEATURE_SETS, RAW_COLUMNS, compute  # noqa: E402

pytestmark = pytest.mark.skipif(
    not (T.DATA / "model-dataset.parquet").exists(), reason="dataset not built on this machine")


@pytest.fixture(scope="module")
def data() -> pd.DataFrame:
    return T.load()


def test_no_defective_or_outcome_column_is_an_input() -> None:
    banned = ("net_income", "operating_income", "bankrupt", "petition", "label", "ticker", "cik",
              "date", "y_strict")
    assert not [c for c in RAW_COLUMNS if any(b in c for b in banned)]


def test_features_ignore_outcomes_and_identifiers(data: pd.DataFrame) -> None:
    sample = data.head(300).copy()
    before = compute(sample)
    for column in ("y", "y_strict", "unreliable_net_income", "unreliable_operating_income"):
        sample[column] = 12345.0
    sample["cik"] = 1
    sample["petition_used"] = pd.Timestamp("2000-01-01")
    pd.testing.assert_frame_equal(before, compute(sample))
    assert list(before.columns) == list(FEATURE_SETS["core_trend_sector"])
    assert np.isfinite(before.fillna(0).to_numpy()).all()


def test_labels_follow_the_definition(data: pd.DataFrame) -> None:
    positive = data[data.label_status == "positive"]
    gap = (positive.petition_used - positive.filing_date).dt.days
    assert gap.between(1, 365).all()
    assert data[data.label_status == "negative"].petition_used.isna().all()
    assert data.filing_date.max() <= pd.Timestamp("2025-03-31")
    assert not data.duplicated(["cik", "period_end_date"]).any()


def test_previous_year_was_public_before_the_filing(data: pd.DataFrame) -> None:
    known = data.dropna(subset=["prev_filing_date"])
    assert (known.prev_filing_date < known.filing_date).all()
    assert (known.prev_period_end < known.period_end_date).all()


def test_training_outcomes_are_complete_before_each_block(data: pd.DataFrame) -> None:
    for year in (*T.SELECTION_YEARS, *T.LATER_YEARS):
        train, test = T.block_masks(data, year)
        assert not (train & test).any()
        last = data.filing_date[train].max() + pd.Timedelta(days=365)
        assert last < data.filing_date[test].min()


def test_future_cohort_carries_no_outcome() -> None:
    future = pd.read_parquet(T.DATA / "future-cohort.parquet")
    assert not [c for c in future.columns if c in ("y", "y_strict", "label_status",
                                                   "petition_used")]
    assert future.filing_date.between("2025-04-01", "2026-03-31").all()


def test_threshold_never_exceeds_its_alert_rate() -> None:
    p = np.round(np.random.default_rng(0).random(5000), 3)
    for rate in T.LEVELS:
        assert (p >= T.threshold_for(p, rate)).mean() <= rate


@pytest.mark.skipif(not (T.MODELS / "model.joblib").exists(), reason="model not on this machine")
def test_saved_model_reproduces_its_cohort_scores() -> None:
    import joblib

    metadata = json.loads((T.MODELS / "model.json").read_text())
    assert T.sha(T.MODELS / "model.joblib") == metadata["model_sha256"]
    model = joblib.load(T.MODELS / "model.joblib")
    future = pd.read_parquet(T.DATA / "future-cohort.parquet")
    saved = pd.read_csv(T.DATA / "future-cohort-predictions.csv")
    again = model.predict(future)
    assert np.allclose(again.probability.to_numpy(), saved.probability.to_numpy())
    assert (again.alert.to_numpy() == saved.alert.to_numpy()).all()
    assert metadata["research_only"] is True
