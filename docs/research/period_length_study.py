"""Diagnostic only: effect of period length on ratios and scores. Everything is in memory.

Run from the repository root. Imports the frozen engine unchanged, generates synthetic
companies, and compares the current results with period-consistent alternatives.
"""

import copy
import json
import math
import socket
import statistics as st
import sys
from collections import Counter, defaultdict


def _offline(*_a, **_k):
    raise RuntimeError("network access is disabled for this study")


socket.socket.connect = _offline
socket.create_connection = _offline
sys.path.insert(0, ".")

from backend.data_engine.contracts import SyntheticCompanyConfig
from backend.data_engine.ingest.synthetic import canonical_fixture_configs, generate_company
from backend.risk_engine.contracts import get_severity_label
from backend.risk_engine.engine import QuantitativeRiskEngine
from backend.risk_engine.metrics.credit import calc_altman_z
from backend.risk_engine.scoring import aggregate_composite, aggregate_dimension, score_metric

ENGINE = QuantitativeRiskEngine()
FLOWS = ("revenue", "cogs", "gross_profit", "opex", "ebitda", "da", "ebit",
         "interest_expense", "tax", "net_income")  # ocf/capex/fcf stay monthly: runway needs it
LISTED_IN_PHASE2 = ("dso", "dio", "dpo", "ccc", "debt_to_ebitda", "roa", "roe", "rate_sensitivity")
ALSO_AFFECTED = ("dscr", "altman_z_distance", "receivable_trend")
AFFECTED = LISTED_IN_PHASE2 + ALSO_AFFECTED
K_MONTH = 12.0


def raw(config):
    return generate_company(config).model_dump(mode="python")


def scaled(data, factor):
    out = copy.deepcopy(data)
    for p in out["periods"]:
        k = factor(p)
        for f in FLOWS:
            if p.get(f) is not None:
                p[f] = p[f] * k
    return out


def month_factor(_p):
    return K_MONTH


def calendar_factor(p):
    return 365.0 / ((p["period_end"] - p["period_start"]).days + 1)


def metrics_of(data):
    return {m.metric_id: m for m in ENGINE.evaluate_company(data).metrics}


def reaggregate(metrics):
    by_dim = defaultdict(list)
    for m in metrics.values():
        by_dim[m.dimension].append(m.model_copy(deep=True))
    return aggregate_composite({d: aggregate_dimension(d, ms) for d, ms in by_dim.items()})


def splice(current, alternative, ids):
    return {k: (alternative[k] if k in ids else v) for k, v in current.items()}


def trailing_year(data):
    """Latest period's flows replaced by the sum of the last 12 months; None if incomplete."""
    window = data["periods"][-12:]
    if len(window) < 12:
        return None
    out = scaled(data, month_factor)
    for f in FLOWS:
        values = [p.get(f) for p in window]
        if data["periods"][-1].get(f) is not None:
            if any(v is None for v in values):
                return None
            out["periods"][-1][f] = sum(values)
    return out


def variants(data):
    current = metrics_of(data)
    month_data = scaled(data, month_factor)
    month = metrics_of(month_data)
    for mid, m in month.items():  # nothing outside the affected list may move
        if mid not in AFFECTED:
            a, b = current[mid].score, m.score
            assert (a is None) == (b is None) and (a is None or math.isclose(a, b, abs_tol=1e-7)), (mid, a, b)
    result = {"current": current}
    result["A_period_scaled"] = splice(current, month, AFFECTED)
    result["A8_phase2_list_only"] = splice(current, month, LISTED_IN_PHASE2)

    ttm = trailing_year(data)
    if ttm is not None:
        ttm_metrics = metrics_of(ttm)
        ttm_metrics["receivable_trend"] = month["receivable_trend"]
        result["B_trailing_12m"] = splice(current, ttm_metrics, AFFECTED)

    cal = metrics_of(scaled(data, calendar_factor))
    result["D_calendar_days"] = splice(current, cal, AFFECTED)

    # E: as A, but net income is left monthly where Altman uses it as a retained-earnings proxy
    period = dict(month_data["periods"][-1])
    period["net_income"] = data["periods"][-1]["net_income"]
    anchors = ENGINE.registry.get("altman_z_distance").anchors
    altman = score_metric(calc_altman_z(period, profile=data["profile"]), anchors)
    result["E_altman_x2_unscaled"] = dict(result["A_period_scaled"], altman_z_distance=altman)
    return result


