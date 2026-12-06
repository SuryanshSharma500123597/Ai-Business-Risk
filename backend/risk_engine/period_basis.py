"""Period basis of the period-sensitive indicators (risk-engine.md §1a, registry 2.0.0).

A processing layer between a company's periods and the calculators in ``metrics``. The calculators
are not changed: this module only prepares what they are given.

* Monthly and quarterly flow amounts are summed over the latest twelve months, which must be
  consecutive and complete. Balance-sheet amounts stay as the latest closing figure.
* Annual flow amounts are already a year and are used as they are.
* Where history is not enough the indicator is ``insufficient_history`` with the reason. Nothing is
  scaled up, filled in or counted as zero.

A period with no stated frequency (not possible for a stored company) is passed through unchanged.
"""

from __future__ import annotations

import math
from datetime import date
from typing import Any

from backend.risk_engine.contracts import MetricResult, MetricStatus
from backend.risk_engine.metrics import (
    calc_altman_z,
    calc_cash_runway_months,
    calc_ccc,
    calc_debt_to_ebitda,
    calc_dio,
    calc_dpo,
    calc_dscr,
    calc_dso,
    calc_rate_sensitivity,
    calc_receivable_trend,
    calc_revenue_volatility,
    calc_roa,
    calc_roe,
)

Period = dict[str, Any]

PERIODS_PER_YEAR = {"monthly": 12, "quarterly": 4, "annual": 1}
#: Accepted length of one period in days (the manual-input limits, data.md §3).
DURATION_DAYS = {"monthly": (24, 37), "quarterly": (80, 100), "annual": (330, 400)}
#: Days that may separate one period's end from the next one's start.
MAX_GAP_DAYS = 5
#: Days a twelve-month window must cover.
YEAR_DAYS = (350, 380)
#: risk-engine.md §4 ``revenue_volatility``: needs at least this many periods.
MIN_VOLATILITY_PERIODS = 24
#: risk-engine.md §5 ``receivable_trend``: a twelve-month slope on at least this many periods.
MIN_TREND_PERIODS = 8
TREND_WINDOW_MONTHS = 12
#: risk-engine.md §1b ``cash_runway_months``: the latest periods the burn rate is averaged over.
RUNWAY_PERIODS = {"monthly": 6, "quarterly": 2, "annual": 1}

#: Flow amounts each single-period indicator reads. Everything else it reads is a balance.
FLOWS_USED: dict[str, tuple[str, ...]] = {
    "dso": ("revenue",),
    "dio": ("cogs",),
    "dpo": ("cogs",),
    "debt_to_ebitda": ("ebitda",),
    "roa": ("net_income",),
    "roe": ("net_income",),
    "rate_sensitivity": ("ebitda",),
    "dscr": ("ebitda", "interest_expense"),
    "altman_z_distance": ("net_income", "ebit", "revenue"),
}
_SINGLE = {
    "dso": calc_dso,
    "dio": calc_dio,
    "dpo": calc_dpo,
    "debt_to_ebitda": calc_debt_to_ebitda,
    "roa": calc_roa,
    "roe": calc_roe,
    "rate_sensitivity": calc_rate_sensitivity,
    "dscr": calc_dscr,
}
_LABELS = {
    "dso": ("Days Sales Outstanding (DSO)", "credit", "days"),
    "dio": ("Days Inventory Outstanding (DIO)", "operational", "days"),
    "dpo": ("Days Payables Outstanding (DPO)", "operational", "days"),
    "ccc": ("Cash Conversion Cycle (CCC)", "operational", "days"),
    "debt_to_ebitda": ("Debt to EBITDA Ratio", "financial_strength", "ratio"),
    "roa": ("Return on Assets (ROA)", "financial_strength", "percent"),
    "roe": ("Return on Equity (ROE)", "financial_strength", "percent"),
    "rate_sensitivity": ("Interest Rate Sensitivity", "market", "percent"),
    "dscr": ("Debt Service Coverage Ratio (DSCR)", "financial_strength", "ratio"),
    "altman_z_distance": ("Altman Z-Score", "credit", "score"),
    "receivable_trend": ("Receivable Trend (DSO Slope)", "credit", "days_per_year"),
    "revenue_volatility": ("Revenue Volatility", "market", "percent"),
    "cash_runway_months": ("Cash Runway (Months)", "liquidity", "months"),
}
PERIOD_SENSITIVE = frozenset(_LABELS)


def frequency_of(period: Period) -> str:
    return str(period.get("frequency") or "")


