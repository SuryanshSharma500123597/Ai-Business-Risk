"""Basic HGB module sanity checks (pytest form of the former collection-time script)."""

from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Any, cast

import joblib
import numpy as np
import pytest
from sklearn.ensemble import HistGradientBoostingClassifier

from backend.ml_engine.contracts import ModelMetadata, Provenance
from backend.ml_engine.hist_gradient_boosting import (
    HistGradientBoostingArtifact,
    load_hist_gradient_boosting_artifact,
    run_hist_gradient_boosting_inference,
)
from backend.ml_engine.models import HIST_GRADIENT_BOOSTING_CONFIG

REQUIRED_KEYS = (
    "probability",
    "classification",
    "threshold",
    "model_type",
    "feature_schema_version",
    "model_version",
    "missing_features",
    "unavailable",
)


def test_unavailable_artifact_returns_no_probability() -> None:
    result = run_hist_gradient_boosting_inference(None)
    assert result["probability"] is None
    assert result["classification"] is False
    assert result["unavailable"] is True


def test_artifact_with_missing_files_is_unavailable() -> None:
    class MockArtifact:
        model_path = "/tmp/fake"
        metadata_path = "/tmp/fake"

        @property
        def is_valid(self) -> bool:
            return os.path.isfile(self.model_path) and os.path.isfile(self.metadata_path)

    result = run_hist_gradient_boosting_inference(
        cast(HistGradientBoostingArtifact, MockArtifact())
    )
    assert result["unavailable"] is True


def test_result_has_all_required_keys() -> None:
    result = run_hist_gradient_boosting_inference(None)
    for key in REQUIRED_KEYS:
        assert key in result, f"Missing key: {key}"


def _make_artifact_files(tmpdir: Path, threshold: float) -> tuple[Path, Path]:
    """Train a tiny model, write metadata with the given threshold, return both paths."""
    rng = np.random.default_rng(0)
    x = rng.random((50, 3))
    y = (x[:, 0] + x[:, 1] > 1.0).astype(int)
    model = HistGradientBoostingClassifier(**HIST_GRADIENT_BOOSTING_CONFIG)
    model.fit(x, y)
    model_path = tmpdir / "model.joblib"
    joblib.dump(model, model_path)
    metadata = ModelMetadata(
        model_type="hist_gradient_boosting",
        model_version="1.0.0",
        feature_schema_version="1.0.0",
        feature_names=[f"f{i}" for i in range(3)],
        config=dict(HIST_GRADIENT_BOOSTING_CONFIG),
        random_state=42,
        threshold=threshold,
        provenance=Provenance(
            generator_seeds=[42],
            registry_version="1.0.0",
            feature_schema_version="1.0.0",
            model_version="1.0.0",
            random_state=42,
            input_fingerprint="abc",
        ),
    )
    metadata_path = tmpdir / "metadata.json"
    metadata_path.write_text(metadata.model_dump_json(indent=2), encoding="utf-8")
    return model_path, metadata_path


@pytest.mark.parametrize("threshold", [-1.0, 1.1, math.nan, math.inf, -math.inf])
def test_invalid_threshold_is_rejected(tmp_path: Path, threshold: float) -> None:
    model_path, metadata_path = _make_artifact_files(tmp_path, threshold)
    assert load_hist_gradient_boosting_artifact(model_path, metadata_path) is None


@pytest.mark.parametrize("threshold", [0.0, 1.0])
def test_boundary_threshold_is_accepted(tmp_path: Path, threshold: float) -> None:
    model_path, metadata_path = _make_artifact_files(tmp_path, threshold)
    artifact = load_hist_gradient_boosting_artifact(model_path, metadata_path)
    assert artifact is not None
    assert artifact.metadata.threshold == threshold
    result: dict[str, Any] = run_hist_gradient_boosting_inference(
        artifact, {"f0": 0.9, "f1": 0.9, "f2": 0.1}
    )
    assert result["unavailable"] is False


def test_available_result_has_all_keys_and_reports_artifact_versions(tmp_path: Path) -> None:
    """Regression: a successful result used to lack feature_schema_version/model_version."""
    model_path, metadata_path = _make_artifact_files(tmp_path, 0.5)
    artifact = load_hist_gradient_boosting_artifact(model_path, metadata_path)
    assert artifact is not None
    artifact.metadata.model_version = "2.3.4"
    artifact.metadata.feature_schema_version = "7.8.9"
    features = {"f0": 0.9, "f1": 0.9, "f2": 0.1}

    available = run_hist_gradient_boosting_inference(artifact, features)
    insufficient = run_hist_gradient_boosting_inference(artifact, {"f0": 0.5})

    assert available["status"] == "available"
    assert insufficient["status"] == "insufficient_features"
    for result in (available, insufficient):
        for key in REQUIRED_KEYS:
            assert key in result, f"missing key {key} in {result['status']} result"
        assert result["model_version"] == "2.3.4"
        assert result["feature_schema_version"] == "7.8.9"
