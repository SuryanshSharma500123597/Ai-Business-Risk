"""Compare the application's SHAP attributions with an independent Shapley estimate.

Cases, reference and pass limits are fixed in ``docs/05_ml_engine/shap-check-protocol.md``,
written before the first run. Run once with ``python -m scripts.check_shap_attributions --run``.
No database, network or language model is used.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import shap
import sklearn

from backend.agents.nodes.orchestration import (
    EXPECTED_ANOMALY_RATE,
    _impute_undefined_leverage,
    _score_anomalies,
)
from backend.data_engine.contracts import (
    AnomalyInjection,
    AnomalyType,
    CompanyDataset,
    HealthStatus,
    Sector,
    SyntheticCompanyConfig,
)
from backend.data_engine.ingest.synthetic import generate_company
from backend.ml_engine.explain import attribute_row
from backend.ml_engine.features import build_feature_frame
from backend.ml_engine.models import fit_isolation_forest

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "docs" / "05_ml_engine" / "shap-check-protocol.md"
RESULTS = ROOT / "docs" / "05_ml_engine" / "shap-check-results.json"
HASHED = (
    "docs/05_ml_engine/shap-check-protocol.md",
    "scripts/check_shap_attributions.py",
    "backend/ml_engine/explain.py",
    "backend/ml_engine/models.py",
    "backend/ml_engine/features.py",
    "backend/agents/nodes/orchestration.py",
    "backend/data_engine/ingest/synthetic.py",
)

SEEDS = tuple(range(40001, 40010))
PERIODS = 24
INJECTIONS = (
    (AnomalyType.MARGIN_COLLAPSE, 0.5),
    (AnomalyType.RECEIVABLE_SPIKE, 0.8),
    (AnomalyType.COST_EXPLOSION, 0.5),
)
INJECTION_START = 16
INJECTION_MONTHS = 3
PERMUTATION_PAIRS = 1000
REFERENCE_SEED = 12345
BACKGROUND_ROWS = 50
BASE_TOLERANCE = 1e-9
MAX_DIFFERENCE_SHARE = 0.25

Predict = Callable[[np.ndarray], np.ndarray]


def reference_shapley(
    predict: Predict,
    row: np.ndarray,
    background: np.ndarray,
    *,
    pairs: int = PERMUTATION_PAIRS,
    seed: int = REFERENCE_SEED,
) -> tuple[np.ndarray, float, np.ndarray]:
    """Shapley values from antithetic permutation pairs (needs two or more features).

    The value of a feature set is the mean of ``predict`` over the background rows with
    those features taken from ``row``. Returns the values, the value of the empty set and
    the standard error of each value.
    """
    rng = np.random.default_rng(seed)
    features = row.size
    base = float(np.mean(predict(background)))
    full = float(predict(row[None, :])[0])
    pair_means = np.empty((pairs, features))
    for start in range(0, pairs, 50):
        drawn = [rng.permutation(features) for _ in range(min(50, pairs - start))]
        orders = [order for first in drawn for order in (first, first[::-1])]
        blocks = []
        for order in orders:
            current = background.copy()
            for feature in order[:-1]:
                current[:, feature] = row[feature]
                blocks.append(current.copy())
        outputs = np.asarray(predict(np.concatenate(blocks)))
        steps = outputs.reshape(len(orders), features - 1, len(background)).mean(axis=2)
        contributions = np.empty((len(orders), features))
        for index, order in enumerate(orders):
            contributions[index, order] = np.diff(np.concatenate(([base], steps[index], [full])))
        pair_means[start : start + len(drawn)] = (contributions[0::2] + contributions[1::2]) / 2
    error = pair_means.std(axis=0, ddof=1) / np.sqrt(pairs)
    return pair_means.mean(axis=0), base, error


def ranked(values: np.ndarray) -> list[int]:
    """Feature positions by absolute value, largest first, ties in column order."""
    return sorted(range(len(values)), key=lambda i: abs(values[i]), reverse=True)


def judge(application: np.ndarray, reference: np.ndarray) -> dict[str, Any]:
    """Apply the protocol's three pass limits to one flagged month."""
    app_order, reference_order = ranked(application), ranked(reference)
    top3 = all(i in reference_order[:5] for i in app_order[:3])
    signs = all(np.sign(application[i]) == np.sign(reference[i]) for i in app_order[:5])
    largest = float(np.max(np.abs(reference)))
    share = float(np.max(np.abs(application - reference)) / largest)
    return {
        "top3_in_reference_top5": bool(top3),
        "top5_signs_match": bool(signs),
        "max_difference_share": share,
        "passed": bool(top3 and signs and share <= MAX_DIFFERENCE_SHARE),
    }


