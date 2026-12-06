"""Stage 3 M4: Isolation Forest against the rolling rule, as the frozen protocol sets out.

Protocol: ``docs/05_ml_engine/m4-anomaly-evaluation-protocol.md``. Without ``--run`` this only
prints the plan and the provenance; it generates no data and runs no detector.

    python -m scripts.evaluate_anomaly_methods          # show the plan
    python -m scripts.evaluate_anomaly_methods --run    # run once (needs the owner's approval)

Uses no database, network or language model. Section numbers below refer to the protocol.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import sklearn

from backend.agents.nodes.orchestration import (
    EXPECTED_ANOMALY_RATE,
    MIN_ML_COMPLETE_ROWS,
    _impute_undefined_leverage,
)
from backend.data_engine.contracts import (
    AnomalyInjection,
    AnomalyType,
    CompanySize,
    HealthStatus,
    Sector,
    SyntheticCompanyConfig,
)
from backend.data_engine.ingest.synthetic import _anomaly_active, generate_company
from backend.ml_engine.baseline import rolling_rule_baseline
from backend.ml_engine.evaluate import _pr_auc, _prf_at_flags
from backend.ml_engine.features import build_feature_frame
from backend.ml_engine.models import fit_isolation_forest, threshold_from_expected_rate

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs" / "05_ml_engine"
PROTOCOL = DOCS / "m4-anomaly-evaluation-protocol.md"
PROTOCOL_SHA256 = "af778026f82eaca9cff8b89b2acfcbc793eb928acdbcdd0d936262077881b23c"
RESULTS_NAME = "m4-results.json"
REPORT_NAME = "m4-evaluation-report.md"
HASHED_FILES = (
    "backend/ml_engine/baseline.py",
    "backend/ml_engine/models.py",
    "backend/ml_engine/features.py",
    "backend/data_engine/ingest/synthetic.py",
    "scripts/evaluate_anomaly_methods.py",
    # Beyond the protocol's list: the script also calls code in these two.
    "backend/ml_engine/evaluate.py",
    "backend/agents/nodes/orchestration.py",
)

# --- section 4: series --------------------------------------------------------------------

FIRST_SEED = 20001
REPLICATES = 10
SECTORS = (Sector.MANUFACTURING, Sector.RETAIL, Sector.SERVICES_SAAS)
HEALTH = (HealthStatus.HEALTHY, HealthStatus.STABLE, HealthStatus.STRESSED)
SCENARIOS: dict[str, tuple[AnomalyType, float] | None] = {
    "clean": None,
    "margin_mild": (AnomalyType.MARGIN_COLLAPSE, 0.2),
    "margin_strong": (AnomalyType.MARGIN_COLLAPSE, 0.5),
    "receivable_mild": (AnomalyType.RECEIVABLE_SPIKE, 0.4),
    "receivable_strong": (AnomalyType.RECEIVABLE_SPIKE, 0.8),
    "cost_mild": (AnomalyType.COST_EXPLOSION, 0.2),
    "cost_strong": (AnomalyType.COST_EXPLOSION, 0.5),
}
DURATION = 3
LENGTHS = (36, 24)  # the first is the primary analysis
PRIMARY_LENGTH = LENGTHS[0]
START_MODULUS = {36: 18, 24: 7}

# --- sections 5 to 8 ----------------------------------------------------------------------

FIRST_MEASURED_MONTH = 9
AFTER_MONTHS = 2
RESAMPLES = 10_000
BOOTSTRAP_SEED = 42
METHODS = ("isolation_forest", "rule")
INJECTED_MEASURES = (
    "precision",
    "recall",
    "f1",
    "fpr",
    "pr_auc",
    "event_detected",
    "delay_months",
    "false_flags_after_share",
)
CLEAN_MEASURES = ("flagged_share", "any_flag")
VERDICTS = ("Isolation Forest better", "Rule better", "No clear winner")
WITHHELD = "Withheld: at least one series failed and its cause is not yet recorded"


@dataclass(frozen=True)
class Company:
    seed: int  # also the company ID
    sector: Sector
    health: HealthStatus


@dataclass
class SeriesOutput:
    """Both methods' output for one generated series, by period position."""

    eligible: list[int]
    labels: list[bool]  # every period
    flags: dict[str, dict[int, bool]]
    scores: dict[str, dict[int, float]]
    removed: int  # month 9 onwards without a complete row
    removed_labelled: int


class UnmeasurableSeries(Exception):
    """A series with no eligible period, or no eligible injected month (section 5)."""


