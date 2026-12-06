"""Absent inputs never produce a favourable score (risk-engine.md §1b, registry 3.0.0).

Some calculators read an absent amount as zero or "none", which scores as low risk. This layer sits
between those calculators and the engine: where a result rests on an amount that was never
entered, it is replaced by ``missing_input`` with the reason. The calculators are not changed (the
digital twin and anomaly features use them). An explicitly entered zero is data and is kept.
"""

from __future__ import annotations

from typing import Any

from backend.risk_engine.contracts import MetricResult, MetricStatus
from backend.risk_engine.period_basis import PERIODS_PER_YEAR, Period, frequency_of

_NEEDS_WHOLE_DEBT = ("debt_to_equity", "debt_to_ebitda", "rate_sensitivity")


def with_derived_debt(metric_id: str, periods: list[Period]) -> list[Period]:
    """Give rate sensitivity the total of the two debt parts when no total was entered."""
    latest = periods[-1]
    short, long = latest.get("st_debt"), latest.get("lt_debt")
    if metric_id != "rate_sensitivity" or latest.get("total_debt") is not None:
        return periods
    if short is None or long is None:
        return periods
    return [*periods[:-1], {**latest, "total_debt": short + long}]


def _interest_never_entered(periods: list[Period]) -> bool:
    count = PERIODS_PER_YEAR.get(frequency_of(periods[-1]), 1)
    return all(period.get("interest_expense") is None for period in periods[-count:])


def _reason(metric_id: str, periods: list[Period], result: MetricResult) -> str:
    latest = periods[-1]

    def absent(name: str) -> bool:
        return latest.get(name) is None

    if metric_id == "fx_exposure_score" and not latest.get("fx_exposure"):
        return "no foreign-currency exposure was entered"
    if metric_id == "commodity_exposure_score" and not latest.get("commodity_exposure"):
        return "no commodity exposure was entered"
    if metric_id == "single_source_flags" and not latest.get("suppliers"):
        return "no supplier shares were entered"
    if metric_id == "quick_ratio" and absent("inventory"):
        # a surplus score for zero liabilities does not depend on inventory
        return "" if result.status is MetricStatus.FLAGGED else "inventory was not entered"
    parts_missing = absent("st_debt") or absent("lt_debt")
    if metric_id in _NEEDS_WHOLE_DEBT and absent("total_debt") and parts_missing:
        if result.status is MetricStatus.FLAGGED:
            return ""  # zero or negative equity or EBITDA is scored as worst whatever the debt
        return "total debt was not entered and cannot be built from both of its parts"
    if metric_id == "dscr":
        missing = [
            label
            for label, gone in (
                ("interest expense", _interest_never_entered(periods)),
                ("short-term debt", absent("st_debt")),
            )
            if gone
        ]
        # earnings that do not cover even the known part stay a bad result
        if missing and not (result.value is not None and result.value <= 0):
            return f"{' and '.join(missing)} not entered"
    return ""


def checked(metric_id: str, periods: list[Period], result: MetricResult) -> MetricResult:
    """``result``, or ``missing_input`` when it rests on an amount that was never entered."""
    if result.status not in (MetricStatus.VALID, MetricStatus.FLAGGED):
        return result
    reason = _reason(metric_id, periods, result)
    if not reason:
        return result
    inputs: dict[str, Any] = {
        key: value for key, value in result.inputs_used.items() if key == "period_basis"
    }
    return result.model_copy(
        update={
            "value": None,
            "forced_score": None,
            "status": MetricStatus.MISSING_INPUT,
            "message": reason,
            "inputs_used": inputs,
        }
    )
