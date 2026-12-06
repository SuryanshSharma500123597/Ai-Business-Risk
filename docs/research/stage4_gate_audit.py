r"""Stage 4 gate audit: independent checks of the risk engine (version 3.0.0). Synthetic data only.

    .venv\Scripts\python.exe -B docs\research\stage4_gate_audit.py OUTPUT.json

Formulas here are written from docs/01_architecture/risk-engine.md, not by calling the calculators,
so agreement is a second implementation agreeing and not the code agreeing with itself. It reads no
settings or database, changes nothing and refuses to overwrite its output.
"""

# ruff: noqa: E501
from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.data_engine.contracts import CompanyDataset, SyntheticCompanyConfig  # noqa: E402
from backend.data_engine.ingest.synthetic import generate_company  # noqa: E402
from backend.data_engine.normalize.periods import to_frequency  # noqa: E402
from backend.risk_engine.contracts import get_severity_label  # noqa: E402
from backend.risk_engine.engine import QuantitativeRiskEngine  # noqa: E402
from backend.risk_engine.registry import build_default_registry  # noqa: E402

SPEC = ROOT / "docs/01_architecture/risk-engine.md"
PER_YEAR = {"monthly": 12, "quarterly": 4, "annual": 1}


# --- anchors: specification tables against the registry --------------------------------------


def spec_anchors() -> dict[str, list[tuple[float, float]]]:
    found: dict[str, list[tuple[float, float]]] = {}
    for line in SPEC.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.split("|")[1:-1]]
        if len(cells) < 3 or not cells[0].startswith("`"):
            continue
        pairs = re.findall(r"≥?(-?\d+(?:\.\d+)?)→(\d+)", cells[-1].replace("−", "-"))
        if pairs:
            for name in re.findall(r"`(\w+)`", cells[0]):
                found[name] = [(float(x), float(y)) for x, y in pairs]
    return found


def compare_anchors() -> dict[str, Any]:
    spec = spec_anchors()
    differ, absent = {}, []
    for definition in build_default_registry().list_metrics():
        mine = sorted((float(x), float(y)) for x, y in definition.anchors)
        if definition.metric_id not in spec:
            absent.append(definition.metric_id)
            continue
        theirs = sorted(spec[definition.metric_id])
        extra = [p for p in mine if p not in theirs]
        lost = [p for p in theirs if p not in mine]
        if extra or lost:
            differ[definition.metric_id] = {"only_in_code": extra, "only_in_spec": lost}
    return {"compared": len(spec), "different": differ, "no_anchor_row_in_spec": absent}


# --- values: second implementation -----------------------------------------------------------


