import sys, json, time, platform
sys.path.insert(0, "<repo>"); sys.path.insert(0, "<repo>/.tmp/phase_c")
import numpy as np, sklearn, scipy, pandas as pd
from scipy import stats
from collections import Counter, defaultdict
import cv as cvmod
from backend.external_data import uci_benchmark as ub
from backend.external_data.uci_bankruptcy import load_feature_frame, sha256_file
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.model_selection import train_test_split

P = "<repo>/.tmp/phase_c/"
rows = json.load(open(P + "cv_rows.json")); audit = json.load(open(P + "audit.json")); val = json.load(open(P + "validation.json"))
K = 25; NB = 1/K + 0.25  # Nadeau-Bengio factor: 1/k + n_test/n_train, n_test/n_train = 1/4
tcrit = float(stats.t.ppf(0.975, K - 1))
METRICS = ["average_precision", "roc_auc", "precision", "recall", "f1", "brier", "ece10"]
def summ(v):
    v = np.asarray(v, float); m = v.mean(); s = v.std(ddof=1)
    se_n = s/np.sqrt(len(v)); se_c = s*np.sqrt(NB)
    return dict(mean=float(m), std=float(s), ci95_naive=[float(m-tcrit*se_n), float(m+tcrit*se_n)],
                ci95_nadeau_bengio=[float(m-tcrit*se_c), float(m+tcrit*se_c)], min=float(v.min()), max=float(v.max()))
groups = defaultdict(list)
for r in rows: groups[(r["model"], r["variant"])].append(r)
cvres = {}
for (model, variant), rs in groups.items():
    rs = sorted(rs, key=lambda r: r["fold"]); assert len(rs) == K
    d = {m: summ([r[m] for r in rs]) for m in METRICS}
    d["threshold"] = summ([r["threshold"] for r in rs])
    d["summed_confusion_matrix_25_folds"] = {"tn": sum(r["tn"] for r in rs), "fp": sum(r["fp"] for r in rs), "fn": sum(r["fn"] for r in rs), "tp": sum(r["tp"] for r in rs)}
    d["summed_confusion_matrix_per_repeat_avg"] = {k: v/5 for k, v in d["summed_confusion_matrix_25_folds"].items()}
    d["fit_time_s_mean"] = float(np.mean([r["fit_time_s"] for r in rs]))
    d["fit_time_s_std"] = float(np.std([r["fit_time_s"] for r in rs], ddof=1))
    d["batch_infer_time_per_row_us_mean"] = float(np.mean([r["infer_time_per_row_s"] for r in rs])*1e6)
    if variant == "calibrated":
        d["calibrator_chosen_counts"] = dict(Counter(r["calibrator"] for r in rs))
    d["n_test_positives_per_fold"] = {"min": min(r["n_test_pos"] for r in rs), "max": max(r["n_test_pos"] for r in rs)}
    cvres.setdefault(model, {})[variant] = d
# paired differences, corrected resampled t-test
def paired(a_key, b_key, metric, variant="raw"):
    a = np.array([r[metric] for r in sorted(groups[(a_key, variant)], key=lambda r: r["fold"])])
    b = np.array([r[metric] for r in sorted(groups[(b_key, variant)], key=lambda r: r["fold"])])
    d = a - b; m = d.mean(); s = d.std(ddof=1)
    t_n = m/(s/np.sqrt(K)) if s > 0 else float("nan"); t_c = m/(s*np.sqrt(NB)) if s > 0 else float("nan")
    return dict(a=a_key, b=b_key, metric=metric, mean_diff_a_minus_b=float(m), std=float(s), a_better_in_folds=int((d > 0).sum()),
                p_naive=float(2*stats.t.sf(abs(t_n), K-1)), p_nadeau_bengio=float(2*stats.t.sf(abs(t_c), K-1)))
