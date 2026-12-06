r"""Stage 4 gate audit: baseline simulation reports of the digital twin. SYNTHETIC COMPANIES ONLY.

    .venv\Scripts\python.exe -B docs\research\stage4_baseline_simulations.py OUTPUT_DIR

Writes baseline-simulations.json and baseline-simulations.md into a new or empty OUTPUT_DIR. Reads
no settings or database and changes no company data. Nothing here is validation against a real
company: it shows that the simulation is reproducible, consistent with its equations and refuses
what it should.
"""

# ruff: noqa: E501
from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.core.errors import AppError  # noqa: E402
from backend.data_engine.contracts import (  # noqa: E402
    CompanyDataset,
    Frequency,
    SyntheticCompanyConfig,
)
from backend.data_engine.ingest.synthetic import generate_company  # noqa: E402
from backend.data_engine.normalize.periods import to_frequency  # noqa: E402
from backend.simulation import scenarios as sc  # noqa: E402
from backend.simulation.stress import StressTestResult, run_stress  # noqa: E402

SEEDS = (1001, 1002, 1003, 1004, 1005)
SCENARIOS: dict[str, dict[str, float]] = {
    "Normal operating conditions": {},
    "Revenue decline": {"revenue_change_pct": -20},
    "Cost increases": {"cogs_change_pct": 12, "opex_change_pct": 8},
    "Cash-flow deterioration": {"ar_days_change": 45, "revenue_change_pct": -10},
    "Liquidity stress": {"supplier_disruption_pct": 60, "ar_days_change": 30},
    "Debt-service pressure": {"interest_rate_change_pp": 5, "revenue_change_pct": -15},
    "Combined stress": {
        "revenue_change_pct": -20, "cogs_change_pct": 10, "interest_rate_change_pp": 2,
        "commodity_price_change_pct": 15, "ar_days_change": 10,
    },
    "Severe combined stress": {
        "revenue_change_pct": -50, "cogs_change_pct": 50, "opex_change_pct": 50,
        "interest_rate_change_pp": 5, "ar_days_change": 60,
    },
}


def company(seed: int, **options: Any) -> CompanyDataset:
    made = generate_company(SyntheticCompanyConfig(seed=seed, **{"periods": 24, **options}))
    return CompanyDataset.model_validate(made.model_dump(mode="json"))


def scenario(name: str, changes: dict[str, Any], horizon: int = 12) -> sc.ValidatedScenario:
    return sc.validate_params(
        {"name": name, "horizon_months": horizon, **changes}, origin=sc.ScenarioOrigin.FORM
    )


def digest(result: StressTestResult) -> str:
    return hashlib.sha256(
        json.dumps(result.model_dump(mode="json"), sort_keys=True).encode()
    ).hexdigest()


def recompute_cash(dataset: CompanyDataset, result: StressTestResult,
                   validated: sc.ValidatedScenario) -> float:
    """Second implementation of simulation.md §2; returns the largest relative cash gap."""
    a = {r.parameter: r.value for r in result.stressed.diagnostics.assumption_records}
    o = sc.to_overrides(validated)
    latest = dataset.periods[-1]
    revenue, cash, debt = latest.revenue, latest.cash, latest.total_debt
    nwc = (latest.receivables or 0) + (latest.inventory or 0) - (latest.payables or 0)
    schedule = latest.debt_schedule or []
    months_of = {"0-3m": range(1, 4), "3-12m": range(4, 13), "1-3y": range(13, 37),
                 "3y+": range(37, 73)}
    worst = 0.0
    for month in result.stressed.months:
        t = month.period_index
        ramp = o.ramp_factor(t)
        demand = revenue * (1 + a["growth_rate"]) ** (1 / 12) * (1 + o.revenue_change * ramp)
        demand *= 1 - o.fx_change * ramp * a["fx_revenue_share"] * a["fx_demand_elasticity"]
        revenue = min(demand, a["revenue_capacity"] * (1 - o.supplier_disruption * ramp))
        keep = 1 - a["pass_through"]
        cogs = (revenue * a["cogs_ratio"]
                * (1 + o.commodity_change * ramp * a["commodity_cost_share"] * keep)
                * (1 + o.fx_change * ramp * a["fx_import_cost_share"] * keep)
                * (1 + o.cogs_change * ramp))
        opex = (a["fixed_cost"] + a["variable_cost_ratio"] * revenue) * (1 + o.opex_change * ramp)
        ebitda = revenue - cogs - opex
        interest = ((a["base_rate"] + o.rate_change * ramp) / 12 * debt * a["floating_debt_share"]
                    + a["base_rate"] / 12 * debt * (1 - a["floating_debt_share"]))
        ebt = ebitda - a["da_monthly"] - interest
        income = ebt - max(0.0, ebt) * a["tax_rate"]
        working = (revenue * (a["dso"] + o.ar_days_change * ramp) / 30
                   + cogs * a["dio"] / 30 - cogs * a["dpo"] / 30)
        ocf = income + a["da_monthly"] - (working - nwc)
        nwc = working
        principal = 0.0
        for entry in schedule:
            window = months_of[str(entry.bucket)]
            if t in window:
                principal += entry.amount / len(window)
        principal = min(principal, debt)
        before = (cash + ocf - a["capex_monthly"] * (1 + o.capex_change * ramp) - principal
                  - (o.one_off_cost if t == 1 else 0.0))
        draws = min(max(0.0, a["min_cash_buffer"] - before), a["revolver_cap"])
        cash = before + draws
        debt = max(0.0, debt - principal + draws)
        worst = max(worst, abs(cash - month.cash) / max(1.0, abs(cash)))
    return worst


