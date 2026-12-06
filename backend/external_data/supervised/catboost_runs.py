"""CatBoost on the two labelled datasets. Separate from the recorded results.

    python -m backend.external_data.supervised.catboost_runs
    python -m backend.external_data.supervised.catboost_runs --datasets uci_taiwanese

Same files, duplicate removal, outer folds, threshold and calibrator rules and metrics as the
original comparison. Default settings, no tuning, missing values handled natively. On the
Taiwanese data HGB_default is refitted as a control: the recorded files hold no per-fold values,
and the control also shows that the recorded figures still reproduce. Existing outputs are never
overwritten. CatBoost is not a declared project dependency and the application
never imports this package. The Polish scores are inflated by informative missingness.
"""

from __future__ import annotations

import argparse
import json
import platform

import catboost
import numpy as np
import sklearn

from backend.external_data.supervised import artifacts
from backend.external_data.supervised.analyse import (
    OUT_DIR as RESEARCH,
)
from backend.external_data.supervised.analyse import (
    analyse_model,
    fold_digest,
    leakage_variants,
    write_new,
)
from backend.external_data.supervised.datasets import REPO_ROOT, load_dataset
from backend.external_data.supervised.evaluate import cross_validate
from backend.external_data.supervised.run import compare_with_recorded

MODEL = "CatBoost_default"
NAMES = (
    "uci_taiwanese",
    *(f"uci_polish_{year}year{suffix}" for year in (5, 4, 3, 2, 1) for suffix in ("", "_app25")),
)
OUT_DIR = RESEARCH / "supplementary-catboost"
MODEL_DIR = REPO_ROOT / "data" / "models" / "supervised" / "supplementary-catboost"


def run(name: str) -> None:
    folder = name.replace("_", "-")
    out = OUT_DIR / f"{folder}.json"
    if out.exists():
        print("exists, skipped:", out, flush=True)
        return
    if (MODEL_DIR / folder / f"{MODEL}.json").exists():
        raise SystemExit(f"{name}: artifact exists without a result file; not overwritten")
    versions = {
        "python": platform.python_version(),
        "scikit-learn": sklearn.__version__,
        "numpy": np.__version__,
        "catboost": catboost.__version__,
    }
    data = load_dataset(name)
    X = data.X.to_numpy(dtype="float64")
    control = ["HGB_default"] if name == "uci_taiwanese" else []
    summary = cross_validate([MODEL, *control], X, data.y, data.groups)
    leakage = (
        {MODEL: leakage_variants(MODEL, X, data.y, list(data.X.columns))}
        if name.startswith("uci_polish")
        else None
    )
    analysis = analyse_model(MODEL, data)
    # the model is saved last, so an interrupted run leaves nothing that blocks a restart
    artifact = artifacts.train_and_save(MODEL, data, MODEL_DIR / folder)
    artifact["versions"] = versions
    (MODEL_DIR / folder / f"{MODEL}.json").write_text(
        json.dumps(artifact, indent=2), encoding="utf-8"
    )
    fitted = artifacts.load(MODEL, MODEL_DIR / folder)
    assert np.isfinite(fitted.predict(data.X.head(50))).all()
    write_new(
        out,
        {
            "experiment": "supplementary; not part of the recorded comparisons",
            "dataset": name,
            "dataset_sha256": data.sha256,
            "rows": len(data.y),
            "positives": int(data.y.sum()),
            "features": data.X.shape[1],
            "versions": versions,
            "outer_fold_digest": fold_digest(data.y),
            "parameters": fitted.model.get_all_params(),
            "limitations": list(data.limitations),
            "repeated_cv": summary,
            "control_vs_recorded": compare_with_recorded({m: summary[m] for m in control})
            if control
            else None,
            "held_out_single_split": artifact["held_out_single_split"],
            "model_sha256": artifact["model_sha256"],
            "leakage_variants_ap": leakage,
            "analysis": analysis,
        },
    )
    print(name, round(summary[MODEL]["raw"]["average_precision"]["mean"], 4), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--datasets", nargs="+", choices=NAMES, default=list(NAMES))
    for name in parser.parse_args().datasets:
        run(name)


if __name__ == "__main__":
    main()