def cases() -> list[tuple[int, str, SyntheticCompanyConfig]]:
    found = []
    for index, seed in enumerate(SEEDS):
        sector = list(Sector)[index // 3]
        health = list(HealthStatus)[index % 3]
        kind, magnitude = INJECTIONS[index % 3]
        injection = AnomalyInjection(
            type=kind,
            start_month=INJECTION_START,
            duration_months=INJECTION_MONTHS,
            magnitude=magnitude,
        )
        for variant, injected in (("clean", []), (kind.value, [injection])):
            config = SyntheticCompanyConfig(
                seed=seed,
                periods=PERIODS,
                sector=sector,
                health=health,
                inject_anomalies=injected,
            )
            found.append((seed, variant, config))
    return found


def check_series(seed: int, variant: str, config: SyntheticCompanyConfig) -> list[dict[str, Any]]:
    dataset = CompanyDataset.model_validate(generate_company(config).model_dump(mode="json"))
    periods = dataset.periods
    findings = _score_anomalies(periods, EXPECTED_ANOMALY_RATE, [])
    if findings is None:
        raise RuntimeError("anomaly detection was skipped")
    frame, _ = _impute_undefined_leverage(build_feature_frame(periods), periods)
    fitted = fit_isolation_forest(frame)
    scored = frame.dropna().reset_index(drop=True)
    labels = sorted(str(p.period_end) for p in periods)
    kept = [labels[i] for i in frame.dropna().index]
    matrix = fitted.scaled_matrix(scored)
    months = []
    for anomaly in findings.anomalies:
        row = kept.index(anomaly.period)
        attribution = attribute_row(fitted, scored, row)
        values = np.asarray(attribution.values)
        names = [fitted.feature_names[i] for i in ranked(values)[:5]]
        if [(d.feature, d.value) for d in anomaly.top_drivers] != [
            (name, attribution.values[fitted.feature_names.index(name)]) for name in names
        ]:
            raise RuntimeError("the node's drivers differ from attribute_row")
        reference, base, error = reference_shapley(
            fitted.model.decision_function, matrix[row], matrix[:BACKGROUND_ROWS]
        )
        if attribution.explainer == "shap_permutation":
            if abs(base - attribution.base_value) > BASE_TOLERANCE:
                raise RuntimeError("the reference does not use the application's background")
        result = judge(values, reference)
        result["passed"] = result["passed"] and attribution.explainer == "shap_permutation"
        months.append(
            {
                "seed": seed,
                "variant": variant,
                "period": anomaly.period,
                "explainer": attribution.explainer,
                **result,
                "reference_max_error_share": float(error.max() / np.max(np.abs(reference))),
                "application_top5": names,
                "reference_top5": [fitted.feature_names[i] for i in ranked(reference)[:5]],
            }
        )
    return months


def _provenance() -> dict[str, Any]:
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout

    return {
        "commit": git("rev-parse", "HEAD").strip(),
        "hashed_files_uncommitted": [p for p in HASHED if git("status", "--porcelain", "--", p)],
        "file_sha256": {
            p: hashlib.sha256((ROOT / p).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for p in HASHED
        },
        "versions": {"numpy": np.__version__, "scikit-learn": sklearn.__version__,
                     "shap": shap.__version__},
    }


def run() -> dict[str, Any]:
    provenance = _provenance()
    months: list[dict[str, Any]] = []
    errors: list[str] = []
    for seed, variant, config in cases():
        try:
            found = check_series(seed, variant, config)
        except Exception as exc:  # noqa: BLE001 - reported, and the check then fails
            errors.append(f"{seed} {variant}: {type(exc).__name__}: {exc}")
            continue
        months.extend(found)
        print(f"{seed} {variant}: {sum(m['passed'] for m in found)} of {len(found)} months pass")
    passed = sum(m["passed"] for m in months)
    summary = {
        "series": len(cases()),
        "months": len(months),
        "months_passed": passed,
        "failed_top3": sum(not m["top3_in_reference_top5"] for m in months),
        "failed_signs": sum(not m["top5_signs_match"] for m in months),
        "failed_difference": sum(m["max_difference_share"] > MAX_DIFFERENCE_SHARE for m in months),
        "largest_difference_share": max(m["max_difference_share"] for m in months),
        "largest_reference_error_share": max(m["reference_max_error_share"] for m in months),
        "errors": errors,
        "verdict": "PASS" if months and passed == len(months) and not errors else "FAIL",
    }
    return {"provenance": provenance, "summary": summary, "months": months}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="run the check and write the results")
    if not parser.parse_args().run:
        raise SystemExit(f"nothing run: pass --run (see {PROTOCOL.name})")
    if RESULTS.exists():
        raise SystemExit(f"{RESULTS.name} exists: the check is not rerun over its results")
    document = run()
    RESULTS.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(document["summary"], indent=2))


if __name__ == "__main__":
    main()