def company_plan(first_seed: int = FIRST_SEED, replicates: int = REPLICATES) -> list[Company]:
    cells = [(s, h) for s in SECTORS for h in HEALTH for _ in range(replicates)]
    return [Company(first_seed + i, sector, health) for i, (sector, health) in enumerate(cells)]


def start_month(seed: int, length: int) -> int:
    return 13 + seed % START_MODULUS[length]


def injection_for(scenario: str, seed: int, length: int) -> AnomalyInjection | None:
    spec = SCENARIOS[scenario]
    if spec is None:
        return None
    return AnomalyInjection(
        type=spec[0],
        start_month=start_month(seed, length),
        duration_months=DURATION,
        magnitude=spec[1],
    )


def series_periods(company: Company, scenario: str, length: int) -> list[Any]:
    injection = injection_for(scenario, company.seed, length)
    config = SyntheticCompanyConfig(
        sector=company.sector,
        size=CompanySize.MEDIUM,
        health=company.health,
        periods=length,
        inject_anomalies=[] if injection is None else [injection],
        seed=company.seed,
    )
    return list(generate_company(config).periods)


def eligible_positions(frame: pd.DataFrame) -> list[int]:
    """Month 9 or later (month 1 is position 0) with all features present."""
    complete = frame.notna().all(axis=1)
    return [i for i in range(FIRST_MEASURED_MONTH - 1, len(frame)) if bool(complete.iloc[i])]


def run_methods(periods: list[Any], injection: AnomalyInjection | None) -> SeriesOutput:
    """Both unchanged methods on one series (sections 3 and 5)."""
    frame, _ = _impute_undefined_leverage(build_feature_frame(periods), periods)
    eligible = eligible_positions(frame)
    labels = [
        injection is not None and _anomaly_active(injection, i + 1) for i in range(len(frame))
    ]
    complete = [i for i in range(len(frame)) if bool(frame.iloc[i].notna().all())]
    if len(complete) < MIN_ML_COMPLETE_ROWS:
        raise UnmeasurableSeries("the application would skip this series: too few complete rows")
    if not eligible:
        raise UnmeasurableSeries("no eligible period")
    if injection is not None and not any(labels[i] for i in eligible):
        raise UnmeasurableSeries("no injected month is eligible")

    fitted = fit_isolation_forest(frame)
    decisions = fitted.decision_values(frame.dropna().reset_index(drop=True))
    threshold = threshold_from_expected_rate(fitted.train_decision, EXPECTED_ANOMALY_RATE)
    model = {i: -d for i, d in zip(complete, decisions, strict=True)}
    rule = rolling_rule_baseline(frame)

    removed = [i for i in range(FIRST_MEASURED_MONTH - 1, len(frame)) if i not in set(eligible)]
    return SeriesOutput(
        eligible=eligible,
        labels=labels,
        flags={
            "isolation_forest": {i: model[i] >= threshold for i in eligible},
            "rule": {i: rule.flags[i] for i in eligible},
        },
        scores={
            "isolation_forest": {i: model[i] for i in eligible},
            "rule": {i: rule.scores[i] for i in eligible},
        },
        removed=len(removed),
        removed_labelled=sum(1 for i in removed if labels[i]),
    )


def measure(
    output: SeriesOutput, method: str, injection: AnomalyInjection | None
) -> dict[str, float | None]:
    """The section 6 measures of one method on one series. ``None`` means not defined."""
    eligible = output.eligible
    flags = [output.flags[method][i] for i in eligible]
    if injection is None:
        return {
            "flagged_share": sum(flags) / len(flags),
            "any_flag": float(any(flags)),
        }
    labels = [output.labels[i] for i in eligible]
    at_flag = _prf_at_flags(flags, labels)
    start = injection.start_month - 1  # position of the first injected month
    end = start + injection.duration_months
    inside = [i for i, f in zip(eligible, flags, strict=True) if f and output.labels[i]]
    false = [i for i, f in zip(eligible, flags, strict=True) if f and not output.labels[i]]
    after = [i for i in false if end <= i < end + AFTER_MONTHS]
    return {
        "precision": at_flag["precision"],
        "recall": at_flag["recall"],
        "f1": at_flag["f1"],
        "fpr": at_flag["fpr"],
        "pr_auc": _pr_auc([output.scores[method][i] for i in eligible], labels),
        "event_detected": float(bool(inside)),
        "delay_months": float(inside[0] - start) if inside else None,
        "false_flags_after_share": len(after) / len(false) if false else None,
    }