def expected_values(data: dict[str, Any]) -> dict[str, float]:
    periods, sector = data["periods"], str(data["profile"]["sector"])
    p = periods[-1]
    frequency = str(p["frequency"])
    n = PER_YEAR[frequency]
    year = periods[-n:]

    def total(name: str) -> float:
        return math.fsum(x[name] for x in year)

    def shares(bucket: str) -> list[float]:
        return sorted((s["share"] for s in (p.get(bucket) or [])), reverse=True)

    buckets = [shares(b) for b in ("customers", "suppliers", "products", "regions") if shares(b)]
    revenue, cogs, ebitda = total("revenue"), total("cogs"), total("ebitda")
    out = {
        "gross_margin": 100 * (p["revenue"] - p["cogs"]) / p["revenue"],
        "operating_margin": 100 * p["ebit"] / p["revenue"],
        "net_margin": 100 * p["net_income"] / p["revenue"],
        "roa": 100 * total("net_income") / p["total_assets"],
        "roe": 100 * total("net_income") / p["equity"],
        "debt_to_equity": p["total_debt"] / p["equity"],
        "debt_to_ebitda": p["total_debt"] / ebitda,
        "interest_coverage": p["ebit"] / p["interest_expense"],
        "dscr": ebitda / (total("interest_expense") + p["st_debt"]),
        "current_ratio": p["current_assets"] / p["current_liabilities"],
        "quick_ratio": (p["current_assets"] - p["inventory"]) / p["current_liabilities"],
        "cash_ratio": p["cash"] / p["current_liabilities"],
        "st_obligation_coverage": p["cash"] / (p["st_debt"] or p["current_liabilities"]),
        "dso": p["receivables"] / revenue * 365,
        "dio": p["inventory"] / cogs * 365,
        "dpo": p["payables"] / cogs * 365,
        "rate_sensitivity": 100 * p["total_debt"] * 0.01
        * (p.get("rate_exposure") or {}).get("floating_debt_share", 0.5) / ebitda,
    }
    out["ccc"] = out["dso"] + out["dio"] - out["dpo"]

    recent = periods[-{"monthly": 6, "quarterly": 2, "annual": 1}[frequency]:]
    mean_ocf = sum(x["ocf"] for x in recent) / len(recent)
    mean_ocf /= 3 if frequency == "quarterly" else 1  # registry 3.0.0: risk-engine.md §1b
    if mean_ocf >= 0:
        out["cash_runway_months"] = 999.0
    else:
        out["cash_runway_months"] = p["cash"] / (-mean_ocf / (12 if frequency == "annual" else 1))

    if len(periods) >= 24:
        r = [x["revenue"] for x in periods]
        steps = [b / a - 1 for a, b in zip(r, r[1:], strict=False)]
        mean = sum(steps) / len(steps)
        out["revenue_volatility"] = (
            100 * math.sqrt(sum((s - mean) ** 2 for s in steps) / len(steps)) * math.sqrt(n)
        )
    if frequency == "monthly":
        ys = [x["receivables"] / (x["revenue"] * 12) * 365 for x in periods[-12:]]
        xs = range(len(ys))
        mx, my = sum(xs) / len(ys), sum(ys) / len(ys)
        out["receivable_trend"] = (
            12 * sum((i - mx) * (v - my) for i, v in zip(xs, ys, strict=True))
            / sum((i - mx) ** 2 for i in xs)
        )

    ta, tl = p["total_assets"], p["total_liabilities"]
    x1 = (p["current_assets"] - p["current_liabilities"]) / ta
    x2, x3, x4 = total("net_income") / ta, total("ebit") / ta, p["equity"] / tl
    x5 = revenue / ta
    if "manufacturing" in sector:
        out["altman_z_distance"] = (
            0.717 * x1 + 0.847 * x2 + 3.107 * x3 + 0.420 * x4 + 0.998 * x5
        )
    else:
        out["altman_z_distance"] = 6.56 * x1 + 3.26 * x2 + 6.72 * x3 + 1.05 * x4

    if buckets:
        out["hhi"] = sum(sum(s * s for s in b) for b in buckets) / len(buckets)
        out["cr1"] = sum(b[0] for b in buckets) / len(buckets)
        out["cr3"] = sum(min(1.0, sum(b[:3])) for b in buckets) / len(buckets)
    if shares("customers"):
        out["receivables_concentration"] = sum(s * s for s in shares("customers"))
    if shares("suppliers"):
        out["supplier_concentration"] = sum(s * s for s in shares("suppliers"))
    out["single_source_flags"] = float(sum(s > 0.6 for s in shares("suppliers")))
    fx = p.get("fx_exposure") or {}
    out["fx_exposure_score"] = 70 * (
        0.6 * fx.get("import_cost_share", 0) + 0.4 * fx.get("foreign_revenue_share", 0)
    )
    out["commodity_exposure_score"] = 70 * (p.get("commodity_exposure") or {}).get("cost_share", 0)
    out["opex_rigidity"] = 0.5
    out["gdp_sensitivity"] = 1.2 if "manufacturing" in sector else 1.0 if "retail" in sector else 0.8
    return out


def interpolate(value: float, anchors: list[tuple[float, float]]) -> float:
    points = sorted(anchors)
    if value <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:], strict=False):
        if value <= x1:
            return y0 + (y1 - y0) * (value - x0) / (x1 - x0)
    return points[-1][1]


def datasets() -> dict[str, CompanyDataset]:
    out = {}
    for seed in (1001, 1002, 1003, 1004, 1005):
        for sector in ("manufacturing", "retail", "services_saas"):
            made = generate_company(SyntheticCompanyConfig(seed=seed, periods=36, sector=sector))
            base = CompanyDataset.model_validate(made.model_dump(mode="json"))
            out[f"{seed} {sector} monthly"] = base
            for frequency in ("quarterly", "annual"):
                grouped, _ = to_frequency(list(base.periods), frequency)
                out[f"{seed} {sector} {frequency}"] = base.model_copy(update={"periods": grouped})
    return out


