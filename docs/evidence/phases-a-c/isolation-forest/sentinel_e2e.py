"""End-to-end check of the ml_anomaly node after the sentinel fix (synthetic data, 24 monthly periods)."""

from __future__ import annotations

import json
import statistics as st
import warnings

warnings.filterwarnings("ignore")

from backend.agents.nodes.orchestration import make_ml_anomaly_node
from backend.agents.state import RunConfig, ValidatedData
from backend.data_engine.contracts import (
    AnomalyInjection,
    AnomalyType,
    CompanyDataset,
    SyntheticCompanyConfig,
)
from backend.data_engine.ingest.synthetic import generate_company

node = make_ml_anomaly_node()
SEEDS = list(range(3001, 3021))


def run(dataset: CompanyDataset):
    data = ValidatedData(financials=dataset.model_dump(mode="json"), currency=str(dataset.profile.currency))
    state = {"config": RunConfig(include_ml=True, seed=1), "data": data, "status": "running", "guardrail_events": []}
    return node(state)


out = {}
for typ in AnomalyType:
    hit_runs, recalls = 0, []
    for seed in SEEDS:
        inj = AnomalyInjection(type=typ, start_month=18, duration_months=3, magnitude=0.6)
        company = generate_company(SyntheticCompanyConfig(seed=seed, periods=24, inject_anomalies=[inj]))
        ds = CompanyDataset.model_validate(company.model_dump(mode="json"))
        res = run(ds)
        injected = {str(ds.periods[i].period_end) for i in range(17, 20)}
        flagged = {a.period for a in res["ml"].anomalies}
        hit = len(flagged & injected)
        recalls.append(hit / 3)
        hit_runs += 1 if hit else 0
    out[typ.value] = {
        "runs": len(SEEDS),
        "runs_with_at_least_one_injected_period_flagged": hit_runs,
        "mean_recall_of_injected_periods": round(st.mean(recalls), 3),
    }

flag_counts = []
for seed in SEEDS:
    company = generate_company(SyntheticCompanyConfig(seed=seed, periods=24))
    ds = CompanyDataset.model_validate(company.model_dump(mode="json"))
    flag_counts.append(len(run(ds)["ml"].anomalies))
out["clean_companies_no_injection"] = {
    "runs": len(SEEDS),
    "mean_periods_flagged_of_17_scored": round(st.mean(flag_counts), 2),
    "note": "threshold = train quantile at expected rate 4/24, so about 17*4/24 = 2.8 flags are expected by construction",
}
print(json.dumps(out, indent=1))