def evaluate_series(company: Company, scenario: str, length: int) -> dict[str, Any]:
    record: dict[str, Any] = {
        "company_id": company.seed,
        "sector": company.sector.value,
        "health": company.health.value,
        "scenario": scenario,
        "length": length,
    }
    try:
        injection = injection_for(scenario, company.seed, length)
        output = run_methods(series_periods(company, scenario, length), injection)
        record.update(
            eligible_periods=len(output.eligible),
            labelled_share=sum(output.labels[i] for i in output.eligible) / len(output.eligible),
            removed_periods=output.removed,
            removed_labelled=output.removed_labelled,
            methods={m: measure(output, m, injection) for m in METHODS},
        )
    except Exception as exc:  # noqa: BLE001 - reported, never dropped (section 5)
        record["error"] = f"{type(exc).__name__}: {exc}"
    return record


# --- aggregation, uncertainty and verdict -------------------------------------------------


def _mean(values: Sequence[float | None]) -> tuple[float | None, int]:
    defined = [v for v in values if v is not None]
    return (float(np.mean(defined)) if defined else None), len(defined)


def summarise(records: list[dict[str, Any]], measures: Sequence[str]) -> dict[str, Any]:
    """Equal weight per series; errored series are left to the error list.

    A measure that is not defined for a series (``None``, e.g. 0 false flags out of 0) is left
    out of that method's average, not counted as 0, and the number left out is reported.
    """
    ok = [r for r in records if "error" not in r]
    out: dict[str, Any] = {"series": len(ok), "labelled_share": _mean(
        [r["labelled_share"] for r in ok])[0]}
    for name in measures:
        out[name] = {}
        for method in METHODS:
            value, count = _mean([r["methods"][method][name] for r in ok])
            out[name][method] = {"mean": value, "series": count, "undefined": len(ok) - count}
    return out


def bootstrap_differences(
    records: list[dict[str, Any]],
    measures: Sequence[str],
    *,
    resamples: int = RESAMPLES,
    seed: int = BOOTSTRAP_SEED,
) -> dict[str, dict[str, float | None]]:
    """Isolation Forest minus rule, resampling companies with all their series (section 7)."""
    ok = [r for r in records if "error" not in r]
    ids = sorted({r["company_id"] for r in ok})
    position = {company: i for i, company in enumerate(ids)}
    out: dict[str, dict[str, float | None]] = {}
    if not ids:
        return out
    draws = np.random.default_rng(seed).integers(0, len(ids), size=(resamples, len(ids)))
    for name in measures:
        totals = {m: np.zeros(len(ids)) for m in METHODS}
        counts = {m: np.zeros(len(ids)) for m in METHODS}
        for record in ok:
            for method in METHODS:
                value = record["methods"][method][name]
                if value is not None:
                    totals[method][position[record["company_id"]]] += value
                    counts[method][position[record["company_id"]]] += 1
        if any(counts[m].sum() == 0 for m in METHODS):
            out[name] = {"difference": None, "low": None, "high": None}
            continue
        point = {m: totals[m].sum() / counts[m].sum() for m in METHODS}
        with np.errstate(invalid="ignore", divide="ignore"):
            sampled = {
                m: totals[m][draws].sum(axis=1) / counts[m][draws].sum(axis=1) for m in METHODS
            }
        difference = sampled["isolation_forest"] - sampled["rule"]
        low, high = np.nanpercentile(difference, [2.5, 97.5])
        out[name] = {
            "difference": float(point["isolation_forest"] - point["rule"]),
            "low": float(low),
            "high": float(high),
        }
    return out


def verdict(
    f1: dict[str, Any], pr_auc: dict[str, Any], model_clean: float, rule_clean: float
) -> str:
    """Section 8, fixed before any result was seen."""
    if f1["low"] > 0 and pr_auc["low"] > 0 and model_clean <= rule_clean:
        return VERDICTS[0]
    if f1["high"] < 0 and pr_auc["high"] < 0 and rule_clean <= model_clean:
        return VERDICTS[1]
    return VERDICTS[2]


