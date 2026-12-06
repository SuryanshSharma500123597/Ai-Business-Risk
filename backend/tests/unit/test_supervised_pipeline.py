"""The research training pipeline, on small made-up data (plus the UCI pin when present)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from backend.external_data.supervised import (
    analyse,
    artifacts,
    audit_datasets,
    evaluate,
    tables,
)
from backend.external_data.supervised.datasets import (
    POLISH_APP_FEATURES,
    SPECS,
    Dataset,
    load_dataset,
    load_polish,
    validate_features,
)
from backend.external_data.supervised.models import MODELS, OPTIONAL_MODELS, build_model


def _data(rows: int = 200) -> Dataset:
    rng = np.random.default_rng(7)
    X = pd.DataFrame(rng.normal(size=(rows, 3)), columns=["a", "b", "c"])
    y = (X["a"] + rng.normal(scale=0.5, size=rows) > 1.0).to_numpy().astype(int)
    return Dataset("made_up", X, y, None, "0" * 64, ("made up",))


def test_a_changed_dataset_file_is_refused(tmp_path: Path) -> None:
    fake = tmp_path / "data.csv"
    fake.write_text("Bankrupt?,a\n0,1\n")
    with pytest.raises(ValueError, match="SHA-256"):
        load_dataset("uci_taiwanese", fake)


def test_the_uci_adapter_gives_the_94_features() -> None:
    if not SPECS["uci_taiwanese"].path.exists():
        pytest.skip("data/raw/uci/data.csv is not present")
    data = load_dataset("uci_taiwanese")
    assert data.X.shape == (6819, 94) and int(data.y.sum()) == 220
    assert "Bankrupt?" not in data.X.columns


def test_features_are_validated_and_reordered() -> None:
    frame = _data().X
    assert validate_features(frame[["c", "a", "b"]], ["a", "b", "c"])[0, 0] == frame["a"][0]
    with pytest.raises(ValueError, match="1 missing"):
        validate_features(frame[["a", "b"]], ["a", "b", "c"])
    with pytest.raises(ValueError, match="1 unexpected"):
        validate_features(frame, ["a", "b"])
    with pytest.raises(ValueError, match="infinite"):
        validate_features(frame.assign(a=np.inf), ["a", "b", "c"])
    with pytest.raises(ValueError):
        validate_features(frame.assign(a="x"), ["a", "b", "c"])


def test_groups_never_span_folds() -> None:
    data = _data()
    groups = np.repeat(np.arange(40), 5)
    for train, test in evaluate.outer_splits(data.y, groups, 4, 2):
        assert not set(groups[train]) & set(groups[test])


def test_the_threshold_never_sees_the_test_fold() -> None:
    data = _data()
    X = data.X.to_numpy()
    split = evaluate.outer_splits(data.y, None, 5, 1)[0]
    flipped = data.y.copy()
    flipped[split[1]] = 1 - flipped[split[1]]
    for name in ("LogisticRegression_balanced", "HGB_default"):
        first = evaluate.evaluate_fold(name, 0, X, data.y, None, split)
        second = evaluate.evaluate_fold(name, 0, X, flipped, None, split)
        assert [r["threshold"] for r in first] == [r["threshold"] for r in second]


def test_score_reports_the_false_positive_rate() -> None:
    result = evaluate.score(np.array([0, 0, 1, 1]), np.array([0.9, 0.1, 0.8, 0.2]), 0.5)
    assert result["false_positive_rate"] == 0.5 and result["precision"] == 0.5


def test_missing_values_are_handled_by_every_model() -> None:
    data = _data()
    X = data.X.to_numpy().copy()
    X[::7, 1] = np.nan
    for name in MODELS:
        model = build_model(name, has_missing=True).fit(X, data.y)
        assert np.isfinite(model.predict_proba(X)).all()


def test_an_artifact_round_trips_and_a_changed_model_file_is_not_loaded(tmp_path: Path) -> None:
    data = _data()
    name = "LogisticRegression_balanced"
    metadata = artifacts.train_and_save(name, data, tmp_path)
    loaded = artifacts.load(name, tmp_path)
    assert loaded.metadata["feature_names"] == ["a", "b", "c"]
    assert 0 <= metadata["threshold"] <= 1
    first = loaded.predict(data.X)
    assert np.array_equal(first, artifacts.load(name, tmp_path).predict(data.X))
    with pytest.raises(ValueError):
        loaded.predict(data.X.drop(columns="a"))
    with (tmp_path / f"{name}.joblib").open("ab") as handle:
        handle.write(b"x")
    with pytest.raises(ValueError, match="hash"):
        artifacts.load(name, tmp_path)
    (tmp_path / f"{name}.joblib").unlink()
    with pytest.raises(FileNotFoundError):
        artifacts.load(name, tmp_path)


def test_polish_duplicates_are_removed_and_missing_values_read(tmp_path: Path) -> None:
    arff = tmp_path / "x.arff"
    rows = [
        "@relation r",
        "@attribute Attr1 numeric",
        "@attribute Attr2 numeric",
        "@attribute class {0,1}",
        "@data",
        "1,?,0",
        "1,?,0",
        "2,3,1",
    ]
    arff.write_text("\n".join(rows))
    X, y = load_polish(arff)
    assert X.shape == (2, 2) and np.isnan(X["Attr2"][0]) and list(y) == [0, 1]
    assert list(load_polish(arff, ("Attr2",))[0].columns) == ["Attr2"]


def test_the_optional_model_stays_outside_the_default_comparison() -> None:
    assert list(OPTIONAL_MODELS) == ["LightGBM_default", "CatBoost_default"]
    assert not set(OPTIONAL_MODELS) & set(MODELS)


def test_lightgbm_keeps_missing_values_when_it_is_installed() -> None:
    pytest.importorskip("lightgbm")
    model = build_model("LightGBM_default", has_missing=True)
    assert type(model).__name__ == "LGBMClassifier"


def test_catboost_keeps_missing_values_and_writes_no_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("catboost")
    monkeypatch.chdir(tmp_path)
    data = _data()
    X = data.X.to_numpy().copy()
    X[::7, 1] = np.nan
    model = build_model("CatBoost_default", has_missing=True)
    assert type(model).__name__ == "CatBoostClassifier"
    model.set_params(iterations=20).fit(X, data.y)
    assert np.isfinite(model.predict_proba(X)).all() and not list(tmp_path.iterdir())


def test_reliability_bins_and_prevalence_arithmetic() -> None:
    y, p = np.array([0, 0, 1, 1]), np.array([0.05, 0.15, 0.95, 1.0])
    bins = analyse.reliability(y, p)
    assert [b["rows"] for b in bins] == [1, 1, 2] and bins[-1]["observed_rate"] == 1.0
    assert analyse.precision_at_prevalence(0.5, 0.0, 0.01) == 1.0
    assert analyse.precision_at_prevalence(1.0, 1.0, 0.25) == 0.25
    assert analyse.recall_target_threshold(y, p, 0.5) == 1.0
    assert analyse.recall_target_threshold(y, p, 0.9) == 0.95


def test_the_analysis_ranks_the_informative_column_first() -> None:
    result = analyse.analyse_model("HGB_default", _data(400), jobs=1, repeats=2)
    assert result["permutation_importance"][0]["feature"] == "a"
    assert sum(b["rows"] for b in result["reliability"]) == 400


def test_a_research_result_is_never_overwritten(tmp_path: Path) -> None:
    analyse.write_new(tmp_path / "r.json", {"a": 1})
    with pytest.raises(FileExistsError):
        analyse.write_new(tmp_path / "r.json", {"a": 2})
    assert json.loads((tmp_path / "r.json").read_text()) == {"a": 1}


def test_quality_counts_conflicting_labels_without_returning_values() -> None:
    frame = pd.DataFrame({"a": [1.0, 1.0, 2.0, 3.0], "b": [5.0, 5.0, np.nan, 7.0]})
    found = audit_datasets.quality(frame, np.array([0, 1, 1, 0]))
    assert found["conflicting_label_groups"] == 1
    assert found["repeated_feature_vectors_extra_rows"] == 1
    assert found["positives"] == 2 and found["rows_with_missing"] == 1


def test_the_paired_test_is_neutral_for_identical_folds() -> None:
    assert tables.corrected_p([0.1, 0.2, 0.3], [0.1, 0.2, 0.3]) == 1.0
    assert tables.corrected_p([0.5, 0.6, 0.7], [0.1, 0.25, 0.3]) < 0.05


def test_the_application_subset_has_the_25_audited_ratios_and_the_same_rows() -> None:
    assert len(POLISH_APP_FEATURES) == 25 == len(set(POLISH_APP_FEATURES))
    if not SPECS["uci_polish_5year"].path.exists():
        pytest.skip("data/raw/uci-polish is not present")
    full, small = load_dataset("uci_polish_5year"), load_dataset("uci_polish_5year_app25")
    assert full.X.shape == (5850, 64) and small.X.shape == (5850, 25)
    assert np.array_equal(full.y, small.y)
