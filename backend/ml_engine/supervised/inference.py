"""Supervised bankruptcy-filing models: guarded inference (experimental).

A third output, separate from the deterministic risk score and the Isolation Forest. Nothing here
changes either. Models were trained on US public non-financial companies with annual reports and
have no independent test (docs/ml-engine/supervised-integration.md).

A model file runs code when loaded, so its SHA-256 is checked first. A model is never fed an
incomplete statement: missing required amounts give ``insufficient_inputs``, not a score.
"""

from __future__ import annotations

import hashlib
import io
import logging
import math
import sys
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import joblib
import pandas as pd

from backend.data_engine.contracts import CompanyDataset
from backend.ml_engine.supervised import app_model
from backend.risk_engine.period_basis import (
    PERIODS_PER_YEAR,
    Period,
    consecutive_run,
    frequency_of,
)

logger = logging.getLogger(__name__)

VERSION = "bankruptcy-app-v1"
MODEL_DIR = Path(__file__).resolve().parents[3] / "data/models/application/bankruptcy-v1"
TASK = (
    "Would a US company with these annual figures file for Chapter 7 or 11 bankruptcy within "
    "365 days of its annual report?"
)
HORIZON_DAYS = 365
FLOWS = ("revenue", "interest_expense", "ocf", "capex")
#: The research found only inventory and payables safe to leave out.
OPTIONAL = ("inventory", "payables")
REQUIRED = tuple(name for name in app_model.CURRENT if name not in OPTIONAL)


@dataclass(frozen=True)
class Spec:
    name: str
    file: str
    sha256: str
    chosen: bool
    recall: float  # 2022 to March 2025, at the saved threshold (previously examined data)
    precision: float


SPECS = (
    Spec(
        "CatBoost",
        "CatBoost.joblib",
        "2a05e7e93d6e2d49b9a636f4ad555d4d44a4e9edc6c2d890c0844bee9c037fc7",
        True,
        0.41,
        0.047,
    ),
    Spec(
        "Random Forest",
        "RandomForest.joblib",
        "d89519212a738dcd2c243e2f4c58e155f9ad2d4e0d0363df183f20d8294be8ae",
        False,
        0.32,
        0.041,
    ),
    Spec(
        "Histogram Gradient Boosting",
        "HGB.joblib",
        "acf064f5f8653845d0997181dd613c7fb2cc958b5f5e7ca70d4ecc3fd034694a",
        False,
        0.54,
        0.042,
    ),
    Spec(
        "Logistic Regression",
        "LogisticRegression.joblib",
        "109fa87a78d604d12fa1bb855dfe1784f481bb13461413fe3474f5a69df450f0",
        False,
        0.32,
        0.039,
    ),
)

LIMITATIONS = (
    "Experimental. Trained on US public non-financial companies; not validated for Indian, "
    "European, private or small businesses.",
    "No independent test exists yet.",
    "About 19 of every 20 flags are wrong, and many bankruptcies are missed.",
    "A flag or no flag is not part of the risk score and does not change it.",
    "A model score is not a dependable probability of bankruptcy.",
)


@dataclass(frozen=True)
class Statements:
    """The model's input row, or why there is none."""

    row: dict[str, Any] | None = None
    basis: str = ""
    period_end: str = ""
    missing: list[str] = field(default_factory=list)
    reason: str = ""
    warnings: list[str] = field(default_factory=list)


def _year(window: list[Period]) -> dict[str, float | None]:
    """One annual statement from one or several periods: flows summed, balances at the end."""
    latest = window[-1]
    out: dict[str, float | None] = {name: latest.get(name) for name in app_model.CURRENT}
    for name in FLOWS:
        values = [period.get(name) for period in window]
        # a flow blank in any period is unknown for the year: never a partial sum
        out[name] = None if any(v is None for v in values) else math.fsum(values)  # type: ignore[arg-type]
    return out