def summary(result: StressTestResult) -> dict[str, Any]:
    base, stressed = result.baseline.summary, result.stressed.summary
    return {
        "baseline_final_cash": base.final_cash,
        "stressed_final_cash": stressed.final_cash,
        "stressed_min_cash": stressed.min_cash,
        "baseline_min_dscr": base.min_dscr,
        "stressed_min_dscr": stressed.min_dscr,
        "stressed_lowest_ebitda": stressed.lowest_ebitda,
        "revolver_draws": stressed.total_draws,
        "funding_gap_months": len(stressed.funding_gap_months),
        "breaches": [b.rule for b in result.breaches if b.status == "breached"],
    }


def run_matrix() -> tuple[list[dict[str, Any]], dict[str, str]]:
    rows, digests = [], {}
    for seed in SEEDS:
        dataset = company(seed)
        original = dataset.model_dump(mode="json")
        for label, changes in SCENARIOS.items():
            validated = scenario(label, changes)
            first = run_stress(dataset, validated)
            second = run_stress(dataset, validated)
            digests[f"{seed} {label}"] = digest(first)
            invariants = [*first.baseline.invariants, *first.stressed.invariants]
            rows.append({
                "seed": seed, "scenario": label, "changes": changes, **summary(first),
                "reproduced": digest(first) == digest(second),
                "input_unchanged": dataset.model_dump(mode="json") == original,
                "invariants_hold": all(i.holds for i in invariants),
                "independent_cash_gap": recompute_cash(dataset, first, validated),
                "normal_equals_baseline": (first.baseline.months == first.stressed.months)
                if not changes else None,
                "versions": [first.registry_version, first.twin_version, first.stress_version,
                             first.scenario_version],
                "result_hash": first.result_hash,
            })
    return rows, digests


def attempt(action: Any) -> str:
    try:
        return f"accepted: {action()}"
    except AppError as exc:
        return f"rejected: {exc.code} - {exc.message}"
    except (ValueError, TypeError) as exc:
        return f"rejected: {type(exc).__name__} - {str(exc).splitlines()[0]}"


def boundaries() -> dict[str, str]:
    dataset = company(1002)
    long = company(1002, periods=36)

    def stress(data: CompanyDataset, changes: dict[str, Any] | None = None,
               horizon: int = 12) -> str:
        result = run_stress(data, scenario("case", changes or {}, horizon))
        s = result.stressed.summary
        return (f"{len(result.stressed.months)} months, final cash {s.final_cash:,.0f}, "
                f"funding-gap months {len(s.funding_gap_months)}")

    def with_periods(periods: list[Any]) -> CompanyDataset:
        return long.model_copy(update={"periods": periods})

    def latest(**changes: Any) -> CompanyDataset:
        periods = list(dataset.periods)
        periods[-1] = periods[-1].model_copy(update=changes)
        return dataset.model_copy(update={"periods": periods})

    quarters = to_frequency(list(long.periods), "quarterly")[0]
    years = to_frequency(list(long.periods), "annual")[0]
    mixed = list(dataset.periods)
    mixed[-3] = mixed[-3].model_copy(update={"frequency": Frequency.QUARTERLY})
    gapped = list(dataset.periods)
    del gapped[-4]
    blank = list(dataset.periods)
    blank[-5] = blank[-5].model_copy(update={"revenue": None})
    bare = dataset.model_copy(update={"periods": [
        p.model_copy(update={"da": None, "capex": None, "tax": None, "debt_schedule": None,
                             "receivables": None, "inventory": None, "payables": None})
        for p in dataset.periods]})

    cases = {
        "exactly 12 months": lambda: stress(with_periods(list(dataset.periods)[-12:])),
        "11 months": lambda: stress(with_periods(list(dataset.periods)[-11:])),
        "12 quarters": lambda: stress(with_periods(quarters)),
        "annual periods": lambda: stress(with_periods(years * 4)),
        "one quarter among months": lambda: stress(with_periods(mixed)),
        "a month missing in the last 12": lambda: stress(with_periods(gapped)),
        "revenue blank in one month": lambda: stress(with_periods(blank)),
        "total debt missing in latest month": lambda: stress(latest(total_debt=None)),
        "cash missing in latest month": lambda: stress(latest(cash=None)),
        "negative opening cash": lambda: stress(latest(cash=-1_000_000.0)),
        "zero debt": lambda: stress(latest(total_debt=0.0, debt_schedule=None)),
        "no D&A, capex, tax, schedule or working capital": lambda: stress(bare),
        "revenue -50% (limit)": lambda: stress(dataset, {"revenue_change_pct": -50}),
        "revenue -60% (within 1.25x, clamped)": lambda: stress(
            dataset, {"revenue_change_pct": -60}),
        "revenue -70% (beyond 1.25x)": lambda: stress(dataset, {"revenue_change_pct": -70}),
        "one-off cost far above cash": lambda: stress(dataset, {"one_off_cost": 1e12}),
        "negative one-off cost": lambda: stress(dataset, {"one_off_cost": -1}),
        "not-a-number shock": lambda: stress(dataset, {"revenue_change_pct": float("nan")}),
        "unknown parameter": lambda: stress(dataset, {"surprise_pct": 5}),
        "horizon 36": lambda: stress(dataset, horizon=36),
        "horizon 37": lambda: stress(dataset, horizon=37),
        "horizon 0": lambda: stress(dataset, horizon=0),
    }
    return {name: attempt(action) for name, action in cases.items()}


