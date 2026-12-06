"""Guarded inference of the experimental bankruptcy models.

Tests that need the saved model files (not in Git) are skipped where they are not installed.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from backend.data_engine.contracts import CompanyDataset, SyntheticCompanyConfig
from backend.data_engine.ingest.synthetic import generate_company
from backend.ml_engine.supervised import app_model, inference
from backend.risk_engine.engine import QuantitativeRiskEngine

ROOT = Path(__file__).resolve().parents[3]
RESEARCH = ROOT / "docs/ml-engine/supervised-research"
installed = pytest.mark.skipif(
    not all((inference.MODEL_DIR / spec.file).is_file() for spec in inference.SPECS),
    reason="bankruptcy model files are not installed",
)


def _dataset(periods: int = 24, **blank: Any) -> CompanyDataset:
    data = generate_company(SyntheticCompanyConfig(seed=1002, periods=periods))
    return data.model_copy(update={"periods": [p.model_copy(update=blank) for p in data.periods]})


def test_a_year_is_built_from_months_without_partial_sums() -> None:
    dataset = _dataset()
    found = inference.build_statements(dataset)
    assert found.row is not None and found.basis == "built_from_12_monthly_periods"
    last_year = dataset.periods[-12:]
    assert found.row["revenue"] == pytest.approx(sum(p.revenue or 0 for p in last_year))
    assert found.row["cash"] == dataset.periods[-1].cash  # a balance is never summed
    assert found.row["prev_revenue"] == pytest.approx(
        sum(p.revenue or 0 for p in dataset.periods[-24:-12])
    )
    assert any("not been validated" in warning for warning in found.warnings)
    periods = list(dataset.periods)
    periods[-3] = periods[-3].model_copy(update={"ocf": None})
    gap = inference.build_statements(dataset.model_copy(update={"periods": periods}))
    assert gap.row is None and gap.missing == ["ocf"]


@pytest.mark.parametrize("name", ["ocf", "interest_expense", "lt_debt", "total_liabilities"])
def test_a_required_amount_that_is_missing_gives_no_prediction(name: str) -> None:
    result = inference.predict(_dataset(**{name: None}))  # type: ignore[arg-type]
    assert result["status"] == "insufficient_inputs" and result["models"] == []
    assert result["missing_inputs"] == [name]


def test_short_history_gives_no_prediction() -> None:
    dataset = _dataset()
    short = dataset.model_copy(update={"periods": list(dataset.periods)[-8:]})
    result = inference.predict(short)
    assert result["status"] == "insufficient_inputs" and "full year" in result["reason"]


def test_a_missing_or_altered_model_file_is_reported_not_raised(tmp_path: Path) -> None:
    empty = inference.predict(_dataset(), tmp_path)
    assert empty["status"] == "unavailable"
    assert {m["error"] for m in empty["models"]} == {"model file is not installed"}
    for spec in inference.SPECS:
        (tmp_path / spec.file).write_bytes(b"not the recorded model")
    altered = inference.predict(_dataset(), tmp_path)
    assert altered["status"] == "unavailable"
    assert all(m["flagged"] is None and m["model_score"] is None for m in altered["models"])


@installed
def test_all_four_models_score_and_change_nothing_else() -> None:
    dataset = _dataset()
    before = QuantitativeRiskEngine().evaluate_company(dataset)
    result = inference.predict(dataset)
    assert result["status"] == "scored" and result["experimental"]
    assert [m["status"] for m in result["models"]] == ["scored"] * 4
    assert sum(m["chosen"] for m in result["models"]) == 1
    for model in result["models"]:
        assert 0.0 <= model["model_score"] <= 1.0
        assert model["flagged"] == (model["model_score"] >= model["flag_threshold"])
    assert result == inference.predict(dataset)
    after = QuantitativeRiskEngine().evaluate_company(dataset)
    assert after.model_dump(mode="json") == before.model_dump(mode="json")


@installed
def test_one_broken_model_leaves_the_others_working(tmp_path: Path) -> None:
    for spec in inference.SPECS:
        shutil.copy(inference.MODEL_DIR / spec.file, tmp_path / spec.file)
    (tmp_path / "CatBoost.joblib").write_bytes(b"broken")
    result = inference.predict(_dataset(), tmp_path)
    assert result["status"] == "scored"
    assert [m["status"] for m in result["models"]] == ["unavailable", "scored", "scored", "scored"]


def _research() -> Any:
    sys.path.insert(0, str(RESEARCH / "application-compatible"))
    sys.path.insert(0, str(RESEARCH / "final-model"))
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "research_app_model", RESEARCH / "application-compatible/app_model.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@installed
def test_features_and_scores_are_identical_to_the_research_code() -> None:
    research = _research()
    rng = np.random.default_rng(0)
    rows = []
    for sector in ("manufacturing", "retail", "services_saas"):
        for _ in range(40):
            row: dict[str, Any] = {
                name: float(rng.uniform(-50, 1000)) for name in app_model.CURRENT
            }
            row |= {f"prev_{name}": float(rng.uniform(-50, 1000)) for name in app_model.PREVIOUS}
            for name in rng.choice(list(row), size=3, replace=False):
                row[str(name)] = None
            rows.append(row | {"sector": sector})
    frame = pd.DataFrame(rows)
    pd.testing.assert_frame_equal(
        app_model.compute(frame), research.compute(frame)[list(app_model.compute(frame).columns)]
    )
    for spec in inference.SPECS:
        model = inference.load_model(str(inference.MODEL_DIR / spec.file), spec.sha256)
        expected = research.AppModel.probability(_bound(research, model), frame)
        np.testing.assert_allclose(model.probability(frame), expected, rtol=0, atol=1e-12)


def _bound(research: Any, model: app_model.AppModel) -> Any:
    """The same fitted state as an object of the research class."""
    other = research.AppModel.__new__(research.AppModel)
    other.__dict__.update(model.__dict__)
    return other
