r"""How the twin's runway averaging compares with a six-month window. SYNTHETIC companies only.

    .venv\Scripts\python.exe -B docs\research\stage4_twin_runway_probe.py OUTPUT.json

``all_history``: what twin 1.0.0 does, mean operating cash flow of all earlier simulated months
(the month itself only while fewer than two earlier months exist). ``six_months``: mean of the
latest six simulated months including the month itself (fewer at the start of a run). Cash is
lowered on purpose in some cases, because the generated companies hold too much for runway to bind.
Changes nothing and refuses to overwrite its output.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.data_engine.contracts import CompanyDataset, SyntheticCompanyConfig  # noqa: E402
from backend.data_engine.ingest.synthetic import generate_company  # noqa: E402
from backend.simulation import scenarios as sc  # noqa: E402
from backend.simulation.twin import simulate  # noqa: E402

LIMIT = 6.0  # the stress breach threshold in months
SCENARIOS: dict[str, dict[str, float]] = {
    "no change": {},
    "recession": {"revenue_change_pct": -15, "ar_days_change": 10},
    "costs": {"cogs_change_pct": 12, "opex_change_pct": 8},
    "costs, 12-month ramp": {"cogs_change_pct": 30, "opex_change_pct": 20, "ramp_months": 12},
    "receivables": {"ar_days_change": 45, "revenue_change_pct": -10},
    "severe": {"revenue_change_pct": -50, "cogs_change_pct": 50, "opex_change_pct": 50},
}


def company(seed: int, cash_share: float) -> CompanyDataset:
    made = generate_company(SyntheticCompanyConfig(seed=seed, periods=24))
    data = CompanyDataset.model_validate(made.model_dump(mode="json"))
    last = data.periods[-1]
    assert last.cash is not None
    periods = [*data.periods[:-1], last.model_copy(update={"cash": last.cash * cash_share})]
    return data.model_copy(update={"periods": periods})


def window_runway(months: list[Any], index: int) -> float | None:
    flows = [m.ocf for m in months[max(0, index - 5) : index + 1]]
    mean = sum(flows) / len(flows)
    return None if mean >= 0 else months[index].cash / -mean


def main(target: str) -> None:
    out = Path(target)
    if out.exists():
        raise SystemExit(f"{out} exists; not overwritten")
    rows = []
    for seed in (1001, 1002, 1003, 1004, 1005):
        for share in (1.0, 0.25, 0.08):
            data = company(seed, share)
            for name, changes in SCENARIOS.items():
                for horizon in (12, 36):
                    checked = sc.validate_params(
                        {"name": name, "horizon_months": horizon, **changes},
                        origin=sc.ScenarioOrigin.FORM,
                    )
                    months = simulate(
                        data, horizon_months=horizon, overrides=sc.to_overrides(checked)
                    ).months
                    old = [
                        m.period_index
                        for m in months
                        if m.cash_runway_months.value is not None
                        and m.cash_runway_months.value < LIMIT
                    ]
                    new = [
                        m.period_index
                        for i, m in enumerate(months)
                        if (value := window_runway(months, i)) is not None and value < LIMIT
                    ]
                    rows.append(
                        {"seed": seed, "cash_share": share, "scenario": name, "horizon": horizon,
                         "all_history": old, "six_months": new}
                    )
    summary = {
        "runs": len(rows),
        "same_breach_months": sum(r["all_history"] == r["six_months"] for r in rows),
        "breach_only_with_six_months": sum(
            bool(r["six_months"]) and not r["all_history"] for r in rows),
        "breach_only_with_all_history": sum(
            bool(r["all_history"]) and not r["six_months"] for r in rows),
        "first_breach_later_with_all_history": sum(
            bool(r["all_history"] and r["six_months"])
            and r["all_history"][0] > r["six_months"][0] for r in rows),
        "first_breach_earlier_with_all_history": sum(
            bool(r["all_history"] and r["six_months"])
            and r["all_history"][0] < r["six_months"][0] for r in rows),
    }
    out.write_text(
        json.dumps({"synthetic": True, "summary": summary, "runs": rows}) + "\n",
        encoding="utf-8", newline="\n",
    )
    print(json.dumps(summary, indent=1))
    shown = [r for r in rows if bool(r["all_history"]) != bool(r["six_months"])]
    for r in shown[:12]:
        print(r["seed"], r["cash_share"], r["scenario"], r["horizon"],
              "all", r["all_history"][:6], "six", r["six_months"][:6])


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
