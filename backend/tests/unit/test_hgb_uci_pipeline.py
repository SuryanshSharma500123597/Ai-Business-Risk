"""Fast tests for the UCI HGB training pipeline (synthetic data only).

One optional test uses the real raw CSV and is skipped when it is absent.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from backend.external_data import hgb_uci_pipeline as pipe
from backend.external_data.uci_bankruptcy import TARGET_COLUMN
from backend.ml_engine.contracts import ModelMetadata
from backend.ml_engine.hist_gradient_boosting import (
    HistGradientBoostingArtifact,
    run_hist_gradient_boosting_inference,
)

N_FEATURES = 94
N_ROWS = 600


def _write_synthetic_csv(path: Path, *, seed: int = 0) -> None:
    rng = np.random.default_rng(seed)
    X = rng.uniform(0.0, 1.0, size=(N_ROWS, N_FEATURES))
    score = X[:, 0] + 0.5 * X[:, 1] + rng.normal(0.0, 0.15, size=N_ROWS)
    y = (score > np.quantile(score, 0.92)).astype(int)
    # Raw UCI headers carry a leading space, which the pipeline must strip.
    columns = [f" feat_{i}" for i in range(N_FEATURES)]
    frame = pd.DataFrame(X, columns=pd.Index(columns))
    frame.insert(0, TARGET_COLUMN, y)
    frame[" Net Income Flag"] = 1
    frame.to_csv(path, index=False)


@pytest.fixture(scope="module")
def synthetic_run(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[Path, Path, pipe.TrainedHGB, HistGradientBoostingArtifact | None]:
    root = tmp_path_factory.mktemp("hgb_uci")
    csv_path = root / "data.csv"
    _write_synthetic_csv(csv_path)
    out_dir = root / "artifact"
    trained, artifact = pipe.run_pipeline(csv_path, out_dir)
    return csv_path, out_dir, trained, artifact


def test_clean_feature_names_strips_and_rejects_duplicates() -> None:
    assert pipe.clean_feature_names([" a", "b ", " c "]) == ["a", "b", "c"]
    with pytest.raises(ValueError):
        pipe.clean_feature_names([" a", "a "])


def test_build_feature_frame_drops_target_and_constant(tmp_path: Path) -> None:
    csv_path = tmp_path / "data.csv"
    _write_synthetic_csv(csv_path)
    frame, y = pipe.build_feature_frame(csv_path)
    assert frame.shape == (N_ROWS, N_FEATURES)
    assert "Net Income Flag" not in frame.columns
    assert TARGET_COLUMN not in frame.columns
    assert list(frame.columns)[0] == "feat_0"
    assert set(np.unique(y)) == {0, 1}
    assert len(y) == N_ROWS


def test_select_threshold_is_deterministic_and_in_unit_interval() -> None:
    rng = np.random.default_rng(1)
    X = rng.uniform(size=(300, 6))
    y = (X[:, 0] + rng.normal(0.0, 0.2, size=300) > 0.85).astype(int)
    t1 = pipe.select_threshold(X, y)
    t2 = pipe.select_threshold(X, y)
    assert t1 == t2
    assert 0.0 <= t1 <= 1.0


def test_pipeline_is_deterministic(
    synthetic_run: tuple[Path, Path, pipe.TrainedHGB, HistGradientBoostingArtifact | None],
) -> None:
    csv_path, _, trained, _ = synthetic_run
    again = pipe.train_hgb(csv_path)
    assert again.threshold == trained.threshold
    assert again.training_fingerprint == trained.training_fingerprint
    assert again.feature_names == trained.feature_names
    assert again.heldout == trained.heldout


def test_artifact_files_and_metadata_contract(
    synthetic_run: tuple[Path, Path, pipe.TrainedHGB, HistGradientBoostingArtifact | None],
) -> None:
    _, out_dir, trained, artifact = synthetic_run
    assert (out_dir / "hist_gradient_boosting_model.joblib").is_file()
    meta_path = out_dir / "hist_gradient_boosting_metadata.json"
    meta = ModelMetadata.model_validate_json(meta_path.read_text(encoding="utf-8"))
    assert len(meta.feature_names) == N_FEATURES
    assert meta.feature_names == trained.feature_names
    assert meta.random_state == pipe.RANDOM_STATE == 42
    assert meta.model_type == "hist_gradient_boosting"
    assert meta.feature_schema_version == pipe.UCI_FEATURE_SCHEMA_VERSION
    assert meta.threshold == trained.threshold
    assert len(meta.training_fingerprint) == 64
    assert artifact is not None and artifact.is_valid


def test_reloaded_inference_matches_predict_proba(
    synthetic_run: tuple[Path, Path, pipe.TrainedHGB, HistGradientBoostingArtifact | None],
) -> None:
    csv_path, _, trained, artifact = synthetic_run
    assert artifact is not None
    frame, _ = pipe.build_feature_frame(csv_path)
    for idx in (0, 17, 333):
        row = frame.iloc[idx]
        result = run_hist_gradient_boosting_inference(
            artifact, {str(k): float(v) for k, v in row.items()}
        )
        expected = float(trained.model.predict_proba(row.to_numpy().reshape(1, -1))[0, 1])
        assert result["status"] == "available"
        assert result["probability"] == pytest.approx(expected, abs=1e-12)
        assert result["classification"] == (expected >= trained.threshold)


def test_missing_feature_yields_insufficient_features(
    synthetic_run: tuple[Path, Path, pipe.TrainedHGB, HistGradientBoostingArtifact | None],
) -> None:
    csv_path, _, _, artifact = synthetic_run
    assert artifact is not None
    frame, _ = pipe.build_feature_frame(csv_path)
    features = {str(k): float(v) for k, v in frame.iloc[0].items()}
    del features["feat_5"]
    result = run_hist_gradient_boosting_inference(artifact, features)
    assert result["status"] == "insufficient_features"
    assert result["probability"] is None
    assert "feat_5" in result["missing_features"]


def test_build_metadata_rejects_wrong_feature_count(
    synthetic_run: tuple[Path, Path, pipe.TrainedHGB, HistGradientBoostingArtifact | None],
) -> None:
    _, _, trained, _ = synthetic_run
    bad = pipe.TrainedHGB(
        model=trained.model,
        feature_names=trained.feature_names[:-1],
        threshold=trained.threshold,
        n_train=trained.n_train,
        n_train_positive=trained.n_train_positive,
        n_test=trained.n_test,
        n_test_positive=trained.n_test_positive,
        training_fingerprint=trained.training_fingerprint,
        heldout=trained.heldout,
    )
    with pytest.raises(ValueError):
        pipe.build_metadata(bad, "0" * 64)


def test_real_csv_reproduces_benchmark_split(tmp_path: Path) -> None:
    if not pipe.DEFAULT_CSV.is_file():
        pytest.skip("raw UCI CSV not present")
    trained, artifact = pipe.run_pipeline(pipe.DEFAULT_CSV, tmp_path)
    assert len(trained.feature_names) == 94
    assert trained.n_train == 5455 and trained.n_train_positive == 176
    assert trained.heldout["average_precision"] == pytest.approx(0.5237701196611643, abs=1e-9)
    assert trained.heldout["roc_auc"] == pytest.approx(0.9539944903581268, abs=1e-9)
    assert artifact is not None and artifact.is_valid