def analyse(records: list[dict[str, Any]], *, resamples: int = RESAMPLES) -> dict[str, Any]:
    """Everything the report shows, for one series length."""
    injected = [r for r in records if r["scenario"] != "clean"]
    clean = [r for r in records if r["scenario"] == "clean"]
    breakdowns: dict[str, Any] = {}
    for key in ("scenario", "sector", "health"):
        breakdowns[key] = {}
        for value in sorted({str(r[key]) for r in records}):
            subset = [r for r in records if str(r[key]) == value]
            hurt = [r for r in subset if r["scenario"] != "clean"]
            fine = [r for r in subset if r["scenario"] == "clean"]
            breakdowns[key][value] = {
                **({"injected": summarise(hurt, INJECTED_MEASURES)} if hurt else {}),
                **({"clean": summarise(fine, CLEAN_MEASURES)} if fine else {}),
            }
    errors = [
        {k: r[k] for k in ("company_id", "scenario", "length", "error")}
        for r in records
        if "error" in r
    ]
    return {
        "series": len(records),
        "errors": errors,
        "removed_periods": sum(r.get("removed_periods", 0) for r in records),
        "removed_labelled": sum(r.get("removed_labelled", 0) for r in records),
        "injected": summarise(injected, INJECTED_MEASURES),
        "clean": summarise(clean, CLEAN_MEASURES),
        "differences": {
            "injected": bootstrap_differences(injected, INJECTED_MEASURES, resamples=resamples),
            "clean": bootstrap_differences(clean, CLEAN_MEASURES, resamples=resamples),
        },
        "breakdowns": breakdowns,
    }


def primary_verdict(analyses: dict[str, dict[str, Any]]) -> str:
    """The primary length decides; a failed series of either length withholds it (section 5)."""
    if any(analysis["errors"] for analysis in analyses.values()):
        return WITHHELD
    analysis = next(iter(analyses.values()))  # the primary length comes first
    differences = analysis["differences"]["injected"]
    shares = analysis["clean"]["flagged_share"]
    return verdict(
        differences["f1"],
        differences["pr_auc"],
        shares["isolation_forest"]["mean"],
        shares["rule"]["mean"],
    )


# --- provenance, report and run -----------------------------------------------------------


def lf_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _git(*args: str) -> str:
    try:
        done = subprocess.run(
            ["git", "--no-optional-locks", *args], cwd=ROOT, capture_output=True, text=True
        )
    except OSError:
        return "unavailable"
    return done.stdout.strip() if done.returncode == 0 else "unavailable"


def provenance() -> dict[str, Any]:
    changed = _git("status", "--porcelain", "--", *HASHED_FILES)
    return {
        "commit": _git("rev-parse", "HEAD"),
        "hashed_files_uncommitted": changed.splitlines() if changed else [],
        "protocol_sha256": lf_sha256(PROTOCOL),
        "file_sha256": {name: lf_sha256(ROOT / name) for name in HASHED_FILES},
        "versions": {
            "python": platform.python_version(),
            "numpy": np.__version__,
            "pandas": pd.__version__,
            "scikit-learn": sklearn.__version__,
        },
    }


def _number(value: float | None) -> str:
    return "not defined" if value is None else f"{value:.3f}"


def _table(summary: dict[str, Any], measures: Sequence[str], diffs: dict[str, Any] | None) -> str:
    head = "| Measure | Isolation Forest | Rule |"
    head += " Difference (95% interval) |\n|---|---|---|---|" if diffs else "\n|---|---|---|"
    rows = [head]
    for name in measures:
        cells = [name]
        for method in METHODS:
            entry = summary[name][method]
            left_out = f"; {entry['undefined']} not defined" if entry["undefined"] else ""
            cells.append(f"{_number(entry['mean'])} (n={entry['series']}{left_out})")
        if diffs:
            d = diffs.get(name, {})
            cells.append(
                f"{_number(d.get('difference'))} "
                f"[{_number(d.get('low'))}, {_number(d.get('high'))}]"
            )
        rows.append("| " + " | ".join(cells) + " |")
    return "\n".join(rows)


