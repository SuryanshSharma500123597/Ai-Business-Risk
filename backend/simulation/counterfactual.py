"""What-if comparisons and a small minimum-change search over the frozen digital twin.

Both run ``twin.simulate`` twice or more on the same dataset (no change = baseline) and read the
twin's own KPIs and the frozen breach rules. No equation, threshold or score is added or altered,
and the dataset is never modified. Results are hypothetical: they follow from the twin's
assumptions, not from evidence that a company can make a change or that it would cause the effect.

The composite risk score is not recalculated. The twin projects no balance sheet, so there is
nothing to score without inventing values (the same limit as ``stress.run_stress``).

The search is exhaustive over a short fixed list of step sizes per change, ordered by fewest
changes and then by the smallest total share of the permitted ranges. The first combination that
meets the goal is reported. It is the smallest *within that grid and that ordering* only: it is
not a mathematical optimum, and it says nothing about what each change would cost.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from typing import Any

from backend.core.errors import AppError, ErrorCode
from backend.data_engine.contracts import CompanyDataset
from backend.simulation import scenarios as sc
from backend.simulation.contracts import SimulationRunResult
from backend.simulation.stress import (
    Breach,
    compare_kpis,
    detect_breaches,
    resolve_min_cash_buffer,
)
from backend.simulation.twin import simulate


@dataclass(frozen=True)
class Lever:
    field: str  # a frozen scenario field (simulation.md §3)
    label: str
    unit: str
    #: values the search tries, from no change to the bound
    steps: tuple[float, ...]
    meaning: str

    @property
    def minimum(self) -> float:
        return min(self.steps)

    @property
    def maximum(self) -> float:
        return max(self.steps)


#: The only changes offered. All are improvements, within the frozen scenario bounds.
LEVERS: tuple[Lever, ...] = (
    Lever(
        "revenue_change_pct",
        "Extra revenue growth",
        "% per month",
        (0.0, 0.5, 1.0, 1.5, 2.0),
        "Added to revenue every month, so it compounds over the horizon.",
    ),
    Lever(
        "cogs_change_pct",
        "Cost of goods sold",
        "%",
        (0.0, -2.0, -4.0, -6.0, -8.0, -10.0),
        "Lowers each month's cost of goods sold by this share.",
    ),
    Lever(
        "opex_change_pct",
        "Operating expenses",
        "%",
        (0.0, -3.0, -6.0, -9.0, -12.0, -15.0),
        "Lowers each month's operating expenses by this share.",
    ),
    Lever(
        "ar_days_change",
        "Collection period",
        "days",
        (0.0, -3.0, -6.0, -9.0, -12.0, -15.0),
        "Collects customer invoices this many days sooner.",
    ),
)
LEVERS_BY_FIELD: dict[str, Lever] = {lever.field: lever for lever in LEVERS}

#: Targets the search can aim for: summary field of a run -> label. Higher is better for all.
TARGET_METRICS: dict[str, str] = {
    "min_cash": "Lowest cash balance",
    "final_cash": "Cash at the end of the horizon",
    "final_ebitda": "EBITDA in the last month",
    "min_dscr": "Lowest debt service coverage ratio",
    "min_interest_coverage": "Lowest interest coverage",
}

MIN_HORIZON = 6
MAX_HORIZON = 36
DEFAULT_HORIZON = 12
DEFAULT_RAMP = 3

SIMULATED_NOTE = (
    "Simulated, not observed or forecast: the digital twin's assumptions with the changes below. "
    "It does not show that the changes are achievable or that they would cause these results."
)
SCORE_NOTE = (
    "The composite risk score is not recalculated: the simulation projects no balance sheet. "
    "Compare the indicators and warning rules instead."
)
METHOD_NOTE = (
    "Every combination of the listed step sizes was tried in order: fewest changes first, then "
    "the smallest total share of the permitted ranges. The result is the first that met the goal. "
    "It is not a proven optimum and ignores what each change would cost."
)


def _check_timing(horizon: int, ramp: int) -> None:
    if not MIN_HORIZON <= horizon <= MAX_HORIZON:
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            f"horizon_months must be between {MIN_HORIZON} and {MAX_HORIZON}",
        )
    if not 0 <= ramp <= horizon:
        raise AppError(ErrorCode.VALIDATION_ERROR, "ramp_months must be between 0 and the horizon")


def check_changes(changes: dict[str, float]) -> dict[str, float]:
    """The non-zero changes, refusing unknown fields and values outside the permitted range."""
    unknown = sorted(set(changes) - set(LEVERS_BY_FIELD))
    if unknown:
        raise AppError(ErrorCode.VALIDATION_ERROR, f"unsupported change(s): {', '.join(unknown)}")
    for name, value in changes.items():
        lever = LEVERS_BY_FIELD[name]
        if not lever.minimum <= value <= lever.maximum:  # also rejects NaN
            raise AppError(
                ErrorCode.VALIDATION_ERROR,
                f"{lever.label} must be between {lever.minimum:g} and {lever.maximum:g}",
            )
    kept = {k: float(changes[k]) for k in LEVERS_BY_FIELD if changes.get(k)}
    return kept


def _run(
    dataset: CompanyDataset, changes: dict[str, float], horizon: int, ramp: int
) -> SimulationRunResult:
    overrides = None
    if changes:
        validated = sc.validate_params(
            {"name": "what-if", "horizon_months": horizon, "ramp_months": ramp, **changes},
            origin=sc.ScenarioOrigin.FORM,
        )
        overrides = sc.to_overrides(validated)
    result = simulate(dataset, horizon_months=horizon, overrides=overrides)
    if not result.invariants_hold:
        raise AppError(ErrorCode.INTERNAL_ERROR, "twin invariants failed; comparison refused")
    return result


def _breached(breaches: list[Breach]) -> list[str]:
    return [b.rule for b in breaches if b.status == "breached"]


def _summary(run: SimulationRunResult) -> dict[str, float | None]:
    return {name: getattr(run.summary, name) for name in TARGET_METRICS}


def _change_rows(changes: dict[str, float]) -> list[dict[str, Any]]:
    return [
        {
            "field": name,
            "label": LEVERS_BY_FIELD[name].label,
            "unit": LEVERS_BY_FIELD[name].unit,
            "value": value,
        }
        for name, value in changes.items()
    ]


def options(dataset: CompanyDataset, horizon: int = DEFAULT_HORIZON) -> dict[str, Any]:
    """What can be changed, and where the unchanged (baseline) run stands."""
    _check_timing(horizon, min(DEFAULT_RAMP, horizon))
    baseline = _run(dataset, {}, horizon, min(DEFAULT_RAMP, horizon))
    breaches = detect_breaches(baseline, buffer=resolve_min_cash_buffer(baseline))
    return {
        "levers": [
            {
                "field": lever.field,
                "label": lever.label,
                "unit": lever.unit,
                "minimum": lever.minimum,
                "maximum": lever.maximum,
                "meaning": lever.meaning,
            }
            for lever in LEVERS
        ],
        "targets": [{"metric": k, "label": v} for k, v in TARGET_METRICS.items()],
        "horizon_months": horizon,
        "min_horizon_months": MIN_HORIZON,
        "max_horizon_months": MAX_HORIZON,
        "default_ramp_months": DEFAULT_RAMP,
        "currency": str(baseline.currency),
        "baseline_breaches": _breached(breaches),
        "baseline_summary": _summary(baseline),
    }


def compare(
    dataset: CompanyDataset,
    changes: dict[str, float],
    horizon: int = DEFAULT_HORIZON,
    ramp: int = DEFAULT_RAMP,
) -> dict[str, Any]:
    """Baseline against one hypothetical run."""
    _check_timing(horizon, ramp)
    applied = check_changes(changes)
    if not applied:
        raise AppError(ErrorCode.VALIDATION_ERROR, "enter at least one change to compare")
    baseline = _run(dataset, {}, horizon, ramp)
    simulated = _run(dataset, applied, horizon, ramp)
    buffer = resolve_min_cash_buffer(simulated)
    before = detect_breaches(baseline, buffer=buffer)
    after = {b.rule: b for b in detect_breaches(simulated, buffer=buffer)}
    currency = str(baseline.currency)
    return {
        "label": SIMULATED_NOTE,
        "score_note": SCORE_NOTE,
        "horizon_months": horizon,
        "ramp_months": ramp,
        "currency": currency,
        "changes": _change_rows(applied),
        "indicators": [
            {
                "metric": impact.metric,
                "scope": impact.scope,
                "unit": impact.unit,
                "baseline": impact.baseline,
                "simulated": impact.stressed,
                "difference": impact.delta_absolute,
            }
            for impact in compare_kpis(baseline, simulated, currency=currency)
        ],
        "warnings": [
            {
                "rule": b.rule,
                "threshold": b.threshold,
                "baseline_status": b.status,
                "simulated_status": after[b.rule].status,
                "baseline_months": len(b.periods),
                "simulated_months": len(after[b.rule].periods),
            }
            for b in before
        ],
    }


@dataclass(frozen=True)
class Goal:
    """``clear_breaches``: the listed rules (default: all breached) stop being breached.
    ``target``: ``metric`` reaches at least ``value``."""

    type: str
    rules: tuple[str, ...] = ()
    metric: str = ""
    value: float = 0.0


def _candidates(fields: list[str]) -> list[dict[str, float]]:
    """Every non-empty combination of step sizes, smallest intervention first."""
    levers = [lever for lever in LEVERS if lever.field in fields]
    ranked: list[tuple[int, float, tuple[int, ...], dict[str, float]]] = []
    for picks in itertools.product(*(range(len(lever.steps)) for lever in levers)):
        changes = {
            lever.field: lever.steps[i] for lever, i in zip(levers, picks, strict=True) if i
        }
        if not changes:
            continue
        effort = sum(i / (len(lever.steps) - 1) for lever, i in zip(levers, picks, strict=True))
        ranked.append((len(changes), round(effort, 9), picks, changes))
    ranked.sort(key=lambda item: item[:3])
    return [item[3] for item in ranked]


def minimum_intervention(
    dataset: CompanyDataset,
    goal: Goal,
    fields: list[str] | None = None,
    horizon: int = DEFAULT_HORIZON,
    ramp: int = DEFAULT_RAMP,
) -> dict[str, Any]:
    """The smallest searched set of changes that meets ``goal``, or why there is none."""
    _check_timing(horizon, ramp)
    chosen = list(LEVERS_BY_FIELD) if fields is None else list(dict.fromkeys(fields))
    if not chosen or set(chosen) - set(LEVERS_BY_FIELD):
        raise AppError(ErrorCode.VALIDATION_ERROR, "choose one or more of the permitted changes")
    baseline = _run(dataset, {}, horizon, ramp)
    buffer = resolve_min_cash_buffer(baseline)
    initially = _breached(detect_breaches(baseline, buffer=buffer))

    if goal.type == "clear_breaches":
        rules = tuple(goal.rules) or tuple(initially)
        known = {
            b.rule
            for b in detect_breaches(baseline, buffer=buffer)
            if b.status != "unevaluable"
        }
        if set(rules) - known:
            raise AppError(ErrorCode.VALIDATION_ERROR, "unknown or unevaluable warning rule")
        description = (
            f"No month breaches: {', '.join(rules)}" if rules else "No warning rule is breached"
        )

        def unmet(run: SimulationRunResult) -> list[str]:
            now = _breached(detect_breaches(run, buffer=buffer))
            return [rule for rule in rules if rule in now]

    elif goal.type == "target":
        if goal.metric not in TARGET_METRICS:
            raise AppError(ErrorCode.VALIDATION_ERROR, "unsupported target indicator")
        description = f"{TARGET_METRICS[goal.metric]} of at least {goal.value:g}"

        def unmet(run: SimulationRunResult) -> list[str]:
            reached = getattr(run.summary, goal.metric)
            return [] if reached is not None and reached >= goal.value else [goal.metric]

    else:
        raise AppError(ErrorCode.VALIDATION_ERROR, "unsupported goal type")

    result: dict[str, Any] = {
        "goal": description,
        "method_note": METHOD_NOTE,
        "label": SIMULATED_NOTE,
        "changes": [],
        "tried": 0,
        "unmet_at_maximum": [],
        "comparison": None,
    }
    if not unmet(baseline):
        return {
            **result,
            "status": "already_met",
            "explanation": "The unchanged simulation already meets this goal; no change is needed.",
        }

    for tried, changes in enumerate(_candidates(chosen), start=1):
        if unmet(_run(dataset, changes, horizon, ramp)):
            continue
        parts = ", ".join(
            f"{LEVERS_BY_FIELD[k].label.lower()} {v:+g} {LEVERS_BY_FIELD[k].unit}"
            for k, v in changes.items()
        )
        count = len(changes)
        fewer = (
            "No single smaller step of one change did."
            if count == 1
            else f"No combination of fewer than {count} changes in the search did."
        )
        return {
            **result,
            "status": "found",
            "tried": tried,
            "changes": _change_rows(changes),
            "explanation": f"Meets the goal with {parts}. {fewer}",
            "comparison": compare(dataset, changes, horizon, ramp),
        }

    largest = {
        f: max(LEVERS_BY_FIELD[f].steps, key=abs) for f in LEVERS_BY_FIELD if f in chosen
    }
    return {
        **result,
        "status": "not_feasible",
        "tried": len(_candidates(chosen)),
        "unmet_at_maximum": unmet(_run(dataset, largest, horizon, ramp)),
        "explanation": (
            "No combination of the permitted changes within their ranges meets this goal. "
            f"Changes phase in over {ramp} month(s), so a breach in the first months may not be "
            "removable."
        ),
    }
