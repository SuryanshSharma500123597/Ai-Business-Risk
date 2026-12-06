"""Train, compare and save the research models for one registered dataset.

    python -m backend.external_data.supervised.run uci_taiwanese
"""

from __future__ import annotations

import argparse
import json
import platform
from typing import Any

import numpy as np
import pandas as pd
import sklearn

from backend.external_data.supervised.artifacts import load, train_and_save
from backend.external_data.supervised.datasets import REPO_ROOT, SPECS, load_dataset
from backend.external_data.supervised.evaluate import METRICS, cross_validate
from backend.external_data.supervised.models import MODELS

RECORDED = REPO_ROOT / "data" / "processed" / "uci-bankruptcy" / "phase_c_model_comparison.json"
#: timing-independent metrics the recorded comparison also reports
_COMPARED = tuple(m for m in METRICS if m != "false_positive_rate")


def compare_with_recorded(summary: dict[str, Any]) -> dict[str, Any]:
    """Largest absolute difference of any fold-mean metric from the recorded comparison."""
    recorded = json.loads(RECORDED.read_text(encoding="utf-8"))["repeated_cv"]
    differences = {
        f"{model}.{variant}.{metric}": abs(
            entry[metric]["mean"] - recorded[model][variant][metric]["mean"]
        )
        for model, variants in summary.items()
        for variant, entry in variants.items()
        for metric in _COMPARED
    }
    worst = max(differences, key=lambda k: differences[k])
    return {"compared": len(differences), "max_abs_difference": differences[worst], "at": worst}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", choices=sorted(SPECS))
    parser.add_argument("--models", nargs="+", choices=list(MODELS), default=list(MODELS))
    args = parser.parse_args()

    data = load_dataset(args.dataset)
    names = args.models
    summary = cross_validate(names, data.X.to_numpy(dtype="float64"), data.y, data.groups)
    folder = data.name.replace("_", "-")
    out = REPO_ROOT / "data" / "processed" / "supervised" / folder
    models_dir = REPO_ROOT / "data" / "models" / "supervised" / folder
    artifacts = {}
    for name in names:
        artifacts[name] = train_and_save(name, data, models_dir)
        sample: pd.DataFrame = data.X.head(50)
        assert np.isfinite(load(name, models_dir).predict(sample)).all()
    report = {
        "dataset": data.name,
        "dataset_sha256": data.sha256,
        "rows": len(data.y),
        "positives": int(data.y.sum()),
        "features": data.X.shape[1],
        "protocol": "repeated stratified 5x5 CV; threshold and calibrator chosen in training folds",
        "limitations": list(data.limitations),
        "versions": {"python": platform.python_version(), "scikit-learn": sklearn.__version__},
        "repeated_cv": summary,
        "reproduction": compare_with_recorded(summary) if data.name == "uci_taiwanese" else None,
        "held_out_single_split": {n: a["held_out_single_split"] for n, a in artifacts.items()},
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "comparison.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report["reproduction"], indent=2))
    for name in names:
        for variant in ("raw", "calibrated"):
            e = summary[name][variant]
            print(
                f"{name:34s}{variant:11s}"
                + " ".join(f"{m}={e[m]['mean']:.4f}" for m in METRICS)
                + f" fit={e['fit_seconds_mean']:.2f}s row={e['inference_us_per_row']:.1f}us"
            )
        print("   AP std", round(summary[name]["raw"]["average_precision"]["std"], 4),
              "CI", [round(v, 3) for v in summary[name]["raw"]["average_precision"]["ci95"]])


if __name__ == "__main__":
    main()
