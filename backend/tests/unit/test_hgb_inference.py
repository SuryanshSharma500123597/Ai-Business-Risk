"""Dedicated HGB inference tests for M7-B.

Covers model configuration, artifact persistence/reload, inference,
feature validation, error handling, and threshold boundary values.

These tests use only synthetic data and temporary directories —
they never touch the UCI benchmark raw data or production artifacts.
"""

from __future__ import annotations

import json
import math
import shutil
import tempfile
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier

from backend.ml_engine.contracts import ModelMetadata, Provenance
from backend.ml_engine.hist_gradient_boosting import (
    load_hist_gradient_boosting_artifact,
    run_hist_gradient_boosting_inference,
)
from backend.ml_engine.models import (
    HIST_GRADIENT_BOOSTING_CONFIG,
    HIST_GRADIENT_BOOSTING_N_FEATURES,
    FittedHistGradientBoosting,
    predict_historic_gradient_boosting,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_metadata(
    *,
    feature_names: list[str] | None = None,
    threshold: float = 0.0415,
    model_type: str = "hist_gradient_boosting",
    model_version: str = "1.0.0",
) -> ModelMetadata:
    n = len(feature_names) if feature_names else HIST_GRADIENT_BOOSTING_N_FEATURES
    return ModelMetadata(
        model_type=model_type,
        model_version=model_version,
        feature_schema_version="1.0.0",
        feature_names=list(feature_names) if feature_names else [f"f{i}" for i in range(n)],
        config=dict(HIST_GRADIENT_BOOSTING_CONFIG),
        random_state=42,
        threshold=threshold,
        provenance=Provenance(
            generator_seeds=[42],
            registry_version="1.0.0",
            feature_schema_version="1.0.0",
            model_version=model_version,
            random_state=42,
            input_fingerprint="test",
        ),
    )


def _persist_model_and_metadata(
    tmpdir: Path,
    n_features: int,
    threshold: float = 0.0415,
) -> tuple[Path, Path, list[str]]:
    """Train a small HGB model, persist model + metadata, return paths + feature names."""
    feature_names = [f"f{i:03d}" for i in range(n_features)]
    X = np.random.default_rng(42).uniform(0, 1, size=(100, n_features))
    y = (X[:, 0] + X[:, 1] > 1.0).astype(int)

    model = HistGradientBoostingClassifier(**HIST_GRADIENT_BOOSTING_CONFIG)
    model.fit(X, y)

    model_path = tmpdir / "hist_gradient_boosting_model.joblib"
    metadata_path = tmpdir / "hist_gradient_boosting_metadata.json"
    joblib.dump(model, model_path)

    metadata = _make_metadata(feature_names=feature_names, threshold=threshold)
    metadata_path.write_text(metadata.model_dump_json(indent=2), encoding="utf-8")

    return model_path, metadata_path, feature_names


# ---------------------------------------------------------------------------
# A. Model configuration tests
# ---------------------------------------------------------------------------

class TestModelConfiguration:
    def test_config_is_random_state_only(self):
        assert HIST_GRADIENT_BOOSTING_CONFIG == {"random_state": 42}
        assert "max_iter" not in HIST_GRADIENT_BOOSTING_CONFIG
        assert "early_stopping" not in HIST_GRADIENT_BOOSTING_CONFIG

    def test_n_features_is_94(self):
        # The old test asserted 95, which was wrong: ' Net Income Flag' is constant and is
        # dropped, so the trained schema has 94 features (see test_hgb_uci_pipeline.py).
        assert HIST_GRADIENT_BOOSTING_N_FEATURES == 94

    def test_fitted_dataclass_exists(self):
        from dataclasses import fields
        field_names = {f.name for f in fields(FittedHistGradientBoosting)}
        assert "model" in field_names
        assert "feature_names" in field_names
        assert "threshold" in field_names
        assert "random_state" in field_names
        assert "config" in field_names

    def test_predict_function_has_required_threshold(self):
        import inspect
        sig = inspect.signature(predict_historic_gradient_boosting)
        assert "threshold" in sig.parameters
        assert sig.parameters["threshold"].default is inspect.Parameter.empty


# ---------------------------------------------------------------------------
# B. Artifact persistence / reload tests
# ---------------------------------------------------------------------------

class TestArtifactLifecycle:
    def test_persist_and_reload_roundtrip(self):
        tmpdir = Path(tempfile.mkdtemp(prefix="m7_hgb_roundtrip_"))
        try:
            model_path, metadata_path, feature_names = _persist_model_and_metadata(tmpdir, 5)
            assert model_path.is_file()
            assert metadata_path.is_file()

            artifact = load_hist_gradient_boosting_artifact(model_path, metadata_path)
            assert artifact is not None
            assert artifact.is_valid
            assert artifact.metadata.model_type == "hist_gradient_boosting"
            assert artifact.metadata.random_state == 42
            assert artifact.metadata.threshold == 0.0415
            assert len(artifact.metadata.feature_names) == 5
            assert artifact.metadata.feature_names == feature_names
            assert artifact.model is not None
        finally:
            shutil.rmtree(tmpdir)

    def test_loaded_model_produces_valid_probabilities(self):
        tmpdir = Path(tempfile.mkdtemp(prefix="m7_hgb_probs_"))
        try:
            model_path, metadata_path, feature_names = _persist_model_and_metadata(tmpdir, 5)
            artifact = load_hist_gradient_boosting_artifact(model_path, metadata_path)
            assert artifact is not None

            assert artifact.model is not None
            X = np.random.default_rng(7).uniform(0, 1, size=(10, 5))
            for row in X:
                probs = artifact.model.predict_proba(row.reshape(1, -1))[0]
                assert np.all(np.isfinite(probs))
                assert np.all((probs >= 0.0) & (probs <= 1.0))
        finally:
            shutil.rmtree(tmpdir)

    def test_metadata_survives_serialization(self):
        tmpdir = Path(tempfile.mkdtemp(prefix="m7_hgb_meta_"))
        try:
            model_path, metadata_path, feature_names = _persist_model_and_metadata(tmpdir, 3)
            raw = metadata_path.read_text(encoding="utf-8")
            parsed = json.loads(raw)
            assert parsed["model_type"] == "hist_gradient_boosting"
            assert parsed["threshold"] == 0.0415
            assert parsed["random_state"] == 42
            assert parsed["config"] == {"random_state": 42}
            assert len(parsed["feature_names"]) == 3
        finally:
            shutil.rmtree(tmpdir)

    def test_roundtrip_is_deterministic(self):
        tmpdir = Path(tempfile.mkdtemp(prefix="m7_hgb_det_"))
        try:
            model_path, metadata_path, feature_names = _persist_model_and_metadata(tmpdir, 5)
            artifact1 = load_hist_gradient_boosting_artifact(model_path, metadata_path)
            assert artifact1 is not None
            artifact2 = load_hist_gradient_boosting_artifact(model_path, metadata_path)
            assert artifact2 is not None
            assert artifact1.model is not None and artifact2.model is not None
            X = np.array([[0.1, 0.2, 0.3, 0.4, 0.5]])
            p1 = artifact1.model.predict_proba(X)[0, 1]
            p2 = artifact2.model.predict_proba(X)[0, 1]
            assert p1 == p2
        finally:
            shutil.rmtree(tmpdir)


# ---------------------------------------------------------------------------
# C. Inference tests
# ---------------------------------------------------------------------------

class TestInference:
    def test_valid_inference_returns_available(self):
        tmpdir = Path(tempfile.mkdtemp(prefix="m7_hgb_valid_"))
        try:
            model_path, metadata_path, feature_names = _persist_model_and_metadata(tmpdir, 5)
            artifact = load_hist_gradient_boosting_artifact(model_path, metadata_path)
            assert artifact is not None
            features = {name: float(i) / 10.0 for i, name in enumerate(feature_names)}
            result = run_hist_gradient_boosting_inference(artifact, features)
            assert result["status"] == "available"
            assert result["unavailable"] is False
            assert result["probability"] is not None
            assert math.isfinite(result["probability"])
            assert 0.0 <= result["probability"] <= 1.0
            assert result["threshold"] == 0.0415
            assert result["model_type"] == "hist_gradient_boosting"
            assert result["feature_count"] == 5
            assert result["missing_features"] == []
        finally:
            shutil.rmtree(tmpdir)

    def test_none_artifact_returns_unavailable(self):
        result = run_hist_gradient_boosting_inference(None)
        assert result["status"] == "unavailable"
        assert result["unavailable"] is True
        assert result["probability"] is None
        assert result["classification"] is False
        assert result["feature_count"] == 0

    def test_missing_features_returns_insufficient_features(self):
        tmpdir = Path(tempfile.mkdtemp(prefix="m7_hgb_missing_"))
        try:
            model_path, metadata_path, feature_names = _persist_model_and_metadata(tmpdir, 5)
            artifact = load_hist_gradient_boosting_artifact(model_path, metadata_path)
            assert artifact is not None
            result = run_hist_gradient_boosting_inference(artifact, {feature_names[0]: 0.5})
            assert result["status"] == "insufficient_features"
            assert result["unavailable"] is True
            assert result["probability"] is None
            assert len(result["missing_features"]) == 4
        finally:
            shutil.rmtree(tmpdir)

    def test_empty_features_returns_insufficient_features(self):
        tmpdir = Path(tempfile.mkdtemp(prefix="m7_hgb_empty_"))
        try:
            model_path, metadata_path, feature_names = _persist_model_and_metadata(tmpdir, 5)
            artifact = load_hist_gradient_boosting_artifact(model_path, metadata_path)
            assert artifact is not None
            result = run_hist_gradient_boosting_inference(artifact, {})
            assert result["status"] == "insufficient_features"
            assert result["unavailable"] is True
            assert result["probability"] is None
        finally:
            shutil.rmtree(tmpdir)

    def test_none_features_returns_insufficient_features(self):
        tmpdir = Path(tempfile.mkdtemp(prefix="m7_hgb_nonefeat_"))
        try:
            model_path, metadata_path, feature_names = _persist_model_and_metadata(tmpdir, 5)
            artifact = load_hist_gradient_boosting_artifact(model_path, metadata_path)
            assert artifact is not None
            result = run_hist_gradient_boosting_inference(artifact, None)
            assert result["status"] == "insufficient_features"
            assert result["unavailable"] is True
            assert result["probability"] is None
        finally:
            shutil.rmtree(tmpdir)

    def test_nan_feature_returns_insufficient_features(self):
        tmpdir = Path(tempfile.mkdtemp(prefix="m7_hgb_nan_"))
        try:
            model_path, metadata_path, feature_names = _persist_model_and_metadata(tmpdir, 5)
            artifact = load_hist_gradient_boosting_artifact(model_path, metadata_path)
            assert artifact is not None
            features = {name: float(i) / 10.0 for i, name in enumerate(feature_names)}
            features[feature_names[0]] = float("nan")
            result = run_hist_gradient_boosting_inference(artifact, features)
            assert result["status"] == "insufficient_features"
            assert result["unavailable"] is True
            assert result["probability"] is None
            assert feature_names[0] in result["missing_features"]
        finally:
            shutil.rmtree(tmpdir)

    def test_infinity_feature_returns_insufficient_features(self):
        tmpdir = Path(tempfile.mkdtemp(prefix="m7_hgb_inf_"))
        try:
            model_path, metadata_path, feature_names = _persist_model_and_metadata(tmpdir, 5)
            artifact = load_hist_gradient_boosting_artifact(model_path, metadata_path)
            assert artifact is not None
            features = {name: float(i) / 10.0 for i, name in enumerate(feature_names)}
            features[feature_names[0]] = float("inf")
            result = run_hist_gradient_boosting_inference(artifact, features)
            assert result["status"] == "insufficient_features"
            assert result["unavailable"] is True
            assert result["probability"] is None
        finally:
            shutil.rmtree(tmpdir)

    def test_extra_features_are_ignored(self):
        tmpdir = Path(tempfile.mkdtemp(prefix="m7_hgb_extra_"))
        try:
            model_path, metadata_path, feature_names = _persist_model_and_metadata(tmpdir, 3)
            artifact = load_hist_gradient_boosting_artifact(model_path, metadata_path)
            assert artifact is not None
            features = {name: float(i) / 10.0 for i, name in enumerate(feature_names)}
            features["extra_unknown_feature"] = 999.0
            result = run_hist_gradient_boosting_inference(artifact, features)
            assert result["status"] == "available"
            assert result["unavailable"] is False
            assert result["probability"] is not None
        finally:
            shutil.rmtree(tmpdir)

    def test_reordered_features_produce_same_result(self):
        tmpdir = Path(tempfile.mkdtemp(prefix="m7_hgb_reorder_"))
        try:
            model_path, metadata_path, feature_names = _persist_model_and_metadata(tmpdir, 4)
            artifact = load_hist_gradient_boosting_artifact(model_path, metadata_path)
            assert artifact is not None
            base = {name: float(i) / 10.0 for i, name in enumerate(feature_names)}
            result1 = run_hist_gradient_boosting_inference(artifact, base)
            reversed_feat = {name: base[name] for name in reversed(feature_names)}
            result2 = run_hist_gradient_boosting_inference(artifact, reversed_feat)
            assert result1["probability"] == result2["probability"]
            assert result1["status"] == result2["status"] == "available"
        finally:
            shutil.rmtree(tmpdir)


# ---------------------------------------------------------------------------
# D. Artifact error tests
# ---------------------------------------------------------------------------

class TestArtifactErrors:
    def test_missing_model_file_returns_none(self):
        tmpdir = Path(tempfile.mkdtemp(prefix="m7_hgb_missing_model_"))
        try:
            metadata_path = tmpdir / "metadata.json"
            metadata_path.write_text('{"model_type": "hist_gradient_boosting"}', encoding="utf-8")
            missing_model = tmpdir / "nonexistent.joblib"
            result = load_hist_gradient_boosting_artifact(missing_model, metadata_path)
            assert result is None
        finally:
            shutil.rmtree(tmpdir)

    def test_corrupted_metadata_returns_none(self):
        tmpdir = Path(tempfile.mkdtemp(prefix="m7_hgb_corrupt_"))
        try:
            model_path = tmpdir / "model.joblib"
            metadata_path = tmpdir / "metadata.json"
            model_path.write_bytes(b"not a joblib file")
            metadata_path.write_text("this is not valid json {{{", encoding="utf-8")
            result = load_hist_gradient_boosting_artifact(model_path, metadata_path)
            assert result is None
        finally:
            shutil.rmtree(tmpdir)

    def test_invalid_threshold_rejected(self):
        tmpdir = Path(tempfile.mkdtemp(prefix="m7_hgb_badthresh_"))
        try:
            model_path, metadata_path, feature_names = _persist_model_and_metadata(
                tmpdir, 3, threshold=-1.0
            )
            result = load_hist_gradient_boosting_artifact(model_path, metadata_path)
            assert result is None
        finally:
            shutil.rmtree(tmpdir)

    def test_threshold_above_one_rejected(self):
        tmpdir = Path(tempfile.mkdtemp(prefix="m7_hgb_thresh11_"))
        try:
            model_path, metadata_path, feature_names = _persist_model_and_metadata(
                tmpdir, 3, threshold=1.1
            )
            result = load_hist_gradient_boosting_artifact(model_path, metadata_path)
            assert result is None
        finally:
            shutil.rmtree(tmpdir)

    def test_threshold_nan_rejected(self):
        tmpdir = Path(tempfile.mkdtemp(prefix="m7_hgb_threshnan_"))
        try:
            model_path, metadata_path, feature_names = _persist_model_and_metadata(
                tmpdir, 3, threshold=float("nan")
            )
            result = load_hist_gradient_boosting_artifact(model_path, metadata_path)
            assert result is None
        finally:
            shutil.rmtree(tmpdir)

    def test_threshold_pos_inf_rejected(self):
        tmpdir = Path(tempfile.mkdtemp(prefix="m7_hgb_threshpinf_"))
        try:
            model_path, metadata_path, feature_names = _persist_model_and_metadata(
                tmpdir, 3, threshold=float("inf")
            )
            result = load_hist_gradient_boosting_artifact(model_path, metadata_path)
            assert result is None
        finally:
            shutil.rmtree(tmpdir)

    def test_threshold_neg_inf_rejected(self):
        tmpdir = Path(tempfile.mkdtemp(prefix="m7_hgb_threshninf_"))
        try:
            model_path, metadata_path, feature_names = _persist_model_and_metadata(
                tmpdir, 3, threshold=float("-inf")
            )
            result = load_hist_gradient_boosting_artifact(model_path, metadata_path)
            assert result is None
        finally:
            shutil.rmtree(tmpdir)

    def test_threshold_zero_accepted(self):
        tmpdir = Path(tempfile.mkdtemp(prefix="m7_hgb_thresh0_"))
        try:
            model_path, metadata_path, feature_names = _persist_model_and_metadata(
                tmpdir, 3, threshold=0.0
            )
            result = load_hist_gradient_boosting_artifact(model_path, metadata_path)
            assert result is not None
            assert result.metadata.threshold == 0.0
        finally:
            shutil.rmtree(tmpdir)

    def test_threshold_one_accepted(self):
        tmpdir = Path(tempfile.mkdtemp(prefix="m7_hgb_thresh1_"))
        try:
            model_path, metadata_path, feature_names = _persist_model_and_metadata(
                tmpdir, 3, threshold=1.0
            )
            result = load_hist_gradient_boosting_artifact(model_path, metadata_path)
            assert result is not None
            assert result.metadata.threshold == 1.0
        finally:
            shutil.rmtree(tmpdir)