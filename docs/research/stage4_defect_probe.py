r"""Reproduce the two Stage 4 high-severity defects on SYNTHETIC data, with any engine tree.

    python -B -P docs/research/stage4_defect_probe.py ENGINE_ROOT OUTPUT.json

ENGINE_ROOT is a folder containing ``backend`` (the working tree, or an extracted snapshot).
Reads no settings or database and refuses to overwrite its output.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any

if len(sys.argv) != 3:
    raise SystemExit(__doc__)
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))

from backend.data_engine.contracts import SyntheticCompanyConfig  # noqa: E402
from backend.data_engine.ingest.synthetic import generate_company  # noqa: E402
from backend.data_engine.normalize.periods import to_frequency  # noqa: E402
from backend.risk_engine.engine import QuantitativeRiskEngine  # noqa: E402

WATCH = (
    "cash_runway_months", "fx_exposure_score", "commodity_exposure_score", "single_source_flags",
    "rate_sensitivity", "debt_to_equity", "debt_to_ebitda", "dscr", "quick_ratio",
)


def company(periods: int = 36, seed: int = 1002) -> dict[str, Any]:
    made = generate_company(SyntheticCompanyConfig(seed=seed, periods=periods))
    return made.model_dump(mode="json")


def run(data: dict[str, Any]) -> dict[str, Any]:
    report = QuantitativeRiskEngine().evaluate_company(data)
    found = {m.metric_id: m for m in report.metrics}
    return {
        "version": report.registry_version,
        "composite": report.composite.score,
        "category": str(report.composite.severity),
        "dimensions": {k: d.score for k, d in sorted(report.composite.dimensions.items())},
        "metrics": {
            k: {"value": found[k].value, "score": found[k].score, "status": str(found[k].status)}
            for k in WATCH
        },
    }


def with_ocf(values: list[float | None], cash: float | None = 3e6) -> dict[str, Any]:
    data = company(max(12, min(36, len(values))))
    data["periods"] = data["periods"][-len(values):]
    for period, ocf in zip(data["periods"], values, strict=True):
        period["ocf"], period["cash"] = ocf, cash
    return data


def blanked(**changes: Any) -> dict[str, Any]:
    data = company(24)
    for period in data["periods"]:
        period.update(changes)
    return data


def cases() -> dict[str, dict[str, Any]]:
    burning = with_ocf([1e6] * 30 + [-2e6] * 6)
    quarters = company(36)
    grouped, _ = to_frequency(
        list(generate_company(SyntheticCompanyConfig(seed=1002, periods=36)).periods), "quarterly"
    )
    quarters["periods"] = [p.model_dump(mode="json") for p in grouped]
    for index, period in enumerate(quarters["periods"]):
        period["ocf"], period["cash"] = (3e6 if index < 10 else -6e6), 3e6
    return {
        "runway: 30 good months then 6 burning": burning,
        "runway: 10 good quarters then 2 burning": quarters,
        "runway: steady burn": with_ocf([-5e5] * 24),
        "runway: early burn, recent cash positive": with_ocf([-2e6] * 24 + [1e6] * 12),
        "runway: operating cash flow never entered": with_ocf([None] * 24),
        "runway: latest month blank": with_ocf([1e6] * 23 + [None]),
        "runway: only 5 months of history": with_ocf([-5e5] * 5),
        "runway: exactly zero cash flow": with_ocf([0.0] * 24),
        "runway: no cash left and burning": with_ocf([-5e5] * 24, cash=0.0),
        "inputs: complete": company(24),
        "inputs: no FX, commodity or supplier data": blanked(
            fx_exposure=None, commodity_exposure=None, suppliers=None),
        "inputs: zero FX exposure stated": blanked(
            fx_exposure={"import_cost_share": 0.0, "foreign_revenue_share": 0.0}),
        "inputs: no debt figures": blanked(total_debt=None, st_debt=None, lt_debt=None),
        "inputs: only long-term debt": blanked(total_debt=None, st_debt=None),
        "inputs: zero debt stated": blanked(total_debt=0.0, st_debt=0.0, lt_debt=0.0),
        "inputs: no interest or short-term debt": blanked(interest_expense=None, st_debt=None),
        "inputs: no short-term debt": blanked(st_debt=None),
        "inputs: no inventory": blanked(inventory=None),
        "inputs: zero inventory stated": blanked(inventory=0.0),
        "inputs: operating loss, debt figures missing": blanked(
            ebitda=-1e6, st_debt=None, total_debt=None, lt_debt=None),
    }


def main() -> None:
    out = Path(sys.argv[2])
    if out.exists():
        raise SystemExit(f"{out} exists; not overwritten")
    result = {name: run(copy.deepcopy(data)) for name, data in cases().items()}
    for seed in (1001, 1002, 1003, 1004, 1005):
        result[f"reference {seed}"] = run(company(24, seed))
    out.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(result)} cases written")


if __name__ == "__main__":
    main()