pair = [paired("HGB_default", o, m) for o in ["HGB_balanced", "RandomForest_balanced_subsample", "LogisticRegression_balanced"] for m in ["average_precision", "roc_auc"]]
pair += [paired("RandomForest_balanced_subsample", "LogisticRegression_balanced", m) for m in ["average_precision", "roc_auc"]]
# (a) reproduction of single split
X_df, y_s = load_feature_frame("<repo>/data/raw/uci/data.csv"); X = X_df.to_numpy(float); y = y_s.to_numpy()
Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, stratify=y, random_state=42)
res = ub.evaluate_model("HGB", HistGradientBoostingClassifier(random_state=42), Xtr, ytr, Xte, yte)
bench = json.load(open("<repo>/data/processed/uci-bankruptcy/benchmark_results.json"))
b_h = [r for r in bench["results"] if r["model"] == "HistGradientBoosting"][0]
KEYS = ["average_precision", "roc_auc", "threshold", "precision", "recall", "f1", "confusion_matrix"]
repro = dict(stored_benchmark={k: b_h[k] for k in KEYS}, reproduced={k: getattr(res, k) for k in KEYS},
             average_precision_abs_diff=abs(res.average_precision - b_h["average_precision"]), roc_auc_abs_diff=abs(res.roc_auc - b_h["roc_auc"]),
             threshold_abs_diff=abs(res.threshold - b_h["threshold"]), matched_to_4dp=bool(round(res.average_precision, 4) == 0.5238 and round(res.roc_auc, 4) == 0.9540),
             n_train=int(len(ytr)), n_train_pos=int(ytr.sum()), n_test=int(len(yte)), n_test_pos=int(yte.sum()))
# single-row latency (median of 200 calls) on 80% train fits
lat = {}
for name, est in cvmod.models().items():
    est.fit(Xtr, ytr); xs = [Xte[i].reshape(1, -1) for i in range(200)]; ts = []
    for xr in xs:
        t0 = time.perf_counter(); est.predict_proba(xr); ts.append(time.perf_counter() - t0)
    lat[name] = dict(single_row_predict_proba_ms_median=float(np.median(ts)*1000), single_row_predict_proba_ms_p95=float(np.quantile(ts, .95)*1000))
ap = [r["average_precision"] for r in sorted(groups[("HGB_default", "raw")], key=lambda r: r["fold"])]
spread = dict(hgb_default_ap_per_fold_min=min(ap), hgb_default_ap_per_fold_max=max(ap), hgb_default_ap_per_fold_median=float(np.median(ap)),
              single_split_ap=res.average_precision, n_folds_with_ap_ge_single_split=int(sum(a >= res.average_precision for a in ap)))