def check_engine() -> dict[str, Any]:
    engine = QuantitativeRiskEngine()
    anchors = {d.metric_id: d.anchors for d in build_default_registry().list_metrics()}
    counts = {"values": 0, "scores": 0, "dimensions": 0, "composites": 0, "severities": 0}
    mismatches: list[str] = []
    unchecked: set[str] = set()
    for label, dataset in datasets().items():
        data = dataset.model_dump(mode="python")
        report = engine.evaluate_company(dataset)
        want = expected_values(data)
        for m in report.metrics:
            if m.value is not None and m.status in ("valid", "flagged"):
                if m.metric_id not in want:
                    unchecked.add(m.metric_id)
                elif not math.isclose(m.value, want[m.metric_id], rel_tol=1e-9, abs_tol=1e-9):
                    mismatches.append(
                        f"{label} {m.metric_id}: engine {m.value} audit {want[m.metric_id]}"
                    )
                counts["values"] += m.metric_id in want
            elif m.metric_id in want and m.status == "insufficient_history":
                mismatches.append(f"{label} {m.metric_id}: unavailable but audit has a value")
            if m.score is not None and m.forced_score is None:
                counts["scores"] += 1
                if not math.isclose(m.score, interpolate(m.value, anchors[m.metric_id])):
                    mismatches.append(f"{label} {m.metric_id}: score {m.score}")
        dims = []
        for name, dim in report.composite.dimensions.items():
            scores = [m.score for m in dim.metrics if m.score is not None]
            if not scores:
                continue
            mine = sum(scores) / len(scores)
            dims.append(mine)
            counts["dimensions"] += 1
            if not math.isclose(mine, dim.score):
                mismatches.append(f"{label} dimension {name}")
        counts["composites"] += 1
        if not math.isclose(sum(dims) / len(dims), report.composite.score):
            mismatches.append(f"{label} composite")
        again = engine.evaluate_company(dataset)
        if again.model_dump(mode="json") != report.model_dump(mode="json"):
            mismatches.append(f"{label} not reproducible")
    for score, label in ((0, "Low"), (24.999, "Low"), (25, "Moderate"), (49.999, "Moderate"),
                         (50, "High"), (74.999, "High"), (75, "Critical"), (100, "Critical")):
        counts["severities"] += 1
        if get_severity_label(score) != label:
            mismatches.append(f"severity at {score}")
    return {"datasets": len(datasets()), "checked": counts, "mismatches": mismatches,
            "metrics_with_a_value_but_no_audit_formula": sorted(unchecked)}


# --- edge cases: what the engine does with missing, zero, negative and extreme inputs ----------


def edge_cases() -> dict[str, Any]:
    engine = QuantitativeRiskEngine()
    base = generate_company(SyntheticCompanyConfig(seed=1002, periods=24)).model_dump(mode="json")

    def run(changes: dict[str, Any], watch: tuple[str, ...]) -> dict[str, Any]:
        data = json.loads(json.dumps(base))
        for period in data["periods"]:
            period.update(changes)
        report = engine.evaluate_company(data)
        found = {m.metric_id: m for m in report.metrics}
        return {
            "composite": round(report.composite.score, 2),
            "metrics": {
                k: [None if found[k].value is None else round(found[k].value, 3),
                    None if found[k].score is None else round(found[k].score, 1),
                    str(found[k].status)]
                for k in watch
            },
        }

    runway = ("cash_runway_months",)
    cases = {
        "unchanged": run({}, runway),
        "operating cash flow never entered": run({"ocf": None}, runway),
        "heavy cash burn": run({"ocf": -1e12}, runway),
        "no FX, commodity or supplier data": run(
            {"fx_exposure": None, "commodity_exposure": None, "suppliers": None},
            ("fx_exposure_score", "commodity_exposure_score", "single_source_flags")),
        "total debt not entered": run(
            {"total_debt": None, "st_debt": None, "lt_debt": None},
            ("rate_sensitivity", "debt_to_equity", "dscr")),
        "interest and short-term debt not entered": run(
            {"interest_expense": None, "st_debt": None}, ("dscr", "interest_coverage")),
        "inventory not entered": run({"inventory": None}, ("quick_ratio", "dio")),
        "operating loss with zero interest": run(
            {"ebit": -1e6, "interest_expense": 0.0}, ("interest_coverage",)),
        "zero revenue": run({"revenue": 0.0}, ("gross_margin", "dso", "revenue_volatility")),
        "zero COGS": run({"cogs": 0.0}, ("dio", "dpo", "ccc")),
        "negative equity": run({"equity": -1000.0}, ("roe", "debt_to_equity",
                                                     "altman_z_distance")),
        "no liabilities at all": run(
            {"total_liabilities": 0.0, "current_liabilities": 0.0, "total_debt": 0.0,
             "st_debt": 0.0, "lt_debt": 0.0},
            ("altman_z_distance", "current_ratio", "st_obligation_coverage")),
        "zero EBITDA": run({"ebitda": 0.0}, ("debt_to_ebitda", "rate_sensitivity", "dscr")),
        "extreme amounts": run({"revenue": 1e15, "cash": 1e15}, ("dso", "cash_ratio")),
    }
    return cases


def main(target: str) -> None:
    out = Path(target)
    if out.exists():
        raise SystemExit(f"{out} exists; not overwritten")
    document = {"anchors": compare_anchors(), "engine": check_engine(), "edge_cases": edge_cases()}
    out.write_text(json.dumps(document, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(document["anchors"]))
    print(json.dumps(document["engine"], indent=1)[:3000])
    for name, case in document["edge_cases"].items():
        print(name, json.dumps(case))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