def fallbacks() -> list[str]:
    result = run_stress(company(1002), scenario("normal", {}))
    return list(result.baseline.diagnostics.fallbacks_used)


def money(value: float | None) -> str:
    return "n/a" if value is None else f"{value:,.0f}"


def ratio(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.2f}"


def report(rows: list[dict[str, Any]], edges: dict[str, str], used: list[str],
           across: bool) -> str:
    out = [
        "# Stage 4 baseline simulation reports",
        "",
        "**All companies are SYNTHETIC** (generator seeds 1001–1005, 24 monthly periods). These are",
        "software baselines, not forecasts and not validation against any real company. Amounts are",
        "in each synthetic company's currency; horizon 12 months. Made by",
        "`docs/research/stage4_baseline_simulations.py`; full figures in `baseline-simulations.json`.",
        "",
        f"- Versions on every result: registry {rows[0]['versions'][0]}, twin {rows[0]['versions'][1]}, "
        f"stress {rows[0]['versions'][2]}, scenario {rows[0]['versions'][3]}.",
        f"- Runs: {len(rows)}; repeated in the same process with identical output: "
        f"{sum(r['reproduced'] for r in rows)}; identical in a second process with another hash seed: "
        f"{'all' if across else 'NOT ALL'}.",
        f"- Company input unchanged after the run: {sum(r['input_unchanged'] for r in rows)}/{len(rows)}.",
        f"- All twin invariants held: {sum(r['invariants_hold'] for r in rows)}/{len(rows)}.",
        f"- Largest relative gap between the twin's cash and a second implementation of the "
        f"equations: {max(r['independent_cash_gap'] for r in rows):.2e}.",
        f"- Assumption fallbacks used on company 1002: {', '.join(used) or 'none'}.",
        "",
    ]
    for label in SCENARIOS:
        changes = SCENARIOS[label] or "no changes"
        out += [f"## {label}", "", f"Changes: `{changes}`", "",
                "| Company | Final cash: baseline | Final cash: stressed | Lowest cash | Lowest DSCR: "
                "baseline → stressed | Revolver draws | Funding-gap months | Breaches |",
                "|---|---|---|---|---|---|---|---|"]
        for r in (x for x in rows if x["scenario"] == label):
            out.append(
                f"| {r['seed']} | {money(r['baseline_final_cash'])} | "
                f"{money(r['stressed_final_cash'])} | {money(r['stressed_min_cash'])} | "
                f"{ratio(r['baseline_min_dscr'])} → {ratio(r['stressed_min_dscr'])} | "
                f"{money(r['revolver_draws'])} | {r['funding_gap_months']} | "
                f"{', '.join(r['breaches']) or 'none'} |"
            )
        out.append("")
    out += ["## Boundary and invalid input (synthetic company 1002)", "",
            "| Case | Outcome |", "|---|---|"]
    out += [f"| {name} | {outcome} |".replace("\n", " ") for name, outcome in edges.items()]
    return "\n".join(out) + "\n"


def main(argv: list[str]) -> None:
    if argv[0] == "--digests":
        print(json.dumps(run_matrix()[1]))
        return
    out = Path(argv[0])
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} is not empty; nothing overwritten")
    out.mkdir(parents=True, exist_ok=True)
    rows, digests = run_matrix()
    other = subprocess.run(
        [sys.executable, "-B", __file__, "--digests"], capture_output=True, text=True, check=True,
        env={**os.environ, "PYTHONHASHSEED": "12345"}, cwd=ROOT,
    )
    across = json.loads(other.stdout.strip().splitlines()[-1]) == digests
    edges, used = boundaries(), fallbacks()
    assert all(math.isfinite(r["independent_cash_gap"]) for r in rows)
    (out / "baseline-simulations.json").write_text(
        json.dumps({"synthetic": True, "identical_across_processes": across,
                    "fallbacks_used_1002": used, "runs": rows, "boundaries": edges}, indent=1) + "\n",
        encoding="utf-8", newline="\n")
    (out / "baseline-simulations.md").write_text(
        report(rows, edges, used, across), encoding="utf-8", newline="\n")
    print(f"written to {out}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1:])
