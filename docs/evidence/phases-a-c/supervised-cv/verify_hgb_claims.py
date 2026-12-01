"""Independent re-check of the Phase C supervised-model claims (does not import hgb_uci_pipeline)."""

from __future__ import annotations

import json
import warnings
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import train_test_split

warnings.filterwarnings("ignore")

from backend.external_data.uci_bankruptcy import load_feature_frame
from backend.ml_engine.hist_gradient_boosting import (
    load_hist_gradient_boosting_artifact,
    run_hist_gradient_boosting_inference,
)

ROOT = Path(".")
X, y = load_feature_frame(ROOT / "data/raw/uci/data.csv")
print("shape X:", X.shape, "positives:", int(y.sum()), f"({y.mean():.4f})", "duplicates:", int(X.duplicated().sum()))

# 1. single stratified 80/20 split (seed 42), default HGB seed 42 -- the original benchmark protocol
Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, stratify=y, random_state=42)
model = HistGradientBoostingClassifier(random_state=42).fit(Xtr, ytr)
p = model.predict_proba(Xte)[:, 1]
print(f"80/20 split: AP={average_precision_score(yte, p):.6f}  ROC-AUC={roc_auc_score(yte, p):.6f}  (existing benchmark JSON: AP 0.523770 / ROC 0.953994)")

# 2. scaling claim
in01 = [c for c in X.columns if X[c].min() >= 0 and X[c].max() <= 1]
print("features entirely within [0,1]:", len(in01), "of", X.shape[1], "| features with max > 1e6:", int((X.max() > 1e6).sum()))
for name in X.columns:
    if "Current Ratio" in name or "Quick Ratio" in name:
        print(f"  {name.strip()}: median={X[name].median():.4f}  q01..q99=({X[name].quantile(.01):.4f}, {X[name].quantile(.99):.4f})")

# 3. artifact through the EXISTING loader and inference module
art = load_hist_gradient_boosting_artifact(
    ROOT / "data/models/hgb_uci/hist_gradient_boosting_model.joblib",
    ROOT / "data/models/hgb_uci/hist_gradient_boosting_metadata.json",
)
assert art is not None
meta = art.metadata
print("artifact: model_type", meta.model_type, "| n feature_names", len(meta.feature_names), "| threshold", round(meta.threshold, 6),
      "| random_state", meta.random_state, "| names stripped:", all(n == n.strip() for n in meta.feature_names),
      "| target leaked into features:", any("bankrupt" in n.lower() for n in meta.feature_names))
clean = {c: c.strip() for c in X.columns}
Xte_clean = Xte.rename(columns=clean)
assert list(Xte_clean.columns) == list(meta.feature_names), "feature order differs from metadata"
sk = art.model.predict_proba(Xte_clean.to_numpy())[:, 1]
n_ok, max_diff, flag_mismatch = 0, 0.0, 0
for i in range(0, len(Xte_clean), 7):  # sample every 7th held-out row
    row = {k: float(v) for k, v in Xte_clean.iloc[i].items()}
    r = run_hist_gradient_boosting_inference(art, row)
    n_ok += r["status"] == "available"
    max_diff = max(max_diff, abs(r["probability"] - sk[i]))
    flag_mismatch += bool(r["classification"]) != bool(sk[i] >= meta.threshold)
print(f"inference on {len(range(0, len(Xte_clean), 7))} sampled held-out rows: available={n_ok}  max|prob diff vs sklearn|={max_diff:.2e}  classification mismatches={flag_mismatch}")
partial = run_hist_gradient_boosting_inference(art, {list(meta.feature_names)[0]: 0.5})
raw_headers = run_hist_gradient_boosting_inference(art, {k: float(v) for k, v in Xte.iloc[0].items()})
print("one feature only ->", partial["status"], "| raw CSV headers (leading spaces) ->", raw_headers["status"])
print("result versions reported by inference:", art and run_hist_gradient_boosting_inference(art, {k: float(v) for k, v in Xte_clean.iloc[0].items()})["feature_schema_version"], "(metadata says", meta.feature_schema_version, ")")

# 4. the stored comparison JSON carries the headline numbers
doc = json.loads((ROOT / "data/processed/uci-bankruptcy/phase_c_model_comparison.json").read_text(encoding="utf-8"))
print("comparison JSON top-level keys:", list(doc)[:10])
