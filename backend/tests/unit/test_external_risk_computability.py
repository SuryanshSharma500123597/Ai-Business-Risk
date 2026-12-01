"""Cross-dataset risk-dimension computability is derived from evidence, not hand-entered."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from backend.external_data.risk_mapping import (
    DIMENSION_DISPLAY_ORDER,
    dimension_computability,
    evaluate_companies,
)
from backend.external_data.run_experiment import run_cross_dataset

REPO_ROOT = Path(__file__).resolve().parents[3]
STORED_MAPPING = REPO_ROOT / "data/processed/kaggle/financial-statements/risk_mapping.json"


def _facts(dimension: str, **statuses: int) -> dict[str, object]:
    return {"dimension": dimension, "statuses": dict(statuses)}


def test_fraction_is_computable_metrics_over_total_per_dimension() -> None:
    metrics = {
        "a": _facts("financial_strength", valid=12),
        "b": _facts("financial_strength", flagged=3, missing_input=9),
        "c": _facts("financial_strength", missing_input=12),
        "d": _facts("financial_strength", unavailable=12),
        "e": _facts("liquidity", missing_input=12),
        "f": _facts("liquidity", missing_input=12),
    }
    result = dimension_computability(metrics)
    assert result == {"financial_strength": 0.5, "liquidity": 0.0}


def test_a_metric_computable_for_a_single_company_counts() -> None:
    metrics = {
        "a": _facts("market", valid=1, missing_input=11),
        "b": _facts("market", missing_input=12),
    }
    assert dimension_computability(metrics)["market"] == 0.5


def test_dimension_order_follows_display_order_then_alphabetical() -> None:
    metrics = {
        "z": _facts("zzz_custom", valid=1),
        "m": _facts("macro", valid=1),
        "f": _facts("financial_strength", valid=1),
        "a": _facts("aaa_custom", valid=1),
    }
    expected = ["financial_strength", "macro", "aaa_custom", "zzz_custom"]
    assert list(dimension_computability(metrics)) == expected
    assert DIMENSION_DISPLAY_ORDER[0] == "financial_strength"


def test_empty_input_gives_empty_result() -> None:
    assert dimension_computability({}) == {}


@pytest.mark.skipif(not STORED_MAPPING.exists(), reason="stored Kaggle risk mapping not present")
def test_stored_mapping_is_consistent_with_its_headline_count() -> None:
    mapping = json.loads(STORED_MAPPING.read_text(encoding="utf-8"))
    metrics = mapping["metrics"]
    fractions = dimension_computability(metrics)
    totals: dict[str, int] = {}
    for facts in metrics.values():
        totals[facts["dimension"]] = totals.get(facts["dimension"], 0) + 1
    recovered = sum(round(fractions[d] * totals[d]) for d in fractions)
    assert recovered == mapping["metrics_computable"]
    assert sum(totals.values()) == mapping["metrics_total"]
    assert all(0.0 <= v <= 1.0 for v in fractions.values())
    # Not the old hand-entered pattern (1.0 / 0.5 / 0.5 / 0 / 0 / 0 / 0).
    assert fractions.get("financial_strength", 0.0) < 1.0


def test_matrix_for_a_dataset_with_nothing_computable_is_all_zero() -> None:
    metrics = {"a": _facts("liquidity", missing_input=12), "b": _facts("credit", unavailable=12)}
    assert set(dimension_computability(metrics).values()) == {0.0}


def test_cross_dataset_requires_real_availability_data(tmp_path: Path) -> None:
    """No silent fallback to invented numbers: without risk_mapping the call must fail loudly."""
    rng = np.random.default_rng(0)
    bankruptcy = {
        "flags": list(rng.random(20) < 0.2),
        "preprocessing": {"features": ["Attr1"]},
        "global_importance": {"Attr1": 1.0},
    }
    financial_statements = {
        "flags": list(rng.random(20) < 0.2),
        "preprocessing": {"features": ["F1"]},
        "global_importance": {"F1": 1.0},
    }
    with pytest.raises(KeyError):
        run_cross_dataset(
            bankruptcy=bankruptcy,
            financial_statements=financial_statements,
            figures_dir=tmp_path,
        )


def test_engine_run_produces_facts_the_helper_accepts() -> None:
    """End to end on a small real frame: engine -> availability facts -> computability."""
    from backend.external_data.financial_statements import load_financial_statements
    from backend.external_data.risk_mapping import availability_summary

    raw = REPO_ROOT / "data/raw/kaggle/financial statements/Financial Statements.csv"
    if not raw.exists():
        pytest.skip("raw Kaggle file not present")
    frame = load_financial_statements(raw)
    summary = availability_summary(evaluate_companies(frame))
    fractions = dimension_computability(summary["metrics"])
    assert list(fractions) == [d for d in DIMENSION_DISPLAY_ORDER if d in fractions]
    assert fractions["liquidity"] == 0.0
    assert fractions["concentration"] == 0.0  # no share data in this source
    assert 0.0 < fractions["financial_strength"] < 1.0
    assert isinstance(pd.Series(fractions).sum(), float)
