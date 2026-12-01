import json, numpy as np, pandas as pd
df = pd.read_csv("<repo>/data/raw/uci/data.csv")
print(df.shape, df["Bankrupt?"].sum(), df["Bankrupt?"].mean(), "dups", df.duplicated().sum(), "dups feat only", df.drop(columns=["Bankrupt?"]).duplicated().sum())
X = df.drop(columns=["Bankrupt?"])
const=[c for c in X if X[c].nunique()<=1]; print("const",const)
X=X.drop(columns=const); print(X.shape)
mn=X.min(); mx=X.max()
inside=((mn>=0)&(mx<=1)); print("inside [0,1]:",inside.sum(),"of",X.shape[1])
print("min<0:", (mn<0).sum(), " max>1:", (mx>1).sum())
out = X.columns[~inside]
rows=[]
for c in out:
    q=X[c].quantile([.01,.5,.99]).tolist()
    rows.append((c.strip(),float(mn[c]),q[0],q[1],q[2],float(mx[c])))
for r in rows: print("%-60s min=%.4g q01=%.4g med=%.4g q99=%.4g max=%.4g"%r)
print("\nALL names:")
for i,c in enumerate(X.columns): print(i,repr(c))
# tied/dup values stats
print("heavy-tailed: cols with max>1e6:", (mx>1e6).sum())
print("isna",X.isna().sum().sum(), "inf", np.isinf(X.to_numpy()).sum())
