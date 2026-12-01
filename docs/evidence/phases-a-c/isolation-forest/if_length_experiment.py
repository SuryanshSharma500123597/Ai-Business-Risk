"""How does Isolation Forest detection quality depend on series length (read-only experiment)?

Per (periods, anomaly type, seed): generate a monthly synthetic company with one injected
anomaly in the last third, fit the production IF on complete rows (as the graph node does) and
score the complete rows. Metrics use the project's own evaluate.py helpers.
"""

from __future__ import annotations

import json
import statistics as st
import sys
import warnings

warnings.filterwarnings("ignore")

from backend.data_engine.contracts import AnomalyInjection, AnomalyType, SyntheticCompanyConfig
from backend.data_engine.ingest.synthetic import _anomaly_active, generate_company
from backend.ml_engine.baseline import rolling_rule_baseline
from backend.ml_engine.evaluate import _pr_auc, _roc_auc
from backend.ml_engine.features import build_feature_frame
from backend.ml_engine.models import fit_isolation_forest, threshold_from_expected_rate

PERIODS = [12, 15, 18, 24, 30, 36]
SEEDS = list(range(2001, 2016))
TYPES = [AnomalyType.MARGIN_COLLAPSE, AnomalyType.RECEIVABLE_SPIKE, AnomalyType.COST_EXPLOSION]
RATE = 4 / 24

rows = []
for p in PERIODS:
    for typ in TYPES:
        for seed in SEEDS:
            inj = AnomalyInjection(type=typ, start_month=p - 6, duration_months=3, magnitude=0.6)
            cfg = SyntheticCompanyConfig(seed=seed, periods=p, inject_anomalies=[inj])
            company = generate_company(cfg)
            frame = build_feature_frame(company.periods)
            complete = frame.dropna()
            n_complete = len(complete)
            rec = {"periods": p, "type": typ.value, "seed": seed, "complete_rows": n_complete}
            if n_complete < 2:
                rec["status"] = "too_few_rows"
                rows.append(rec)
                continue
            labels = [_anomaly_active(inj, int(i) + 1) for i in complete.index]
            rec["positives_in_scored_rows"] = sum(labels)
            if sum(labels) == 0 or sum(labels) == len(labels):
                rec["status"] = "no_label_contrast"
                rows.append(rec)
                continue
            fitted = fit_isolation_forest(frame)
            scored = complete.reset_index(drop=True)
            scores = fitted.anomaly_scores(scored)
            decisions = fitted.decision_values(scored)
            thr = threshold_from_expected_rate(fitted.train_decision, RATE)
            flags = [(-d) >= thr for d in decisions]
            rule = rolling_rule_baseline(frame)
            rule_scores = [rule.scores[int(i)] for i in complete.index]
            rec.update(
                status="ok",
                roc_auc=_roc_auc(scores, labels),
                pr_auc=_pr_auc(scores, labels),
                prevalence=sum(labels) / len(labels),
                recall=sum(1 for f, y in zip(flags, labels) if f and y) / sum(labels),
                flagged=sum(flags),
                rule_pr_auc=_pr_auc(rule_scores, labels),
            )
            rows.append(rec)

json.dump(rows, open('.tmp/if_length_experiment.json', 'w'))
import collections
print(collections.Counter((r['type'], r['status']) for r in rows))
summary = {}
for p in PERIODS:
    ok = [r for r in rows if r["periods"] == p and r.get("status") == "ok"]
    allp = [r for r in rows if r["periods"] == p]
    summary[p] = {
        "runs": len(allp),
        "usable_runs": len(ok),
        "complete_rows_median": st.median(r["complete_rows"] for r in allp),
        "roc_auc_mean": round(st.mean(r["roc_auc"] for r in ok), 3) if ok else None,
        "pr_auc_mean": round(st.mean(r["pr_auc"] for r in ok), 3) if ok else None,
        "prevalence_mean": round(st.mean(r["prevalence"] for r in ok), 3) if ok else None,
        "recall_at_train_quantile_mean": round(st.mean(r["recall"] for r in ok), 3) if ok else None,
        "rule_baseline_pr_auc_mean": round(st.mean(r["rule_pr_auc"] for r in ok), 3) if ok else None,
    }
print(json.dumps(summary, indent=1))
by_type = {}
for typ in TYPES:
    ok = [r for r in rows if r["type"] == typ.value and r.get("status") == "ok" and r["periods"] >= 24]
    if not ok:
        by_type[typ.value] = "no usable runs"
        continue
    by_type[typ.value] = {
        "roc_auc_mean(P>=24)": round(st.mean(r["roc_auc"] for r in ok), 3),
        "pr_auc_mean(P>=24)": round(st.mean(r["pr_auc"] for r in ok), 3),
    }
print(json.dumps(by_type, indent=1))
json.dump(rows, open(".tmp/if_length_experiment.json", "w"))