def build_statements(dataset: CompanyDataset) -> Statements:
    periods = [period.model_dump(mode="python") for period in dataset.periods]
    if not periods:
        return Statements(reason="no financial periods are stored")
    frequency = frequency_of(periods[-1])
    per_year = PERIODS_PER_YEAR.get(frequency)
    if per_year is None:
        return Statements(reason="the reporting frequency is not recorded")
    run = consecutive_run(periods)
    if len(run) < per_year:
        return Statements(
            reason=f"needs a full year: {per_year} consecutive {frequency} periods; "
            f"{len(run)} are available"
        )
    current = _year(run[-per_year:])
    warnings: list[str] = []
    basis = "annual_statement"
    if frequency != "annual":
        basis = f"built_from_{per_year}_{frequency}_periods"
        warnings.append(
            f"The models were trained on annual reports. This year was built from {per_year} "
            f"{frequency} periods, which has not been validated."
        )
    missing = [name for name in REQUIRED if current[name] is None]
    if missing:
        return Statements(basis=basis, missing=missing, reason="required amounts are missing")
    for name in ("total_assets", "current_liabilities"):
        if (current[name] or 0.0) <= 0:
            return Statements(basis=basis, reason=f"{name} must be above zero")
    absent = [name for name in OPTIONAL if current[name] is None]
    if absent:
        warnings.append(f"Not entered and left blank: {', '.join(absent)}.")

    previous: dict[str, float | None] = {}
    if len(run) >= 2 * per_year:
        previous = _year(run[-2 * per_year : -per_year])
    if not previous or any(previous[name] is None for name in app_model.PREVIOUS):
        warnings.append(
            "The previous year is missing or incomplete, so changes over the year are unknown; "
            "the models find fewer bankruptcies without them."
        )
    row: dict[str, Any] = dict(current)
    row |= {f"prev_{name}": previous.get(name) for name in app_model.PREVIOUS}
    row["sector"] = str(dataset.profile.sector.value)
    return Statements(
        row=row, basis=basis, period_end=str(periods[-1].get("period_end")), warnings=warnings
    )


@lru_cache(maxsize=len(SPECS))
def load_model(path: str, expected_sha256: str) -> app_model.AppModel:
    """Load a model whose bytes match the recorded hash. Failures are not cached."""
    content = Path(path).read_bytes()
    if hashlib.sha256(content).hexdigest() != expected_sha256:
        raise ValueError("model file does not match its recorded SHA-256")
    # the saved objects name their class ``app_model.AppModel``
    sys.modules.setdefault("app_model", app_model)
    model = joblib.load(io.BytesIO(content))
    if not isinstance(model, app_model.AppModel):
        raise ValueError("model file is not the expected kind of object")
    return model


def _score(spec: Spec, frame: pd.DataFrame, model_dir: Path) -> dict[str, Any]:
    found: dict[str, Any] = {
        "name": spec.name,
        "chosen": spec.chosen,
        "recall": spec.recall,
        "precision": spec.precision,
        "status": "unavailable",
        "flagged": None,
        "model_score": None,
        "flag_threshold": None,
        "error": None,
    }
    try:
        model = load_model(str(model_dir / spec.file), spec.sha256)
        score = float(model.probability(frame)[0])
        threshold = float(model.thresholds["0.05"])
        if not math.isfinite(score):
            raise ValueError("model returned a non-finite score")
    except FileNotFoundError:
        found["error"] = "model file is not installed"
    except ImportError:
        found["error"] = "a library this model needs is not installed"
    except Exception as exc:  # noqa: BLE001 - one model's failure must not stop the others
        logger.warning("bankruptcy model %s failed: %s", spec.name, type(exc).__name__)
        found["error"] = "the model could not be loaded or run"
    else:
        found |= {
            "status": "scored",
            "model_score": score,
            "flag_threshold": threshold,
            "flagged": score >= threshold,
        }
    return found


def predict(dataset: CompanyDataset, model_dir: Path = MODEL_DIR) -> dict[str, Any]:
    """Every model's own output for the latest year. Never raises for missing data or files."""
    statements = build_statements(dataset)
    result: dict[str, Any] = {
        "version": VERSION,
        "experimental": True,
        "task": TASK,
        "horizon_days": HORIZON_DAYS,
        "status": "insufficient_inputs",
        "reason": statements.reason,
        "missing_inputs": statements.missing,
        "basis": statements.basis,
        "period_end": statements.period_end,
        "warnings": statements.warnings,
        "limitations": list(LIMITATIONS),
        "models": [],
    }
    if dataset.profile.data_origin == "synthetic":
        result["warnings"] = [
            "This company is synthetic: the output demonstrates the software and means nothing "
            "about a real business.",
            *statements.warnings,
        ]
    if statements.row is None:
        return result
    frame = pd.DataFrame([statements.row])
    result["models"] = [_score(spec, frame, model_dir) for spec in SPECS]
    scored = any(item["status"] == "scored" for item in result["models"])
    result["status"] = "scored" if scored else "unavailable"
    result["reason"] = "" if scored else "no model could be loaded"
    return result
