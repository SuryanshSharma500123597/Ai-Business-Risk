"""Rewrite the saved model's metadata in the project's research-model layout. Changes no model.

    python -B <this folder>/register_model.py    (once, after ``train.py finalize``)

``backend/external_data/supervised/tables.py`` reads every JSON under data/models/supervised and
expects ``<name>.json`` beside ``<name>.joblib`` with particular keys. The frozen training code
wrote ``model-metadata.json`` instead; this adds the keys and renames it. The model file is
untouched.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

MODELS = Path(__file__).resolve().parents[4] / "data" / "models" / "supervised" / "final-v1"


def main() -> None:
    old, new = MODELS / "model-metadata.json", MODELS / "model.json"
    if new.exists():
        raise SystemExit("model.json exists; not overwritten")
    meta = json.loads(old.read_text(encoding="utf-8"))
    if hashlib.sha256((MODELS / "model.joblib").read_bytes()).hexdigest() != meta["model_sha256"]:
        raise SystemExit("model file does not match its metadata")
    meta |= {"model": meta["algorithm"], "dataset": "openfundex-final-v1",
             "feature_names": meta["features"]}
    new.write_text(json.dumps(meta, indent=1), encoding="utf-8")
    old.unlink()
    print("written", new)


if __name__ == "__main__":
    main()