def evaluate(data):
    out = {}
    for name, metrics in variants(data).items():
        out[name] = (metrics, reaggregate(metrics))
    official = ENGINE.evaluate_company(data).composite.score
    assert math.isclose(official, out["current"][1].score, abs_tol=1e-9)
    return out


# ---------------------------------------------------------------- population
SECTORS = ("manufacturing", "retail", "services_saas")
HEALTH = ("healthy", "stable", "stressed")
CONCENTRATION = ("dispersed", "moderate", "concentrated")
SEEDS_PER_CELL = 30
FIRST_SEED = 30001  # outside the canonical 1001-1005 and the reserved M4 range 20001-20090

companies, skipped = [], []
seed = FIRST_SEED
for sector in SECTORS:
    for health in HEALTH:
        for conc in CONCENTRATION:
            made = 0
            while made < SEEDS_PER_CELL:
                cfg = SyntheticCompanyConfig(sector=sector, health=health, concentration=conc, seed=seed)
                seed += 1
                try:
                    data = raw(cfg)
                except ValueError as exc:  # existing generator limitation; not changed here
                    skipped.append((cfg.seed, conc, type(exc).__name__))
                    continue
                companies.append({"seed": cfg.seed, "sector": sector, "health": health,
                                  "concentration": conc, "res": evaluate(data)})
                made += 1
print("skipped seeds", len(skipped), dict(Counter(c for _s, c, _e in skipped)), skipped[:6])
N = len(companies)
print("companies", N, "seeds", FIRST_SEED, "to", seed - 1)

VARIANTS = ["A_period_scaled", "B_trailing_12m", "D_calendar_days", "E_altman_x2_unscaled", "A8_phase2_list_only"]
DIMS = list(companies[0]["res"]["current"][1].dimensions)
summary = {"n": N}


def med(values):
    values = [v for v in values if v is not None]
    return round(st.median(values), 3) if values else None


def mean(values):
    values = [v for v in values if v is not None]
    return round(st.fmean(values), 2) if values else None


print("\n== metric table: median value | mean score | % score>=75 | % score>=50")
for mid in AFFECTED:
    for name in ["current", "A_period_scaled", "B_trailing_12m"]:
        ms = [c["res"][name][0][mid] for c in companies]
        scores = [m.score for m in ms if m.score is not None]
        print(f"{mid:20s} {name:18s} n={len(scores):3d} median={med([m.value for m in ms])} "
              f"mean_score={mean(scores)} crit={100 * sum(s >= 75 for s in scores) / len(scores):.1f} "
              f"high+={100 * sum(s >= 50 for s in scores) / len(scores):.1f}")

print("\n== dimensions: mean score and severity changes vs current")
for d in DIMS:
    base = [c["res"]["current"][1].dimensions[d] for c in companies]
    line = [d, f"current={mean([x.score for x in base])}"]
    for name in ["A_period_scaled", "B_trailing_12m"]:
        alt = [c["res"][name][1].dimensions[d] for c in companies]
        changed = sum(a.severity != b.severity for a, b in zip(base, alt))
        line.append(f"{name}: mean={mean([x.score for x in alt])} changed={changed} ({100 * changed / N:.1f}%)")
    print(" | ".join(line))

print("\n== composite")
base_scores = [c["res"]["current"][1].score for c in companies]
for name in ["current", *VARIANTS]:
    comps = [c["res"][name][1] for c in companies]
    scores = [x.score for x in comps]
    cats = Counter(str(x.severity) for x in comps)
    changed = [c for c in companies if c["res"][name][1].severity != c["res"]["current"][1].severity]
    deltas = [s - b for s, b in zip(scores, base_scores)]
    print(f"{name:22s} mean={mean(scores)} min={min(scores):.2f} max={max(scores):.2f} cats={dict(cats)} "
          f"changed={len(changed)} ({100 * len(changed) / N:.1f}%) delta min/med/max="
          f"{min(deltas):.2f}/{st.median(deltas):.2f}/{max(deltas):.2f} over85={sum(s > 85 for s in scores)}")

print("\n== transitions (current -> variant)")
for name in VARIANTS:
    print(name, dict(Counter(f"{c['res']['current'][1].severity}->{c['res'][name][1].severity}" for c in companies)))

