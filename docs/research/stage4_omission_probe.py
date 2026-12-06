r"""What happens to the composite when an input is left out. SYNTHETIC companies only.

    .venv\Scripts\python.exe -B docs\research\stage4_omission_probe.py OUTPUT.json

For each of 90 generated companies (30 seeds, three sectors) one input group is blanked in every
period and the composite and category are compared with the complete company. ``range`` is what the
composite could be if each indicator that stopped being scored had any score from 0 to 100.
Changes nothing and refuses to overwrite its output.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.data_engine.contracts import SyntheticCompanyConfig  # noqa: E402
from backend.data_engine.ingest.synthetic import generate_company  # noqa: E402
from backend.risk_engine.contracts import get_severity_label  # noqa: E402
from backend.risk_engine.engine import QuantitativeRiskEngine  # noqa: E402

OMISSIONS: dict[str, tuple[str, ...]] = {
    "inventory": ("inventory",),
    "receivables": ("receivables",),
    "payables": ("payables",),
    "short-term debt": ("st_debt",),
    "all debt figures": ("total_debt", "st_debt", "lt_debt"),
    "interest expense": ("interest_expense",),
    "operating cash flow": ("ocf",),
    "FX, commodity, suppliers": ("fx_exposure", "commodity_exposure", "suppliers"),
    "EBITDA": ("ebitda",),
    "net income": ("net_income",),
}


def scores(report: Any) -> dict[str, dict[str, float | None]]:
    return {
        name: {m.metric_id: m.score for m in dim.metrics}
        for name, dim in report.composite.dimensions.items()
    }


def bound(full: Any, partial: Any, filler: float) -> float:
    """Composite with every indicator lost by the omission set to ``filler``."""
    have, had = scores(partial), scores(full)
    means = []
    for name, metrics in had.items():
        values = [
            have[name][key] if have[name][key] is not None else filler
            for key, value in metrics.items()
            if value is not None or have[name][key] is not None
        ]
        if values:
            means.append(sum(values) / len(values))
    return sum(means) / len(means)


def main(target: str) -> None:
    out = Path(target)
    if out.exists():
        raise SystemExit(f"{out} exists; not overwritten")
    engine = QuantitativeRiskEngine()
    result: dict[str, Any] = {}
    example: dict[str, Any] = {}
    companies = []
    for seed in range(1001, 1031):
        for sector in ("manufacturing", "retail", "services_saas"):
            made = generate_company(SyntheticCompanyConfig(seed=seed, periods=24, sector=sector))
            companies.append((seed, sector, made.model_dump(mode="json")))
    for label, fields in OMISSIONS.items():
        rows = []
        for seed, sector, data in companies:
            full = engine.evaluate_company(data)
            blank = {**data, "periods": [{**p, **dict.fromkeys(fields)} for p in data["periods"]]}
            partial = engine.evaluate_company(blank)
            a, b = full.composite.score, partial.composite.score
            rows.append((b - a, str(full.composite.severity), str(partial.composite.severity),
                         bound(full, partial, 0.0), bound(full, partial, 100.0), a))
            if label == "inventory" and seed == 1002 and sector == "manufacturing":
                before, after = scores(full), scores(partial)
                example = {
                    "composite": [a, b],
                    "dimensions": {n: [full.composite.dimensions[n].score,
                                       partial.composite.dimensions[n].score] for n in before},
                    "indicators_no_longer_scored": {
                        key: value for n, m in before.items() for key, value in m.items()
                        if value is not None and after[n][key] is None
                    },
                }
        order = ["Low", "Moderate", "High", "Critical"]
        result[label] = {
            "companies": len(rows),
            "composite_lower": sum(r[0] < -1e-9 for r in rows),
            "composite_higher": sum(r[0] > 1e-9 for r in rows),
            "category_lower": sum(order.index(r[2]) < order.index(r[1]) for r in rows),
            "category_higher": sum(order.index(r[2]) > order.index(r[1]) for r in rows),
            "largest_fall": min(r[0] for r in rows),
            "largest_rise": max(r[0] for r in rows),
            "complete_score_inside_range": sum(r[3] - 1e-9 <= r[5] <= r[4] + 1e-9 for r in rows),
            "mean_range_width": sum(r[4] - r[3] for r in rows) / len(rows),
            "category_not_determined_by_range": sum(
                get_severity_label(r[3]) != get_severity_label(r[4]) for r in rows),
        }
    out.write_text(
        json.dumps({"synthetic": True, "omissions": result, "inventory_example": example}, indent=1)
        + "\n", encoding="utf-8", newline="\n",
    )
    print(json.dumps(example, indent=1))
    for label, row in result.items():
        print(label, {k: (round(v, 2) if isinstance(v, float) else v) for k, v in row.items()})


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
