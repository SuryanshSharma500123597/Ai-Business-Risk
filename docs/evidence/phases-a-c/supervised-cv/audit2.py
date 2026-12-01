import json, numpy as np, pandas as pd
df = pd.read_csv("<repo>/data/raw/uci/data.csv")
y = df["Bankrupt?"].to_numpy(); X = df.drop(columns=["Bankrupt?", " Net Income Flag"])
A = X.to_numpy(float); n, d = A.shape
out = {"shape": list(df.shape), "n_features": d, "positives": int(y.sum()), "prevalence": float(y.mean()),
       "dup_rows_full": int(df.duplicated().sum()), "dup_rows_features_only": int(X.duplicated().sum()),
       "constant_cols": [c for c in df.columns if df[c].nunique() <= 1]}
mn, mx = X.min(), X.max()
inside = (mn >= 0) & (mx <= 1)
out["n_inside_01"] = int(inside.sum()); out["n_outside_01"] = int((~inside).sum())
out["n_negative_min"] = int((mn < 0).sum()); out["n_max_gt_1"] = int((mx > 1).sum()); out["n_max_gt_1e6"] = int((mx > 1e6).sum())
q = X.quantile([0.01, 0.25, 0.5, 0.75, 0.99])
out["features"] = {c.strip(): {"min": float(mn[c]), "q01": float(q.loc[0.01, c]), "q25": float(q.loc[0.25, c]), "median": float(q.loc[0.5, c]),
                  "q75": float(q.loc[0.75, c]), "q99": float(q.loc[0.99, c]), "max": float(mx[c]), "inside_01": bool(inside[c])} for c in X.columns}
# 2-value / binary-like
out["n_binary_cols"] = int(sum(X[c].nunique() <= 2 for c in X.columns))
out["binary_cols"] = [c.strip() for c in X.columns if X[c].nunique() <= 2]
# near-duplicate rows: max number of identical columns with any other row
best = np.zeros(n, int); arg = np.zeros(n, int)
for s in range(0, n, 250):
    blk = A[s:s+250]
    eq = (blk[:, None, :] == A[None, :, :]).sum(axis=2)
    for i in range(blk.shape[0]): eq[i, s+i] = -1
    best[s:s+250] = eq.max(axis=1); arg[s:s+250] = eq.argmax(axis=1)
out["near_dup_max_identical_cols"] = {"max": int(best.max()), "n_rows_ge_50": int((best >= 50).sum()), "n_rows_ge_70": int((best >= 70).sum()),
        "n_rows_ge_85": int((best >= 85).sum()), "median": float(np.median(best)), "q99": float(np.quantile(best, .99))}
hi = np.where(best >= 70)[0]
out["near_dup_pairs_ge70_label_agree_frac"] = float(np.mean(y[hi] == y[arg[hi]])) if len(hi) else None
out["near_dup_ge70_n_rows_label_pos"] = int(y[hi].sum()) if len(hi) else 0
print(json.dumps({k: v for k, v in out.items() if k != "features"}, indent=1))
json.dump(out, open("<repo>/.tmp/phase_c/audit.json", "w"))
for k in ["Current Ratio","Quick Ratio","Debt ratio %","Net worth/Assets","Cash/Total Assets","Current Liability to Assets","Operating Gross Margin","Gross Profit to Sales","Operating Profit Rate","Net Income to Total Assets","Net Income to Stockholder's Equity","Total debt/Total net worth","Liability to Equity","Equity to Liability","Cash Flow to Sales","CFO to Assets","Interest Coverage Ratio (Interest expense to EBIT)","Working Capital to Total Assets","Average Collection Days","Accounts Receivable Turnover","Inventory Turnover Rate (times)","Total Asset Turnover","Total expense/Assets","Total income/Total expense","Cash Flow to Liability","Cash/Current Liability","Retained Earnings to Total Assets","Current Liability to Current Assets", "Quick Assets/Current Liability"]:
    f = out["features"][k]; print("%-52s min=%.4g q01=%.4g med=%.4g q99=%.4g max=%.4g in01=%s"%(k,f["min"],f["q01"],f["median"],f["q99"],f["max"],f["inside_01"]))
