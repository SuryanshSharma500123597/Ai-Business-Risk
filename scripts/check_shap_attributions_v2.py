"""Second check of the SHAP attributions, on new synthetic companies.

Rules are fixed in ``docs/05_ml_engine/shap-check-2-protocol.md``. The reference estimator, limits
and per-series check are the first check's, imported unchanged. Run once with
``python -m scripts.check_shap_attributions_v2 --run``. No database, network or language model.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from typing import Any

from backend.agents.nodes.orchestration import (
    MIN_ML_COMPLETE_ROWS,
    _impute_undefined_leverage,
)
from backend.data_engine.contracts import CompanyDataset, SyntheticCompanyConfig
from backend.data_engine.ingest.synthetic import generate_company
from backend.ml_engine.features import build_feature_frame
from scripts import check_shap_attributions as first

PROTOCOL = first.ROOT / "docs" / "05_ml_engine" / "shap-check-2-protocol.md"
RESULTS = first.ROOT / "docs" / "05_ml_engine" / "shap-check-2-results.json"
SEEDS = tuple(range(50001, 50010))
MIN_MONTHS = 40
SKIPPED = "anomaly detection was skipped"
HASHED = (
    "docs/05_ml_engine/shap-check-2-protocol.md",
    "scripts/check_shap_attributions_v2.py",
    *(p for p in first.HASHED if p != "docs/05_ml_engine/shap-check-protocol.md"),
)


def cases() -> list[tuple[int, str, SyntheticCompanyConfig]]:
    """The first check's design with the new seeds."""
    renamed = dict(zip(first.SEEDS, SEEDS, strict=True))
    return [
        (renamed[seed], variant, config.model_copy(update={"seed": renamed[seed]}))
        for seed, variant, config in first.cases()
    ]


def complete_rows(config: SyntheticCompanyConfig) -> int:
    """Feature rows the application could score for this series."""
    dataset = CompanyDataset.model_validate(generate_company(config).model_dump(mode="json"))
    periods = dataset.periods
    frame, _ = _impute_undefined_leverage(build_feature_frame(periods), periods)
    return len(frame.dropna())


def verdict(months: list[dict[str, Any]], errors: list[str]) -> str:
    passed = len(months) >= MIN_MONTHS and all(m["passed"] for m in months) and not errors
    return "PASS" if passed else "FAIL"


def run() -> dict[str, Any]:
    provenance = first._provenance()
    provenance["file_sha256"] = {
        p: hashlib.sha256((first.ROOT / p).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for p in HASHED
    }
    provenance.pop("hashed_files_uncommitted")
    months: list[dict[str, Any]] = []
    errors: list[str] = []
    skipped: list[str] = []
    for seed, variant, config in cases():
        try:
            found = first.check_series(seed, variant, config)
        except Exception as exc:  # noqa: BLE001 - reported below
            if str(exc) == SKIPPED and (rows := complete_rows(config)) < MIN_ML_COMPLETE_ROWS:
                skipped.append(f"{seed} {variant}: {rows} complete rows")
            else:
                errors.append(f"{seed} {variant}: {type(exc).__name__}: {exc}")
            continue
        months.extend(found)
        print(f"{seed} {variant}: {sum(m['passed'] for m in found)} of {len(found)} months pass")
    summary = {
        "series": len(cases()),
        "series_skipped_by_design": skipped,
        "months": len(months),
        "minimum_months": MIN_MONTHS,
        "months_passed": sum(m["passed"] for m in months),
        "failed_top3": sum(not m["top3_in_reference_top5"] for m in months),
        "failed_signs": sum(not m["top5_signs_match"] for m in months),
        "failed_difference": sum(
            m["max_difference_share"] > first.MAX_DIFFERENCE_SHARE for m in months
        ),
        "largest_difference_share": max((m["max_difference_share"] for m in months), default=None),
        "largest_reference_error_share": max(
            (m["reference_max_error_share"] for m in months), default=None
        ),
        "errors": errors,
        "verdict": verdict(months, errors),
    }
    return {"provenance": provenance, "summary": summary, "months": months}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="run the check and write the results")
    if not parser.parse_args().run:
        raise SystemExit(f"nothing run: pass --run (see {PROTOCOL.name})")
    if RESULTS.exists():
        raise SystemExit(f"{RESULTS.name} exists: the check is not rerun over its results")
    document = run()
    RESULTS.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(document["summary"], indent=2))


if __name__ == "__main__":
    main()