print("\n== by health and sector (A and B)")
for key, values in (("health", HEALTH), ("sector", SECTORS)):
    for v in values:
        group = [c for c in companies if c[key] == v]
        parts = [f"{key}={v} n={len(group)}"]
        for name in ["current", "A_period_scaled", "B_trailing_12m"]:
            sc = [c["res"][name][1].score for c in group]
            cats = Counter(str(c["res"][name][1].severity) for c in group)
            ch = sum(c["res"][name][1].severity != c["res"]["current"][1].severity for c in group)
            parts.append(f"{name}: mean={mean(sc)} sd={st.pstdev(sc):.2f} {dict(cats)} changed={ch}")
        print(" | ".join(parts))


def separation(name, sector=None):
    """Share of (stressed, healthy) pairs in which the stressed company scores higher."""
    pool = [c for c in companies if sector is None or c["sector"] == sector]
    s = [c["res"][name][1].score for c in pool if c["health"] == "stressed"]
    h = [c["res"][name][1].score for c in pool if c["health"] == "healthy"]
    return round(sum((a > b) + 0.5 * (a == b) for a in s for b in h) / (len(s) * len(h)), 4)


def ranks(values):
    order = sorted(range(len(values)), key=values.__getitem__)
    out = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            out[order[k]] = (i + j) / 2
        i = j + 1
    return out


print("\n== separation stressed vs healthy, rank agreement with current")
for name in ["current", "A_period_scaled", "B_trailing_12m"]:
    rho = st.correlation(ranks(base_scores), ranks([c["res"][name][1].score for c in companies]))
    print(name, "separation all", separation(name), {s: separation(name, s) for s in SECTORS}, "spearman", round(rho, 4))

print("\n== mean change in composite points by metric (A, B)")
for name in ["A_period_scaled", "B_trailing_12m"]:
    for mid in AFFECTED:
        def contribution(c, variant):
            comp = c["res"][variant][1]
            return next(m.contribution_to_composite for d in comp.dimensions.values()
                        for m in d.metrics if m.metric_id == mid)
        print(name, mid, round(st.fmean(contribution(c, name) - contribution(c, "current") for c in companies), 3))

print("\n== metrics in the High band or above per company (all metrics)")
for name in ["current", "A_period_scaled", "B_trailing_12m"]:
    counts = [sum((m.score or 0) >= 50 for m in c["res"][name][0].values()) for c in companies]
    print(name, mean(counts))


print("\n== saturation: share of companies on the single most common score, distinct scores")
for mid in AFFECTED:
    cells = []
    for name in ["current", "A_period_scaled"]:
        scores = [round(c["res"][name][0][mid].score, 1) for c in companies]
        value, count = Counter(scores).most_common(1)[0]
        cells.append(f"{name}: {100 * count / N:.1f}% at {value}, distinct {len(set(scores))}")
    print(mid, " | ".join(cells))

print("\n== metrics whose High-band status changes per company (A): mean",
      mean([sum(((c["res"]["current"][0][m].score or 0) >= 50) != ((c["res"]["A_period_scaled"][0][m].score or 0) >= 50)
                for m in AFFECTED) for c in companies]))
print("composite severity changes under both A and B for the same companies:",
      sum((c["res"]["A_period_scaled"][1].severity != c["res"]["current"][1].severity)
          and (c["res"]["B_trailing_12m"][1].severity != c["res"]["current"][1].severity) for c in companies),
      "| A and B disagree on category:",
      sum(c["res"]["A_period_scaled"][1].severity != c["res"]["B_trailing_12m"][1].severity for c in companies))


def show(label, res):
    print(f"\n-- {label}")
    for mid in AFFECTED:
        cells = []
        for name in ["current", "A_period_scaled", "B_trailing_12m"]:
            m = res[name][0][mid]
            value = "n/a" if m.value is None else f"{m.value:.2f}"
            score = "n/a" if m.score is None else f"{m.score:.0f}"
            cells.append(f"{value} ({score})")
        print(f"{mid:20s}", " | ".join(cells))
    for d in DIMS:
        print(f"dim {d:20s}", " | ".join(f"{res[n][1].dimensions[d].score:.1f}"
                                          for n in ["current", "A_period_scaled", "B_trailing_12m"]))
    print("composite", " | ".join(f"{res[n][1].score:.2f} {res[n][1].severity}"
                                   for n in ["current", "A_period_scaled", "B_trailing_12m"]))