feat = audit["features"]
MAP = [
 ("Operating Gross Margin", "gross_profit / revenue", "gross margin"), ("Gross Profit to Sales", "gross_profit / revenue", "identical summary stats to Operating Gross Margin"),
 ("Realized Sales Gross Margin", "gross_profit / revenue", "name only"), ("Operating Profit Rate", "ebit / revenue", "operating margin; median 0.999 is not a plausible margin"),
 ("Net Income to Total Assets", "net_income / total_assets", "ROA-like; median 0.81 is not a plausible ROA"),
 ("Net Income to Stockholder's Equity", "net_income / equity", "ROE-like; q01..q99 = 0.826..0.846"),
 ("Current Ratio", "current_assets / current_liabilities", "median 0.011: cannot be a raw current ratio"),
 ("Quick Ratio", "(current_assets - inventory) / current_liabilities", "median 0.007: cannot be a raw quick ratio"),
 ("Cash/Total Assets", "cash / total_assets", "inside [0,1]; plausible as a raw ratio"),
 ("Cash/Current Liability", "cash / current_liabilities", "contains values up to 9.65e9"),
 ("Debt ratio %", "total_liabilities / total_assets", "inside [0,1]; plausible, but the '%' unit is undocumented"),
 ("Net worth/Assets", "equity / total_assets", "inside [0,1]; median 0.889 equals 1 - Debt ratio median (0.111)"),
 ("Total debt/Total net worth", "total_debt / equity", "median 0.0055; max 9.94e9"),
 ("Liability to Equity", "total_liabilities / equity", "q01..q99 = 0.275..0.300 (extremely narrow)"),
 ("Equity to Liability", "equity / total_liabilities", "inside [0,1]"),
 ("Current Liability to Assets", "current_liabilities / total_assets", "inside [0,1]"),
 ("Current Liability to Current Assets", "current_liabilities / current_assets", "inside [0,1]; median 0.028"),
 ("Working Capital to Total Assets", "(current_assets - current_liabilities) / total_assets", "median 0.81"),
 ("Quick Assets/Total Assets", "(current_assets - inventory) / total_assets", "name only"), ("Current Assets/Total Assets", "current_assets / total_assets", "name only"),
 ("Average Collection Days", "receivables / revenue * days", "DSO analogue; median 0.0066 with max 9.7e9"),
 ("Accounts Receivable Turnover", "revenue / receivables", "median 0.00097; max 9.7e9"),
 ("Inventory Turnover Rate (times)", "cogs / inventory", "q99 = 9.7e9"),
 ("Total Asset Turnover", "revenue / total_assets", "inside [0,1]; median 0.118"),
 ("Cash Flow to Sales", "ocf / revenue", "q01..q99 = 0.6714..0.6718 (almost constant)"),
 ("Cash Flow to Total Assets", "ocf / total_assets", "name only"), ("CFO to Assets", "ocf / total_assets", "name only"),
 ("Cash Flow to Liability", "ocf / total_liabilities", "name only"),
 ("Interest Coverage Ratio (Interest expense to EBIT)", "interest_expense / ebit", "q01..q99 = 0.555..0.573 (almost constant)"),
 ("Total expense/Assets", "(cogs + opex) / total_assets", "name only"),
]
mapping = []
for name, formula, note in MAP:
    f = feat[name]; mapping.append(dict(uci_column=name, plausible_period_financials_formula=formula, observed_min=f["min"], observed_q01=f["q01"],
        observed_median=f["median"], observed_q99=f["q99"], observed_max=f["max"], inside_01=f["inside_01"], note=note, status="name-based guess only; definition and scaling undocumented"))
no_source = ["Per-share columns (Revenue/Operating Profit/Net profit before tax per share, Net Value Per Share, EPS, Cash Flow Per Share): no share count in PeriodFinancials",
 "Per-person columns (Revenue per person, Operating profit per person, Allocation rate per person): no headcount",
 "Growth rates (Total Asset, Net Value, Net Profit growth etc.): need prior-period data under undocumented definitions",
 "Total assets to GNP price: needs a macro price index",
 "Research and development expense rate, Contingent liabilities/Net worth, Paid-in capital ratios, Retained Earnings ratios, Fixed Assets ratios, Borrowing dependency, Long-term fund suitability: fields not in PeriodFinancials"]
audit_out = {k: v for k, v in audit.items() if k != "features"}
audit_out["per_feature_ranges"] = [dict(feature=k, **v) for k, v in feat.items()]
audit_out["outside_01_features"] = [k for k, v in feat.items() if not v["inside_01"]]
audit_out["csv_sha256"] = sha256_file("<repo>/data/raw/uci/data.csv")
env = dict(python=platform.python_version(), sklearn=sklearn.__version__, numpy=np.__version__, pandas=pd.__version__, scipy=scipy.__version__, platform=platform.platform(),
           cpu_threads=16, note="timings measured on a shared 16-thread Windows machine with 4 parallel outer-fold workers; indicative only")