def render_report(results: dict[str, Any]) -> str:
    source = results["provenance"]
    lines = [
        "# Stage 3 M4: anomaly-method evaluation report",
        "",
        "Synthetic data only. This says nothing about real-world detection, and an anomaly is not "
        "financial distress.",
        "",
        f"- Protocol: SHA-256 `{source['protocol_sha256']}`.",
        f"- Code commit: `{source['commit']}`.",
        "- Hashed files with uncommitted changes: "
        + (", ".join(source["hashed_files_uncommitted"]) or "none")
        + ".",
        "- Versions: " + ", ".join(f"{k} {v}" for k, v in source["versions"].items()) + ".",
        "- Clarifications and deviations are recorded in "
        "[m4-protocol-freeze-record.md](m4-protocol-freeze-record.md).",
        "",
        f"## Verdict ({PRIMARY_LENGTH} months, six injected scenarios pooled)",
        "",
        f"**{results['verdict']}.**",
        "",
        "No verdict changes the application. Isolation Forest stays the main detector, labelled "
        "experimental and off by default, until the owner decides otherwise.",
    ]
    for length, analysis in results["lengths"].items():
        role = "primary" if int(length) == PRIMARY_LENGTH else "secondary"
        lines += [
            "",
            f"## {length} months ({role})",
            "",
            f"{analysis['series']} series, {len(analysis['errors'])} failed. Periods removed from "
            f"month 9 onwards for an incomplete row: {analysis['removed_periods']}, of which "
            f"labelled: {analysis['removed_labelled']}.",
            "",
        ]
        lines += [f"- Failed: company {e['company_id']}, {e['scenario']}: {e['error']}"
                  for e in analysis["errors"]]
        lines += [
            f"### Injected series (share of labelled periods: "
            f"{_number(analysis['injected']['labelled_share'])})",
            "",
            _table(analysis["injected"], INJECTED_MEASURES, analysis["differences"]["injected"]),
            "",
            "### Clean series",
            "",
            _table(analysis["clean"], CLEAN_MEASURES, analysis["differences"]["clean"]),
        ]
        for key, values in analysis["breakdowns"].items():
            lines += ["", f"### By {key} (descriptive only)"]
            for value, parts in values.items():
                if "injected" in parts:
                    lines += [
                        "",
                        f"**{value}, injected** (labelled share "
                        f"{_number(parts['injected']['labelled_share'])})",
                        "",
                        _table(parts["injected"], INJECTED_MEASURES, None),
                    ]
                if "clean" in parts:
                    lines += ["", f"**{value}, clean**", "",
                              _table(parts["clean"], CLEAN_MEASURES, None)]
    lines += [
        "",
        "## Limitations",
        "",
        "- The anomalies are simple step changes made by this project's own generator.",
        "- Three anomaly types, one at a time, one length of 3 months.",
        "- No real company data, so no claim about real-world detection.",
        "- Isolation Forest is fitted on the whole series and so sees later periods; the rule uses "
        "earlier periods only.",
        "- Isolation Forest flags about one sixth of the periods it is fitted on by design.",
        "- The rule's PR-AUC ranks by the largest absolute Z-score and does not fully represent "
        "flags raised by the IQR test alone.",
        "- Tied ranking scores are ordered by period, earliest first.",
        "- delay_months and false_flags_after_share are averaged only over the series where each "
        "is defined, so the two methods' averages, and their difference, can cover different "
        "series.",
        "",
    ]
    return "\n".join(lines)


def run(
    out_dir: Path = DOCS,
    *,
    companies: list[Company] | None = None,
    lengths: Sequence[int] = LENGTHS,
    resamples: int = RESAMPLES,
) -> dict[str, Any]:
    """Run once and write both outputs. Refuses to replace earlier results (section 10)."""
    results_path, report_path = out_dir / RESULTS_NAME, out_dir / REPORT_NAME
    if results_path.exists() or report_path.exists():
        raise SystemExit("results already exist; a rerun must be reported beside them")
    source = provenance()
    if source["protocol_sha256"] != PROTOCOL_SHA256:
        raise SystemExit("the protocol does not match its frozen fingerprint")
    plan = company_plan() if companies is None else companies
    series = [
        evaluate_series(company, scenario, length)
        for length in lengths
        for company in plan
        for scenario in SCENARIOS
    ]
    analyses = {
        str(length): analyse([r for r in series if r["length"] == length], resamples=resamples)
        for length in lengths
    }
    results = {
        "provenance": source,
        "companies": [asdict(c) for c in plan],
        "verdict": primary_verdict(analyses),
        "lengths": analyses,
        "series": series,
    }
    results_path.write_text(json.dumps(results, indent=1) + "\n", encoding="utf-8", newline="\n")
    report_path.write_text(render_report(results), encoding="utf-8", newline="\n")
    return results


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="run the frozen evaluation once")
    if not parser.parse_args(argv).run:
        plan = company_plan()
        print(
            f"Plan: {len(plan)} companies (seeds {plan[0].seed}-{plan[-1].seed}), "
            f"{len(SCENARIOS)} scenarios, lengths {list(LENGTHS)}. Nothing was run."
        )
        print(json.dumps(provenance(), indent=1))
        return
    print("Verdict:", run()["verdict"])


if __name__ == "__main__":
    main()
