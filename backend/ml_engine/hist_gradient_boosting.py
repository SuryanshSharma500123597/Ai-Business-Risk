from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier

from backend.ml_engine.contracts import ModelMetadata
from backend.ml_engine.models import predict_historic_gradient_boosting

MODEL_ARTIFACT_FILENAME = "hist_gradient_boosting_model.joblib"
MODEL_METADATA_FILENAME = "hist_gradient_boosting_metadata.json"

@dataclass
class HistGradientBoostingArtifact:
    """Artifact container for a fitted HGB model."""
    model_path: Path
    metadata_path: Path
    metadata: ModelMetadata
    model: HistGradientBoostingClassifier | None = None

    @property
    def is_valid(self) -> bool:
        """Check if the artifact files exist and are readable."""
        return self.model_path.is_file() and self.metadata_path.is_file()


def _is_valid_threshold(threshold: Any) -> bool:
    """Validate that a threshold is numeric, finite, and in [0, 1]."""
    if not isinstance(threshold, (int, float)):
        return False
    if isinstance(threshold, bool):
        return False
    if not math.isfinite(threshold):
        return False
    if not 0.0 <= threshold <= 1.0:
        return False
    return True


def load_hist_gradient_boosting_artifact(
    model_path: Path | str,
    metadata_path: Path | str | None = None,
) -> HistGradientBoostingArtifact | None:
    """Load a fitted HGB artifact from disk.

    Returns None if the artifact does not exist or is corrupt.
    """
    mp = Path(model_path)
    mfp = Path(metadata_path) if metadata_path else mp.parent / MODEL_METADATA_FILENAME

    if not mp.is_file() or not mfp.is_file():
        return None

    try:
        metadata = ModelMetadata.model_validate_json(mfp.read_text(encoding="utf-8"))
        if not _is_valid_threshold(metadata.threshold):
            return None
        model = joblib.load(mp)
        artifact = HistGradientBoostingArtifact(
            model_path=mp,
            metadata_path=mfp,
            metadata=metadata,
            model=model,
        )
        if metadata.feature_names:
            artifact.metadata.feature_names = list(metadata.feature_names)
        elif hasattr(model, "feature_names_in_"):
            artifact.metadata.feature_names = list(model.feature_names_in_)
        return artifact
    except Exception:
        return None


def run_hist_gradient_boosting_inference(
    artifact: HistGradientBoostingArtifact | None,
    features: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Run inference with a fitted HGB model.

    Parameters
    ----------
    artifact: HistGradientBoostingArtifact | None
        The fitted model artifact; ``None`` yields an unavailable result.
    features: dict[str, float] | None
        Feature dict mapping feature names to values. If None or empty,
        returns an unavailable result.

    Returns
    -------
    dict with keys: probability, classification, threshold, model_type,
    feature_schema_version, model_version, missing_features, unavailable
    """
    # Report the versions of the artifact actually used (legacy defaults only when there is none).
    loaded_meta = getattr(artifact, "metadata", None) if artifact is not None else None
    schema_version = loaded_meta.feature_schema_version if loaded_meta else "1.0.0"
    model_version = loaded_meta.model_version if loaded_meta else "1.0.0"

    if artifact is None or not artifact.is_valid:
        meta = getattr(artifact, "metadata", None) if artifact is not None else None
        threshold = meta.threshold if meta else 0.5
        return {
            "status": "unavailable",
            "probability": None,
            "classification": False,
            "threshold": threshold,
            "model_type": "hist_gradient_boosting",
            "feature_schema_version": schema_version,
            "model_version": model_version,
            "missing_features": True,
            "unavailable": True,
            "feature_count": 0,
        }

    # Convert feature dict to numpy array aligned with the model's expected schema
    feature_names = artifact.metadata.feature_names or []
    n_features = len(feature_names)

    if not features or n_features == 0:
        meta = getattr(artifact, "metadata", None)
        threshold = meta.threshold if meta else 0.5
        return {
            "status": "insufficient_features",
            "probability": None,
            "classification": False,
            "threshold": threshold,
            "model_type": "hist_gradient_boosting",
            "feature_schema_version": schema_version,
            "model_version": model_version,
            "missing_features": True,
            "unavailable": True,
            "feature_count": n_features,
        }

    # Build feature vector aligned with the model's expected schema
    frame = np.zeros((1, n_features))
    missing = []
    for i, name in enumerate(feature_names):
        if name in features and features[name] is not None:
            val = features[name]
            if val is None or not np.isfinite(val):
                missing.append(name)
                continue
            frame[0, i] = float(val)
        else:
            missing.append(name)

    # If any features are missing or invalid, do not fabricate predictions
    if missing:
        threshold = artifact.metadata.threshold if artifact.metadata else 0.5
        return {
            "status": "insufficient_features",
            "probability": None,
            "classification": False,
            "threshold": threshold,
            "model_type": "hist_gradient_boosting",
            "feature_schema_version": schema_version,
            "model_version": model_version,
            "missing_features": missing,
            "unavailable": True,
            "feature_count": n_features,
        }

    # Run inference
    result = predict_historic_gradient_boosting(
        artifact.model,
        frame[0],
        threshold=artifact.metadata.threshold,
    )

    result["status"] = "available"
    result["feature_schema_version"] = schema_version
    result["model_version"] = model_version
    result["missing_features"] = missing
    result["unavailable"] = False
    result["feature_count"] = n_features
    return result