out = dict(
  title="Phase C: supervised model comparison on UCI 572 (Taiwanese Bankruptcy)",
  environment=env,
  protocol=dict(outer_cv="RepeatedStratifiedKFold(n_splits=5, n_repeats=5, random_state=42), 25 folds", inner_cv_for_threshold_and_calibration="StratifiedKFold(5, shuffle, random_state=42) inside each outer training fold only",
    threshold_rule="maximise F1 on inner out-of-fold training predictions (precision_recall_curve thresholds, predict >= threshold)",
    calibration="cross-fitted: calibrator fitted on inner out-of-fold training predictions; choice between sigmoid (Platt on logit(p)) and isotonic by Brier of 5-fold cross-fitted calibrated OOF predictions; threshold for the calibrated variant re-chosen on cross-fitted calibrated OOF predictions; final calibrator fitted on all inner OOF predictions and applied to the outer test fold",
    ece="10 equal-width bins on [0,1], count-weighted mean |observed rate - mean predicted|", selection_metric="average precision (accuracy never used)",
    ci95="mean +/- t(0.975, 24) * SE; ci95_naive uses SE=std/sqrt(25) (optimistic, folds share training data); ci95_nadeau_bengio uses SE=std*sqrt(1/25 + 1/4) (corrected resampled t)",
    models={k: repr(v) for k, v in cvmod.models().items()},
    not_evaluated="XGBoost and LightGBM were NOT evaluated: not installed and installation was prohibited. sklearn HistGradientBoostingClassifier is a LightGBM-style histogram gradient-boosting implementation (binned features, leaf-wise growth, native missing-value handling) and is the representative of that family here.",
    n_features=94),
  data_audit=audit_out, feature_mapping=dict(candidates=mapping, no_source_in_period_financials=no_source),
  reproduction_single_split=repro, repeated_cv=cvres, paired_comparisons_raw_variant=pair, single_split_vs_cv_spread=spread, single_row_latency=lat,
  leakage_validity=dict(exact_duplicate_rows=audit["dup_rows_full"], exact_duplicate_feature_vectors=audit["dup_rows_features_only"],
    exact_duplicates_across_folds="none possible: zero exact duplicate rows",
    near_duplicates=audit["near_dup_max_identical_cols"],
    near_duplicate_note="max number of exactly-equal columns between any two rows is small (see near_duplicates), so no near-copy rows were found; this does NOT exclude the same company appearing in different years",
    group_or_time_structure="none available: no company id, no date, no horizon. Entity and temporal leakage cannot be excluded; random CV is not out-of-time validation.",
    positives_per_test_fold="about 44 (220/5); fold-level precision/recall/F1 are very noisy"),
  artifact=dict(path="data/models/hgb_uci/hist_gradient_boosting_model.joblib", metadata_path="data/models/hgb_uci/hist_gradient_boosting_metadata.json", validation=val,
    note="trained on the 80% split (5455 rows, 176 positives) with the training-only threshold; 94 features; HIST_GRADIENT_BOOSTING_N_FEATURES=95 in backend/ml_engine/models.py is inconsistent with this schema (not edited)"))
json.dump(out, open("<repo>/data/processed/uci-bankruptcy/phase_c_model_comparison.json", "w"), indent=2, sort_keys=False, ensure_ascii=False)
json.dump(out, open(P + "phase_c_out.json", "w"))
print("written")
for m, d in cvres.items():
    for v, x in d.items():
        print(m, v, "AP %.3f [%.3f,%.3f]nb  AUC %.3f P %.3f R %.3f F1 %.3f brier %.4f ece %.4f fit %.2fs cm %s cal %s" % (x["average_precision"]["mean"], *x["average_precision"]["ci95_nadeau_bengio"], x["roc_auc"]["mean"], x["precision"]["mean"], x["recall"]["mean"], x["f1"]["mean"], x["brier"]["mean"], x["ece10"]["mean"], x["fit_time_s_mean"], x["summed_confusion_matrix_25_folds"], x.get("calibrator_chosen_counts")))
print(json.dumps(pair, indent=0)[:3000]); print(json.dumps(repro)); print(spread); print(lat)
