import sys, json, time
sys.path.insert(0, "<repo>")
import numpy as np
from backend.external_data.uci_bankruptcy import load_feature_frame
from backend.external_data import uci_benchmark as ub
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import average_precision_score, roc_auc_score, confusion_matrix, precision_score, recall_score, f1_score
X_df, y_s = load_feature_frame("<repo>/data/raw/uci/data.csv")
X = X_df.to_numpy(dtype="float64"); y = y_s.to_numpy()
Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, stratify=y, random_state=42)
t=time.time()
m = HistGradientBoostingClassifier(random_state=42)
res = ub.evaluate_model("HGB", m, Xtr, ytr, Xte, yte)
print("time", time.time()-t)
print(json.dumps(res.__dict__, indent=1))
# reuse of the same model object in select_threshold_cv: independently with fresh clones?
from sklearn.base import clone
from sklearn.model_selection import StratifiedKFold
print(Xtr.shape, ytr.sum(), yte.sum(), "n_features", X.shape[1])
