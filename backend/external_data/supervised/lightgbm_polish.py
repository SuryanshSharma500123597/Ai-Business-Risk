"""Supplementary LightGBM experiment on the UCI Polish files. Separate from the 30 original runs.

Run as a file, with an interpreter that already has LightGBM (nothing is installed):

    python -B backend/external_data/supervised/lightgbm_polish.py
    python -B backend/external_data/supervised/lightgbm_polish.py --folds-only

Same files, duplicate removal, folds, threshold rule and metrics as the original comparison.
HGB_default is refitted in the same interpreter as a control. Default settings, no tuning.
``--folds-only`` prints a digest of the outer folds, to compare interpreters. Existing outputs are
never overwritten. The Polish files carry informative missingness: these scores are not evidence
of predictive ability and support no application use.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[0] = str(ROOT)  # keep sibling modules from shadowing top-level names
if sys.version_info < (3, 11):  # noqa: UP036
    # backend.external_data's __init__ needs Python 3.11; load only the modules used here
    for _name, _folder in (
        ("backend", ROOT / "backend"),
        ("backend.external_data", ROOT / "backend" / "external_data"),
    ):
        _stub = types.ModuleType(_name)
        _stub.__path__ = [str(_folder)]
        sys.modules[_name] = _stub

import numpy as np  # noqa: E402
import sklearn  # noqa: E402

from backend.external_data.supervised.analyse import fold_digest  # noqa: E402
from backend.external_data.supervised.datasets import load_dataset  # noqa: E402

NAMES = tuple(
    f"uci_polish_{year}year{suffix}" for year in (5, 4, 3, 2, 1) for suffix in ("", "_app25")
)
MODEL = "LightGBM_default"
CONTROL = "HGB_default"
RESEARCH = ROOT / "data" / "processed" / "supervised" / "research"
OUT_DIR = RESEARCH / "supplementary-lightgbm"
MODEL_DIR = ROOT / "data" / "models" / "supervised" / "supplementary-lightgbm"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folds-only", action="store_true")
    args = parser.parse_args()
    if args.folds_only:
        print(platform.python_version(), "scikit-learn", sklearn.__version__)
        for name in NAMES:
            print(name, fold_digest(load_dataset(name).y))
        return

    import lightgbm

    from backend.external_data.supervised import artifacts
    from backend.external_data.supervised.analyse import (
        analyse_model,
        leakage_variants,
        write_new,
    )
    from backend.external_data.supervised.evaluate import cross_validate

    versions = {
        "python": platform.python_version(),
        "scikit-learn": sklearn.__version__,
        "numpy": np.__version__,
        "lightgbm": lightgbm.__version__,
    }
    warnings_filter()
    for name in NAMES:
        folder = name.replace("_", "-")
        out = OUT_DIR / f"{folder}.json"
        if out.exists():
            print("exists, skipped:", out, flush=True)
            continue
        data = load_dataset(name)
        X = data.X.to_numpy(dtype="float64")
        summary = cross_validate([MODEL, CONTROL], X, data.y, data.groups, jobs=1)
        if (MODEL_DIR / folder / f"{MODEL}.json").exists():
            raise SystemExit(f"{name}: artifact exists without a result file; not overwritten")
        leakage = {
            m: leakage_variants(m, X, data.y, list(data.X.columns)) for m in (MODEL, CONTROL)
        }
        analysis = analyse_model(MODEL, data, jobs=1)
        # the model is saved last, so an interrupted run leaves nothing that blocks a restart
        artifact = artifacts.train_and_save(MODEL, data, MODEL_DIR / folder)
        artifact["versions"] = versions
        (MODEL_DIR / folder / f"{MODEL}.json").write_text(
            json.dumps(artifact, indent=2), encoding="utf-8"
        )
        reloaded = artifacts.load(MODEL, MODEL_DIR / folder)
        assert np.isfinite(reloaded.predict(data.X.head(50))).all()
        write_new(
            out,
            {
                "experiment": "supplementary; not part of the original 30 configurations",
                "dataset": name,
                "dataset_sha256": data.sha256,
                "rows": len(data.y),
                "positives": int(data.y.sum()),
                "features": data.X.shape[1],
                "versions": versions,
                "outer_fold_digest": fold_digest(data.y),
                "parameters": reloaded.model.get_params(),
                "limitations": list(data.limitations),
                "repeated_cv": summary,
                "held_out_single_split": artifact["held_out_single_split"],
                "model_sha256": artifact["model_sha256"],
                "leakage_variants_ap": leakage,
                "analysis": analysis,
            },
        )
        print(
            name,
            {m: round(summary[m]["raw"]["average_precision"]["mean"], 4) for m in summary},
            flush=True,
        )


def warnings_filter() -> None:
    import warnings

    # fitted and scored on arrays; LightGBM invents column names and sklearn warns about them
    warnings.filterwarnings("ignore", message="X does not have valid feature names")


if __name__ == "__main__":
    main()
