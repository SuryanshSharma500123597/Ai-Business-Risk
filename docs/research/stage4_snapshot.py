r"""Record what the engine produces for fixed synthetic cases, for before/after comparison.

    .venv\Scripts\python.exe -B docs\research\stage4_snapshot.py OUTPUT.json

Reads no application settings or database. Refuses to overwrite its output.
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.data_engine.contracts import (  # noqa: E402
    CompanyDataset,
    PeriodFinancials,
    SyntheticCompanyConfig,
)
from backend.data_engine.ingest.synthetic import generate_company  # noqa: E402
from backend.data_engine.normalize.periods import to_frequency  # noqa: E402
from backend.ml_engine.features import build_feature_frame  # noqa: E402
from backend.risk_engine.engine import QuantitativeRiskEngine  # noqa: E402
from backend.simulation.assumptions import missing_twin_inputs  # noqa: E402

SEEDS = (1001, 1002, 1003, 1004, 1005)


def generated(seed: int, **options: Any) -> CompanyDataset:
    made = generate_company(SyntheticCompanyConfig(seed=seed, **options))
    return CompanyDataset.model_validate(made.model_dump(mode="json"))


def with_periods(base: CompanyDataset, periods: list[PeriodFinancials]) -> CompanyDataset:
    return base.model_copy(update={"periods": periods})


def cases() -> dict[str, CompanyDataset]:
    out: dict[str, CompanyDataset] = {}
    for seed in SEEDS:
        out[f"reference {seed} monthly 24"] = generated(seed, periods=24)
        long = generated(seed, periods=36)
        out[f"{seed} monthly 36"] = long
        for frequency in ("quarterly", "annual"):
            aggregated, _ = to_frequency(list(long.periods), frequency)
            out[f"{seed} {frequency} from 36 months"] = with_periods(long, aggregated)
    base = generated(1002, periods=24)
    months = list(base.periods)
    out["1002 only 8 months"] = with_periods(base, months[-8:])
    out["1002 only 11 months"] = with_periods(base, months[-11:])
    out["1002 exactly 12 months"] = with_periods(base, months[-12:])
    out["1002 month missing inside last 12"] = with_periods(base, months[:-4] + months[-3:])
    out["1002 revenue blank in one of last 12"] = with_periods(
        base, months[:-3] + [months[-3].model_copy(update={"revenue": None})] + months[-2:])
    out["1002 annual 10 years generated"] = generated(1002, periods=10, frequency="annual")
    for label, step, count in (("monthly", 1, 12), ("quarterly", 3, 4), ("annual", 12, 3)):
        burning = []
        for index in range(count):
            end = date(2025 - (count - 1 - index) * step // 12,
                       12 - ((count - 1 - index) * step) % 12, 28)
            first = date(end.year if end.month >= step else end.year - 1,
                         (end.month - step) % 12 + 1, 1)
            burning.append(PeriodFinancials(
                period_start=first, period_end=end, frequency=label, source="manual",
                cash=1200.0, ocf=-100.0 * step, revenue=500.0 * step, total_assets=5000.0,
                receivables=900.0, total_liabilities=2000.0, equity=3000.0,
            ))
        out[f"burning cash {label}"] = with_periods(base, burning)
    return out


def result(engine: QuantitativeRiskEngine, dataset: CompanyDataset) -> dict[str, Any]:
    report = engine.evaluate_company(dataset)
    composite = report.composite
    return {
        "registry_version": report.registry_version,
        "composite": composite.score,
        "category": None if composite.severity is None else composite.severity.value,
        "dimensions": {
            name: {"score": d.score, "available": d.available_count, "total": d.total_count}
            for name, d in sorted(composite.dimensions.items())
        },
        "metrics": {
            m.metric_id: {"value": m.value, "score": m.score, "status": str(m.status)}
            for m in report.metrics
        },
        "twin": missing_twin_inputs(dataset) or "accepted",
    }


def main(target: str) -> None:
    out = Path(target)
    if out.exists():
        raise SystemExit(f"{out} exists; not overwritten")
    engine = QuantitativeRiskEngine()
    document: dict[str, Any] = {"cases": {n: result(engine, d) for n, d in cases().items()}}
    document["anomaly_feature_fingerprints"] = {
        str(seed): hashlib.sha256(
            build_feature_frame(generated(seed, periods=24).periods)
            .round(12).to_csv(index=False).encode()).hexdigest()
        for seed in SEEDS
    }
    out.write_text(json.dumps(document, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(document['cases'])} cases written to {out}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
