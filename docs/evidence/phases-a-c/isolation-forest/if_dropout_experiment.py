"""Quantify the effect of dropping rows with undefined debt_to_ebitda (production behaviour) versus
imputing the engine's worst-band sentinel (999) so those rows stay scoreable. Read-only experiment."""

from __future__ import annotations

import json
import statistics as st
import warnings

warnings.filterwarnings("ignore")

from backend.data_engine.contracts import AnomalyInjection, AnomalyType, SyntheticCompanyConfig
from backend.data_engine.ingest.synthetic import _anomaly_active, generate_company
from backend.ml_engine.evaluate import _pr_auc, _roc_auc
from backend.ml_engine.features import build_feature_frame
from backend.ml_engine.models import fit_isolation_forest, threshold_from_expected_rate

RATE = 4 / 24
PERIODS = [18, 24, 36]
SEEDS = list(range(2001, 2021))
TYPES = list(AnomalyType)
SENTINEL = 999.0  # the engine's existing sentinel for undefined leverage-type ratios

rows = []
for p in PERIODS:
    for typ in TYPES:
        for seed in SEEDS:
            inj = AnomalyInjection(type=typ, start_month=p - 6, duration_months=3, magnitude=0.6)
            company = generate_company(SyntheticCompanyConfig(seed=seed, periods=p, inject_anomalies=[inj]))
            frame = build_feature_frame(company.periods)
            # months where rolling features exist (what any variant could possibly score)
            eligible = frame.drop(columns=["debt_to_ebitda"]).dropna().index
            truth = {int(i): _anomaly_active(inj, int(i) + 1) for i in eligible}
            total_pos = sum(truth.values())
            rec = {"periods": p, "type": typ.value, "seed": seed, "injected_rows_eligible": total_pos}
            for name, fr in (("production_dropna", frame),
                             ("sentinel_999", frame.assign(debt_to_ebitda=frame["debt_to_ebitda"].fillna(SENTINEL)))):
                complete = fr.dropna()
                kept = [int(i) for i in complete.index]
                labels = [truth[i] for i in kept if i in truth]
                rec[name] = {"scored_rows": len(kept), "injected_rows_scored": sum(labels)}
                if sum(labels) == 0 or sum(labels) == len(labels):
                    rec[name]["roc_auc"] = None
                    rec[name]["recall_at_quantile"] = 0.0 if total_pos else None
                    continue
                fitted = fit_isolation_forest(fr)
                scored = complete.reset_index(drop=True)
                scores = fitted.anomaly_scores(scored)
                thr = threshold_from_expected_rate(fitted.train_decision, RATE)
                flags = [(-d) >= thr for d in fitted.decision_values(scored)]
                rec[name]["roc_auc"] = _roc_auc(scores, labels)
                rec[name]["pr_auc"] = _pr_auc(scores, labels)
                rec[name]["recall_at_quantile"] = sum(1 for f, y in zip(flags, labels) if f and y) / total_pos
            rows.append(rec)

json.dump(rows, open(".tmp/if_dropout_experiment.json", "w"))
out = {}
for typ in TYPES:
    for variant in ("production_dropna", "sentinel_999"):
        sub = [r for r in rows if r["type"] == typ.value and r["periods"] >= 24]
        visible = st.mean(r[variant]["injected_rows_scored"] / r["injected_rows_eligible"] for r in sub)
        rec = st.mean(r[variant]["recall_at_quantile"] for r in sub if r[variant]["recall_at_quantile"] is not None)
        aucs = [r[variant]["roc_auc"] for r in sub if r[variant].get("roc_auc") is not None]
        prs = [r[variant]["pr_auc"] for r in sub if r[variant].get("pr_auc") is not None]
        out[f"{typ.value}/{variant}"] = {
            "share_of_injected_rows_that_reach_the_model": round(visible, 3),
            "recall_of_injected_rows_at_train_quantile": round(rec, 3),
            "roc_auc_mean_where_defined": round(st.mean(aucs), 3) if aucs else None,
            "pr_auc_mean_where_defined": round(st.mean(prs), 3) if prs else None,
            "runs_with_defined_auc": len(aucs),
            "runs": len(sub),
        }
print(json.dumps(out, indent=1))