def _day(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def _length_ok(period: Period, frequency: str) -> bool:
    start, end = _day(period.get("period_start")), _day(period.get("period_end"))
    if end is None:
        return False
    if start is None:
        return True
    low, high = DURATION_DAYS[frequency]
    return low <= (end - start).days + 1 <= high


def _follows(earlier: Period, later: Period, frequency: str) -> bool:
    """Whether ``later`` is the very next period after ``earlier``."""
    if frequency_of(earlier) != frequency or not _length_ok(earlier, frequency):
        return False
    end, next_end = _day(earlier.get("period_end")), _day(later.get("period_end"))
    if end is None or next_end is None:
        return False
    low, high = DURATION_DAYS[frequency]
    if not low <= (next_end - end).days <= high:
        return False
    start = _day(later.get("period_start"))
    return start is None or 0 <= (start - end).days - 1 <= MAX_GAP_DAYS


def consecutive_run(periods: list[Period]) -> list[Period]:
    """The latest periods that follow one another without a gap or overlap, oldest first."""
    if not periods:
        return []
    frequency = frequency_of(periods[-1])
    if frequency not in DURATION_DAYS:
        return list(periods)
    if not _length_ok(periods[-1], frequency):
        return []
    first = len(periods) - 1
    while first > 0 and _follows(periods[first - 1], periods[first], frequency):
        first -= 1
    return periods[first:]


def year_window(periods: list[Period]) -> tuple[list[Period] | None, str]:
    """The periods making up the latest twelve months, or why there are none."""
    frequency = frequency_of(periods[-1])
    needed = PERIODS_PER_YEAR[frequency]
    run = consecutive_run(periods)
    if len(run) < needed:
        return None, (
            f"needs {needed} consecutive {frequency} periods (twelve months); "
            f"{len(run)} are available"
        )
    window = run[-needed:]
    start = _day(window[0].get("period_start"))
    end = _day(window[-1].get("period_end"))
    if start is not None and end is not None:
        if not YEAR_DAYS[0] <= (end - start).days + 1 <= YEAR_DAYS[1]:
            return None, f"the latest {needed} {frequency} periods do not cover twelve months"
    return window, ""


def annual_view(metric_id: str, periods: list[Period]) -> tuple[Period | None, str, str]:
    """``(period to calculate on, why not, basis)`` for a single-period indicator."""
    latest = periods[-1]
    frequency = frequency_of(latest)
    if frequency not in ("monthly", "quarterly"):
        return latest, "", "annual" if frequency == "annual" else "as_supplied"
    window, reason = year_window(periods)
    if window is None:
        return None, reason, "trailing_12_months"
    view = dict(latest)  # balances stay as the latest closing figures
    for flow in FLOWS_USED[metric_id]:
        values = [period.get(flow) for period in window]
        blank = sum(value is None for value in values)
        if blank == len(values):
            view[flow] = None  # never reported: the calculator's own missing-input rule
        elif blank:
            return (
                None,
                (f"{flow} is blank in {blank} of the latest {len(values)} {frequency} periods"),
                "trailing_12_months",
            )
        else:
            view[flow] = math.fsum(values)  # type: ignore[arg-type]
    return view, "", "trailing_12_months"


def _unavailable(metric_id: str, reason: str, basis: str) -> MetricResult:
    name, dimension, unit = _LABELS[metric_id]
    return MetricResult(
        metric_id=metric_id,
        name=name,
        dimension=dimension,
        unit=unit,
        status=MetricStatus.INSUFFICIENT_HISTORY,
        message=f"Not enough history: {reason}",
        inputs_used={"period_basis": basis},
    )


def _stamped(result: MetricResult, basis: str) -> MetricResult:
    result.inputs_used = {**result.inputs_used, "period_basis": basis}
    return result


def calculate_altman(
    periods: list[Period], profile: dict[str, Any], market_equity: float | None = None
) -> MetricResult:
    view, reason, basis = annual_view("altman_z_distance", periods)
    if view is None:
        return _unavailable("altman_z_distance", reason, basis)
    return _stamped(calc_altman_z(view, profile, market_equity), basis)


def _single(metric_id: str, periods: list[Period], profile: dict[str, Any]) -> MetricResult:
    if metric_id == "altman_z_distance":
        return calculate_altman(periods, profile)
    view, reason, basis = annual_view(metric_id, periods)
    if view is None:
        return _unavailable(metric_id, reason, basis)
    return _stamped(_SINGLE[metric_id](view), basis)


def _cash_conversion_cycle(periods: list[Period]) -> MetricResult:
    parts = [_single(metric_id, periods, {}) for metric_id in ("dso", "dio", "dpo")]
    basis = str(parts[0].inputs_used.get("period_basis", ""))
    short = [p for p in parts if p.status is MetricStatus.INSUFFICIENT_HISTORY]
    if short:
        reasons = (str(short[0].message)).removeprefix("Not enough history: ")
        return _unavailable("ccc", reasons, basis)
    dso, dio, dpo = (part.value for part in parts)
    return _stamped(calc_ccc(dso, dio, dpo), basis)


def _receivable_trend(periods: list[Period]) -> MetricResult:
    frequency = frequency_of(periods[-1])
    if frequency not in PERIODS_PER_YEAR:
        return _stamped(calc_receivable_trend(periods), "as_supplied")
    basis = "last_12_months"
    if frequency != "monthly":
        return _unavailable(
            "receivable_trend",
            f"needs {MIN_TREND_PERIODS} periods within {TREND_WINDOW_MONTHS} months; {frequency} "
            f"data has at most {PERIODS_PER_YEAR[frequency]}",
            basis,
        )
    usable: list[Period] = []
    for period in reversed(consecutive_run(periods)[-TREND_WINDOW_MONTHS:]):
        revenue = period.get("revenue")
        if period.get("receivables") is None or revenue is None or revenue <= 0:
            break
        # the calculator reads revenue as a year's amount; the step stays one month
        usable.insert(0, {**period, "revenue": revenue * PERIODS_PER_YEAR["monthly"]})
    if len(usable) < MIN_TREND_PERIODS:
        return _unavailable(
            "receivable_trend",
            f"needs {MIN_TREND_PERIODS} consecutive months with receivables and revenue in the "
            f"latest {TREND_WINDOW_MONTHS}; {len(usable)} are available",
            basis,
        )
    return _stamped(calc_receivable_trend(usable), basis)


def _revenue_volatility(periods: list[Period]) -> MetricResult:
    frequency = frequency_of(periods[-1])
    usable: list[Period] = []
    for period in reversed(consecutive_run(periods)):
        revenue = period.get("revenue")
        if revenue is None or revenue <= 0:
            break
        usable.insert(0, period)
    basis = f"{frequency or 'as_supplied'}_steps"
    if len(usable) < MIN_VOLATILITY_PERIODS:
        return _unavailable(
            "revenue_volatility",
            f"needs {MIN_VOLATILITY_PERIODS} consecutive periods with revenue; "
            f"{len(usable)} are available",
            basis,
        )
    result = calc_revenue_volatility(usable)
    # the calculator assumes monthly steps; restate for the actual number of steps in a year
    if result.value is not None and frequency in PERIODS_PER_YEAR:
        result.value *= math.sqrt(PERIODS_PER_YEAR[frequency] / PERIODS_PER_YEAR["monthly"])
    return _stamped(result, basis)


def _cash_runway(periods: list[Period]) -> MetricResult:
    latest = periods[-1]
    frequency = frequency_of(latest)
    if frequency not in RUNWAY_PERIODS:
        return _stamped(calc_cash_runway_months(latest, history=periods), "as_supplied")
    if latest.get("cash") is None:
        return _stamped(calc_cash_runway_months(latest), frequency)
    needed = RUNWAY_PERIODS[frequency]
    basis = f"latest_{needed}_{frequency}_periods"
    window = consecutive_run(periods)[-needed:]
    flows = [period.get("ocf") for period in window]
    entered = [value for value in flows if value is not None]
    if not entered:
        result = _unavailable(
            "cash_runway_months", "operating cash flow was not entered for any recent period", basis
        )
        result.status = MetricStatus.MISSING_INPUT
        result.message = "no operating cash flow was entered for the recent periods"
        return result
    if len(entered) < needed:
        return _unavailable(
            "cash_runway_months",
            f"needs operating cash flow for the latest {needed} consecutive {frequency} periods; "
            f"{len(entered)} are available",
            basis,
        )
    average = math.fsum(entered) / needed
    per = "annual" if frequency == "annual" else "monthly"
    if frequency == "quarterly":
        average /= 3.0  # restated as an amount per month
    # the calculator reads one operating cash flow figure when it is given no history
    return _stamped(calc_cash_runway_months({**latest, "ocf": average, "frequency": per}), basis)


def calculate(
    metric_id: str, periods: list[Period], profile: dict[str, Any] | None = None
) -> MetricResult:
    """The unscored result of a period-sensitive indicator. ``periods`` are oldest first."""
    if metric_id not in PERIOD_SENSITIVE:
        raise KeyError(f"{metric_id!r} is not a period-sensitive indicator")
    if metric_id == "ccc":
        return _cash_conversion_cycle(periods)
    if metric_id == "receivable_trend":
        return _receivable_trend(periods)
    if metric_id == "revenue_volatility":
        return _revenue_volatility(periods)
    if metric_id == "cash_runway_months":
        return _cash_runway(periods)
    return _single(metric_id, periods, profile or {})
