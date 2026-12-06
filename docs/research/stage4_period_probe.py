r"""Read-only probe for the Stage 4 pre-implementation assessment. Writes nothing.

Extends period_length_study.py to quarterly and annual data. The "alternative" values are research
calculations; the application does not produce them and no formula is changed.

    .venv\Scripts\python.exe -B docs\research\stage4_period_probe.py
"""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.data_engine.contracts import CompanyDataset, SyntheticCompanyConfig
from backend.data_engine.ingest.synthetic import generate_company
from backend.data_engine.normalize.periods import to_frequency
from backend.ml_engine.features import build_feature_frame
from backend.risk_engine.engine import QuantitativeRiskEngine
from backend.risk_engine.metrics import credit, liquidity, market, operational
from backend.risk_engine.metrics import financial_strength as fs
from backend.risk_engine.scoring import aggregate_composite, aggregate_dimension, score_metric

E = QuantitativeRiskEngine()
K = {"monthly": 12, "quarterly": 4, "annual": 1}
FLOWS = (
    "revenue",
    "cogs",
    "gross_profit",
    "opex",
    "ebitda",
    "da",
    "ebit",
    "interest_expense",
    "tax",
    "net_income",
    "capex",
    "ocf",
    "fcf",
    "dividends",
)
ELEVEN = (
    "dso",
    "dio",
    "dpo",
    "ccc",
    "debt_to_ebitda",
    "roa",
    "roe",
    "rate_sensitivity",
    "dscr",
    "altman_z_distance",
    "receivable_trend",
)


def scaled(p, k):
    return {**p, **{f: (None if p.get(f) is None else p[f] * k) for f in FLOWS}}


def alternative(data, name):
    """name: 'scale' (latest x k), 'ttm', 'unavailable'."""
    periods = data["periods"]
    k = K[str(periods[-1]["frequency"])]
    rep = E.evaluate_company(data)
    if k == 1 and name != "unavailable":
        latest = periods[-1]
    elif name == "scale":
        latest = scaled(periods[-1], k)
    else:
        window = periods[-k:]
        latest = {
            **periods[-1],
            **{
                f: (None if any(p.get(f) is None for p in window) else sum(p[f] for p in window))
                for f in FLOWS
            },
        }
    hist = [scaled(p, k) for p in periods]
    new = {
        "dso": credit.calc_dso(latest),
        "dio": operational.calc_dio(latest),
        "dpo": operational.calc_dpo(latest),
        "debt_to_ebitda": fs.calc_debt_to_ebitda(latest),
        "roa": fs.calc_roa(latest),
        "roe": fs.calc_roe(latest),
        "rate_sensitivity": market.calc_rate_sensitivity(latest),
        "dscr": fs.calc_dscr(latest),
        "altman_z_distance": credit.calc_altman_z(latest, profile=data["profile"]),
        "receivable_trend": credit.calc_receivable_trend(hist),
    }
    new["ccc"] = operational.calc_ccc(new["dso"].value, new["dio"].value, new["dpo"].value)
    if new["receivable_trend"].value is not None:
        new["receivable_trend"].value *= k / 12
    dims = {}
    for m in rep.metrics:
        d = E.registry.get(m.metric_id)
        if m.metric_id in ELEVEN and (k != 1 or m.metric_id == "receivable_trend"):
            if name == "unavailable":
                if k == 1:
                    dims.setdefault(m.dimension, []).append(m)
                    continue
                m = m.model_copy(update={"score": None})
            else:
                m = score_metric(new[m.metric_id], d.anchors)
        dims.setdefault(m.dimension, []).append(m)
    return aggregate_composite({n: aggregate_dimension(n, v) for n, v in dims.items()})


def dataset(seed, **kw):
    base = generate_company(SyntheticCompanyConfig(seed=seed, **kw))
    return CompanyDataset.model_validate(base.model_dump(mode="json")).model_dump(mode="python")


def at(rep, metric):
    m = next(x for x in rep.metrics if x.metric_id == metric)
    return (
        None if m.value is None else round(m.value, 2),
        None if m.score is None else round(m.score),
    )


print("== canonical golden fixtures (monthly, 24 periods): composite and category")
for seed in (1001, 1002, 1003, 1004, 1005):
    d = dataset(seed, periods=24)
    cur = E.evaluate_company(d).composite
    row = [("current", cur.score, str(cur.severity))]
    for name in ("scale", "ttm", "unavailable"):
        c = alternative(d, name)
        row.append((name, c.score, str(c.severity)))
    print(seed, " | ".join(f"{n} {s:.1f} {v.split('.')[-1]}" for n, s, v in row))

print("== same companies reported monthly / quarterly / annual (current engine)")
for seed in (1002, 1005, 1001):
    d = dataset(seed, periods=36)
    months = CompanyDataset.model_validate(d).periods
    for freq in ("monthly", "quarterly", "annual"):
        periods = months if freq == "monthly" else to_frequency(list(months), freq)[0]
        data = {**d, "periods": [p.model_dump(mode="python") for p in periods]}
        r = E.evaluate_company(data)
        print(
            seed,
            f"{freq:9s} n={len(periods):2d} comp={r.composite.score:.1f}",
            "DSO",
            at(r, "dso"),
            "D/EBITDA",
            at(r, "debt_to_ebitda"),
            "revvol",
            at(r, "revenue_volatility"),
            "trend",
            at(r, "receivable_trend"),
        )

print("== cash runway on one burning balance, same yearly burn")
for freq, ocf in (("monthly", -100.0), ("quarterly", -300.0), ("annual", -1200.0)):
    out = liquidity.calc_cash_runway_months({"cash": 1200.0, "ocf": ocf, "frequency": freq})
    print(freq, "ocf per period", ocf, "-> runway months", out.value)

print("== revenue volatility and receivable trend on annual data (10 years)")
d = dataset(1002, periods=10, frequency="annual")
r = E.evaluate_company(d)
rv, rt = at(r, "revenue_volatility"), at(r, "receivable_trend")
print(
    "revenue_volatility",
    rv,
    "per-year basis would be",
    None if rv[0] is None else round(rv[0] / math.sqrt(12), 2),
)
print(
    "receivable_trend",
    rt,
    "per-year basis would be",
    None if rt[0] is None else round(rt[0] / 12, 2),
)

print("== anomaly features share the calculators")
f = build_feature_frame(
    CompanyDataset.model_validate(
        generate_company(SyntheticCompanyConfig(seed=1002, periods=24)).model_dump(mode="json")
    ).periods
)
print(
    "feature columns from affected calculators:",
    [
        c
        for c in f.columns
        if c.split("_delta")[0].split("_rollvol")[0]
        in ("dso", "dio", "dpo", "ccc", "debt_to_ebitda", "roa", "roe")
    ],
)
