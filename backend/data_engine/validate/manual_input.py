"""Validation of manually supplied financial periods (the manual API path only).

Three outcomes per supplied period:

- invalid (``error``): the request is rejected and nothing is stored;
- suspicious (``warning``): stored as supplied, and disclosed for review;
- valid: no finding.

Values are never changed, rescaled or filled in. Messages name fields and rules, not values.
Synthetic generation and already stored data are not judged by these rules; accounting
identities and coverage stay in ``schema_checks`` / ``identities`` (frozen data.md §3).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from backend.data_engine.contracts import (
    COVERAGE_GATE_PCT,
    NUMERIC_CONCEPT_FIELDS,
    REQUIRED_CONCEPTS,
    Frequency,
    PeriodFinancials,
    QualityIssue,
)

#: Sources set by the system; a manual submission may not claim them.
RESERVED_SOURCES = frozenset({"synthetic", "edgar"})

#: Cannot be negative: revenue and balance-sheet amounts.
NON_NEGATIVE_FIELDS: tuple[str, ...] = (
    "revenue",
    "cash",
    "receivables",
    "inventory",
    "payables",
    "current_assets",
    "current_liabilities",
    "total_assets",
    "total_liabilities",
    "total_debt",
    "st_debt",
    "lt_debt",
)

#: Usually positive, but a negative value can be legitimate (rebates, net interest income,
#: reversals). Net income, equity, EBIT, EBITDA, gross profit, tax and cash flows are not listed:
#: negative values there are ordinary.
REVIEW_IF_NEGATIVE_FIELDS: tuple[str, ...] = ("cogs", "opex", "interest_expense", "da")

#: (part, whole): a part larger than its whole needs review.
PART_WHOLE: tuple[tuple[str, str], ...] = (
    ("current_assets", "total_assets"),
    ("current_liabilities", "total_liabilities"),
    ("total_debt", "total_liabilities"),
)

#: Inclusive day counts: (usual low, usual high, accepted low, accepted high).
DURATION_DAYS: dict[Frequency, tuple[int, int, int, int]] = {
    Frequency.MONTHLY: (28, 31, 24, 37),  # calendar months and 4/5-week periods
    Frequency.QUARTERLY: (89, 92, 80, 100),  # 13/14-week quarters are reviewed
    Frequency.ANNUAL: (364, 371, 330, 400),  # calendar and 52/53-week years
}

#: A change this large between consecutive periods suggests a unit or entry mistake.
JUMP_FACTOR = 10.0
JUMP_FIELDS: tuple[str, ...] = ("revenue", "total_assets")
#: Days allowed between consecutive periods before the series counts as having a gap.
MAX_GAP_DAYS = 5


def check_manual_periods(
    new_periods: Sequence[PeriodFinancials],
    existing_periods: Sequence[PeriodFinancials] = (),
    *,
    today: date,
) -> list[QualityIssue]:
    """Findings about ``new_periods``; ``period_index`` is the position in that sequence."""
    issues: list[QualityIssue] = []

    def add(severity: str, code: str, detail: str, index: int | None) -> None:
        issues.append(
            QualityIssue(severity=severity, code=code, detail=detail, period_index=index)
        )

    for index, period in enumerate(new_periods):
        _check_one(period, index, today, add)

    # Frequency: one company series has one frequency.
    established = {p.frequency for p in existing_periods}
    supplied = {p.frequency for p in new_periods}
    if len(established | supplied) > 1:
        for index, period in enumerate(new_periods):
            if established and period.frequency in established and len(established) == 1:
                continue
            add(
                "error",
                "MIXED_FREQUENCY",
                "periods of different frequencies cannot be combined in one company series",
                index,
            )

    # Overlap: no two periods may cover the same day. An exact (period_end, source) repeat
    # is left to storage, which reports it as a duplicate.
    for index, period in enumerate(new_periods):
        others = list(existing_periods) + list(new_periods[:index])
        if any(
            (other.period_end, other.source) != (period.period_end, period.source)
            and period.period_start <= other.period_end
            and other.period_start <= period.period_end
            for other in others
        ):
            add("error", "PERIOD_OVERLAP", "period overlaps another period", index)

    _check_series(new_periods, existing_periods, add)
    return issues


def _check_one(period: PeriodFinancials, index: int, today: date, add) -> None:  # type: ignore[no-untyped-def]
    if period.source.strip().lower() in RESERVED_SOURCES:
        add("error", "SOURCE_RESERVED", "this source name is reserved for the system", index)
    if period.period_end > today:
        add("error", "PERIOD_IN_FUTURE", "period_end is in the future", index)

    if period.period_start <= period.period_end:  # a reversed range is reported by storage
        days = (period.period_end - period.period_start).days + 1
        usual_low, usual_high, low, high = DURATION_DAYS[period.frequency]
        detail = f"{days} days is unusual for a {period.frequency.value} period"
        if not low <= days <= high:
            add("error", "PERIOD_DURATION", detail, index)
        elif not usual_low <= days <= usual_high:
            add("warning", "PERIOD_DURATION_UNUSUAL", detail, index)

    if all(getattr(period, field) is None for field in NUMERIC_CONCEPT_FIELDS):
        add("error", "EMPTY_PERIOD", "period carries no financial values", index)
        return

    for field in NON_NEGATIVE_FIELDS:
        value = getattr(period, field)
        if value is not None and value < 0:
            add("error", "NEGATIVE_VALUE", f"{field} cannot be negative", index)
    for field in REVIEW_IF_NEGATIVE_FIELDS:
        value = getattr(period, field)
        if value is not None and value < 0:
            add("warning", "NEGATIVE_VALUE_REVIEW", f"{field} is negative; please confirm", index)

    present = sum(getattr(period, concept) is not None for concept in REQUIRED_CONCEPTS)
    if 100.0 * present / len(REQUIRED_CONCEPTS) < COVERAGE_GATE_PCT:
        add("warning", "PERIOD_COVERAGE_LOW", "many required values are missing", index)
    for field in ("revenue", "total_assets"):
        if getattr(period, field) == 0:
            add("warning", "ZERO_VALUE", f"{field} is zero; please confirm", index)
    for part, whole in PART_WHOLE:
        a, b = getattr(period, part), getattr(period, whole)
        if a is not None and b is not None and a > b:
            add("warning", "PART_EXCEEDS_TOTAL", f"{part} exceeds {whole}", index)
    if period.fiscal_year is not None and abs(period.fiscal_year - period.period_end.year) > 1:
        add("warning", "FISCAL_YEAR_MISMATCH", "fiscal_year is far from period_end", index)


def _check_series(new_periods, existing_periods, add) -> None:  # type: ignore[no-untyped-def]
    """Gaps and very large jumps between neighbours, reported on the supplied period."""
    tagged = [(p, None) for p in existing_periods] + [(p, i) for i, p in enumerate(new_periods)]
    tagged.sort(key=lambda item: item[0].period_end)
    for (before, before_index), (after, after_index) in zip(tagged, tagged[1:], strict=False):
        index = after_index if after_index is not None else before_index
        if index is None:
            continue
        if (after.period_start - before.period_end).days - 1 > MAX_GAP_DAYS:
            add("warning", "PERIOD_GAP", "there is a gap before or after this period", index)
        for field in JUMP_FIELDS:
            a, b = getattr(before, field), getattr(after, field)
            if a is not None and b is not None and a > 0 and b > 0:
                if max(a, b) / min(a, b) > JUMP_FACTOR:
                    add(
                        "warning",
                        "LARGE_CHANGE",
                        f"{field} changes more than {JUMP_FACTOR:.0f}x between periods; "
                        "check units",
                        index,
                    )
