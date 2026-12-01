import sys, json, time
sys.path.insert(0, "<repo>")
import numpy as np
from sklearn.model_selection import train_test_split
from backend.external_data import hgb_uci_pipeline as pipe
from backend.ml_engine.hist_gradient_boosting import load_hist_gradient_boosting_artifact, run_hist_gradient_boosting_inference
from backend.ml_engine.models import HIST_GRADIENT_BOOSTING_N_FEATURES
d = "<repo>/data/models/hgb_uci"
art = load_hist_gradient_boosting_artifact(d + "/hist_gradient_boosting_model.joblib", d + "/hist_gradient_boosting_metadata.json")
V={}
print("loaded", art is not None, art.is_valid, len(art.metadata.feature_names), "const", HIST_GRADIENT_BOOSTING_N_FEATURES, "thr", art.metadata.threshold, type(art.model).__name__)
frame, y = pipe.build_feature_frame()
X = frame.to_numpy(float)
Xtr, Xte, ytr, yte, itr, ite = train_test_split(X, y, np.arange(len(y)), test_size=0.2, stratify=y, random_state=42)
names = list(frame.columns)
assert names == art.metadata.feature_names
t = time.perf_counter(); maxdiff = 0.0; ncls = 0; nstat = 0; mism = 0
ref = art.model.predict_proba(Xte)[:, 1]
for i in range(len(Xte)):
    r = run_hist_gradient_boosting_inference(art, dict(zip(names, map(float, Xte[i]))))
    nstat += r["status"] == "available"
    maxdiff = max(maxdiff, abs(r["probability"] - ref[i]))
    single = float(art.model.predict_proba(Xte[i].reshape(1, -1))[0, 1])
    mism += single != r["probability"]
    ncls += r["classification"] == bool(ref[i] >= art.metadata.threshold)
dt=(time.perf_counter()-t)/len(Xte)*1000
print("rows", len(Xte), "available", nstat, "max|p-p_sklearn_batch|", maxdiff, "exact-mismatch vs single-row predict_proba", mism, "class agree", ncls, "time/row ms", (time.perf_counter()-t)/len(Xte)*1000)
# missing
f = dict(zip(names, map(float, Xte[0]))); del f[names[3]]
r = run_hist_gradient_boosting_inference(art, f); print("missing ->", r["status"], r["probability"], r["missing_features"])
f = dict(zip(names, map(float, Xte[0]))); f[names[3]] = float("nan")
r = run_hist_gradient_boosting_inference(art, f); print("nan ->", r["status"])
r = run_hist_gradient_boosting_inference(art, {}); print("empty ->", r["status"])
# raw unstripped names (as in CSV header) -> expect insufficient
import pandas as pd
raw = pd.read_csv("<repo>/data/raw/uci/data.csv").drop(columns=["Bankrupt?", " Net Income Flag"])
r = run_hist_gradient_boosting_inference(art, {c: float(v) for c, v in raw.iloc[0].items()}); print("raw-header names ->", r["status"], len(r["missing_features"]))
# determinism: retrain in memory and compare
tr = pipe.train_hgb()
print("retrain threshold equal", tr.threshold == art.metadata.threshold, "pred identical", bool(np.array_equal(tr.model.predict_proba(Xte)[:,1], ref)))
# positives/negatives held-out probability summary
print("heldout pos prob median", float(np.median(ref[yte==1])), "neg prob median", float(np.median(ref[yte==0])))

V.update(loaded=True, n_feature_names=len(names), n_features_constant_in_models_py=HIST_GRADIENT_BOOSTING_N_FEATURES, threshold=art.metadata.threshold,
  heldout_rows=len(Xte), heldout_rows_available=int(nstat), max_abs_prob_diff_vs_sklearn_batch=float(maxdiff), exact_mismatches_vs_single_row_predict_proba=int(mism),
  classification_agree=int(ncls), inference_ms_per_row_through_module=dt,
  retrain_threshold_equal=bool(tr.threshold == art.metadata.threshold), retrain_predictions_identical=bool(np.array_equal(tr.model.predict_proba(Xte)[:,1], ref)))
json.dump(V, open("<repo>/.tmp/phase_c/validation.json","w"), indent=1)
