import sys, json, time, os
sys.path.insert(0, "<repo>")
import numpy as np
from joblib import Parallel, delayed
from scipy import stats
from sklearn.base import clone
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (average_precision_score, roc_auc_score, brier_score_loss,
                             precision_recall_curve, confusion_matrix)
from sklearn.model_selection import RepeatedStratifiedKFold, StratifiedKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from backend.external_data.uci_bankruptcy import load_feature_frame

SEED = 42
N_JOBS_OUTER = 4

def models():
    return {
        "HGB_default": HistGradientBoostingClassifier(random_state=SEED),
        "HGB_balanced": HistGradientBoostingClassifier(random_state=SEED, class_weight="balanced"),
        "RandomForest_balanced_subsample": RandomForestClassifier(
            n_estimators=300, class_weight="balanced_subsample", random_state=SEED, n_jobs=4),
        "LogisticRegression_balanced": Pipeline([("scale", StandardScaler()),
            ("clf", LogisticRegression(max_iter=5000, class_weight="balanced", random_state=SEED))]),
    }

def ece10(y, p, bins=10):
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges[1:-1], right=False), 0, bins - 1)
    e = 0.0
    for b in range(bins):
        m = idx == b
        if m.any():
            e += m.mean() * abs(y[m].mean() - p[m].mean())
    return float(e)

def best_f1_threshold(y, p):
    prec, rec, thr = precision_recall_curve(y, p)
    f1 = np.divide(2*prec*rec, prec+rec, out=np.zeros_like(prec), where=(prec+rec) > 0)
    b = int(np.argmax(f1[:len(thr)]))
    return float(thr[b])

def logit(p):
    p = np.clip(p, 1e-6, 1-1e-6); return np.log(p/(1-p)).reshape(-1, 1)

class Sig:
    def fit(self, p, y):
        self.lr = LogisticRegression(C=1e6, max_iter=1000).fit(logit(p), y); return self
    def predict(self, p):
        return self.lr.predict_proba(logit(p))[:, 1]
class Iso:
    def fit(self, p, y):
        self.ir = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0).fit(p, y); return self
    def predict(self, p):
        return self.ir.predict(p)
CALS = {"sigmoid": Sig, "isotonic": Iso}

def crossfit(cal_cls, oof, y, seed):
    out = np.zeros_like(oof)
    for tr, va in StratifiedKFold(5, shuffle=True, random_state=seed).split(oof.reshape(-1,1), y):
        out[va] = cal_cls().fit(oof[tr], y[tr]).predict(oof[va])
    return out

def metrics(y, p, thr):
    pred = (p >= thr).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    prec = tp/(tp+fp) if tp+fp else 0.0
    rec = tp/(tp+fn) if tp+fn else 0.0
    f1 = 2*prec*rec/(prec+rec) if prec+rec else 0.0
    return dict(average_precision=float(average_precision_score(y, p)), roc_auc=float(roc_auc_score(y, p)),
                brier=float(brier_score_loss(y, p)), ece10=ece10(y, p), threshold=float(thr),
                precision=float(prec), recall=float(rec), f1=float(f1),
                tp=int(tp), fp=int(fp), fn=int(fn), tn=int(tn))

def run_fold(k, tr, te, X, y):
    out = []
    Xtr, ytr, Xte, yte = X[tr], y[tr], X[te], y[te]
    for name, est in models().items():
        # inner OOF on training fold only
        oof = np.zeros(len(ytr))
        for itr, iva in StratifiedKFold(5, shuffle=True, random_state=SEED).split(Xtr, ytr):
            m = clone(est).fit(Xtr[itr], ytr[itr]); oof[iva] = m.predict_proba(Xtr[iva])[:, 1]
        thr = best_f1_threshold(ytr, oof)
        t0 = time.perf_counter(); m = clone(est).fit(Xtr, ytr); fit_t = time.perf_counter() - t0
        t0 = time.perf_counter(); p = m.predict_proba(Xte)[:, 1]; inf_t = (time.perf_counter() - t0)/len(yte)
        r = metrics(yte, p, thr); r.update(model=name, variant="raw", fold=k, fit_time_s=fit_t,
                                          infer_time_per_row_s=inf_t, calibrator=None, n_test_pos=int(yte.sum()))
        out.append(r)
        # calibration chosen by CV on training OOF (Brier of cross-fitted calibrated OOF)
        cf = {c: crossfit(cls, oof, ytr, SEED) for c, cls in CALS.items()}
        briers = {c: float(brier_score_loss(ytr, v)) for c, v in cf.items()}
        chosen = min(briers, key=briers.get)
        thr_c = best_f1_threshold(ytr, cf[chosen])
        cal = CALS[chosen]().fit(oof, ytr)
        pc = cal.predict(p)
        rc = metrics(yte, pc, thr_c); rc.update(model=name, variant="calibrated", fold=k, fit_time_s=fit_t,
                  infer_time_per_row_s=inf_t, calibrator=chosen, inner_brier=briers, n_test_pos=int(yte.sum()))
        out.append(rc)
    return out

if __name__ == "__main__":
    X_df, y_s = load_feature_frame("<repo>/data/raw/uci/data.csv")
    X = X_df.to_numpy(dtype="float64"); y = y_s.to_numpy()
    rskf = RepeatedStratifiedKFold(n_splits=5, n_repeats=5, random_state=SEED)
    splits = list(rskf.split(X, y))
    t0 = time.time()
    res = Parallel(n_jobs=N_JOBS_OUTER, verbose=5)(delayed(run_fold)(k, tr, te, X, y) for k, (tr, te) in enumerate(splits))
    rows = [r for fold in res for r in fold]
    json.dump(rows, open("<repo>/.tmp/phase_c/cv_rows.json", "w"))
    print("done", time.time() - t0, len(rows))