print("\n== canonical fixtures")
for key, cfg in canonical_fixture_configs().items():
    show(f"{key} seed {cfg.seed}", evaluate(raw(cfg)))


def delta(c):
    return c["res"]["A_period_scaled"][1].score - c["res"]["current"][1].score


for label, chosen in (("largest fall under A", min(companies, key=delta)),
                      ("largest rise or smallest fall under A", max(companies, key=delta)),
                      ("median change under A", sorted(companies, key=delta)[N // 2])):
    show(f"{label}: seed {chosen['seed']} {chosen['sector']} {chosen['health']} {chosen['concentration']}", chosen["res"])

# ---------------------------------------------------------------- checks
print("\n== check 1: annual reporting of the same company equals the trailing-12-month variant")
mismatch, compared, unusable = [], 0, 0
for c in companies:
    base = dict(sector=c["sector"], health=c["health"], concentration=c["concentration"], seed=c["seed"])
    try:  # the annual generator needs at least 3 years, so compare 36 months with 3 years
        monthly = raw(SyntheticCompanyConfig(**base, periods=36))
        annual = metrics_of(raw(SyntheticCompanyConfig(**base, frequency="annual", periods=3)))
    except ValueError:
        unusable += 1
        continue
    ttm = metrics_of(trailing_year(monthly))
    for mid in AFFECTED:
        if mid == "receivable_trend":
            continue
        a, b = annual[mid], ttm[mid]
        compared += 1
        same = (a.value is None and b.value is None) or (
            a.value is not None and b.value is not None and math.isclose(a.value, b.value, rel_tol=1e-9, abs_tol=1e-9))
        score_same = (a.score is None and b.score is None) or math.isclose(a.score, b.score, abs_tol=1e-7)
        if not same or not score_same:
            mismatch.append((c["seed"], mid, a.value, b.value))
print("companies skipped by the generator in this check", unusable)
print("compared", compared, "mismatches", len(mismatch), mismatch[:5])

print("\n== check 2: hand formulas reproduce engine values (current k=1, variant A k=12)")
checked, bad = 0, []
for c in companies:
    data = raw(SyntheticCompanyConfig(sector=c["sector"], health=c["health"], concentration=c["concentration"], seed=c["seed"]))
    p = data["periods"][-1]
    f = p["rate_exposure"]["floating_debt_share"]
    for name, k in (("current", 1.0), ("A_period_scaled", 12.0)):
        dso = p["receivables"] / (p["revenue"] * k) * 365
        dio = p["inventory"] / (p["cogs"] * k) * 365
        dpo = p["payables"] / (p["cogs"] * k) * 365
        hand = {"dso": dso, "dio": dio, "dpo": dpo, "ccc": dso + dio - dpo,
                "roa": p["net_income"] * k / p["total_assets"] * 100,
                # frozen edge case: equity <= 0 reports 0.0 with a forced score of 100
                "roe": p["net_income"] * k / p["equity"] * 100 if p["equity"] > 0 else 0.0,
                "dscr": p["ebitda"] * k / (p["interest_expense"] * k + p["st_debt"])}
        if p["ebitda"] > 0:
            hand["debt_to_ebitda"] = p["total_debt"] / (p["ebitda"] * k)
            hand["rate_sensitivity"] = p["total_debt"] * f * 0.01 / (p["ebitda"] * k) * 100
        for mid, expected in hand.items():
            got = c["res"][name][0][mid].value
            checked += 1
            if got is None or not math.isclose(got, expected, rel_tol=1e-9, abs_tol=1e-9):
                bad.append((c["seed"], name, mid, got, expected))
print("companies with equity <= 0:",
      sum(c["res"]["current"][0]["roe"].status == "flagged" for c in companies))
print("checked", checked, "mismatches", len(bad), bad[:5])

print("\n== check 3: generator's own debt/EBITDA multiple (healthy 1.2, stable 2.6, stressed 4.8)")
for h in HEALTH:
    group = [c for c in companies if c["health"] == h]
    for name in ["current", "A_period_scaled"]:
        values = [c["res"][name][0]["debt_to_ebitda"].value for c in group]
        print(h, name, "median", med(values), "flagged(no ratio)", sum(v is None for v in values))

config = sys.modules.get("backend.core.config")
print("\nsettings object ever built (that is what reads .env):",
      bool(config and config.get_settings.cache_info().currsize))
