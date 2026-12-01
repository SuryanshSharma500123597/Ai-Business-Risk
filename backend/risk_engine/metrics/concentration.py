"""Concentration Dimension Metrics (Spec §7 & §17.1).

Pure-function implementations for Herfindahl-Hirschman Index (HHI),
Top-1 Concentration (CR1), and Top-3 Concentration (CR3).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from backend.risk_engine.contracts import MetricResult, MetricStatus


def calc_hhi(shares: list[float] | list[dict[str, Any]]) -> MetricResult:
    if not shares:
        return MetricResult(
            metric_id="hhi",
            name="Herfindahl-Hirschman Index (HHI)",
            dimension="concentration",
            value=0.0,
            status=MetricStatus.VALID,
            message="No concentration buckets reported (dispersed)",
            unit="ratio",
        )

    clean_shares = []
    for item in shares:
        val = (
            item.get("share")
            if isinstance(item, dict)
            else getattr(item, "share", item if isinstance(item, float | int) else None)
        )
        if val is not None and val >= 0:
            clean_shares.append(val)

    if not clean_shares:
        return MetricResult(
            metric_id="hhi",
            name="Herfindahl-Hirschman Index (HHI)",
            dimension="concentration",
            value=0.0,
            status=MetricStatus.VALID,
            unit="ratio",
        )

    hhi_val = sum(s**2 for s in clean_shares)
    return MetricResult(
        metric_id="hhi",
        name="Herfindahl-Hirschman Index (HHI)",
        dimension="concentration",
        value=hhi_val,
        status=MetricStatus.VALID,
        unit="ratio",
        inputs_used={"share_count": len(clean_shares)},
    )


def calc_cr1(shares: list[float] | list[dict[str, Any]]) -> MetricResult:
    if not shares:
        return MetricResult(
            metric_id="cr1",
            name="Top-1 Concentration (CR1)",
            dimension="concentration",
            value=0.0,
            status=MetricStatus.VALID,
            unit="ratio",
        )

    clean_shares = []
    for item in shares:
        val = (
            item.get("share")
            if isinstance(item, dict)
            else getattr(item, "share", item if isinstance(item, float | int) else None)
        )
        if val is not None and val >= 0:
            clean_shares.append(val)

    if not clean_shares:
        return MetricResult(
            metric_id="cr1",
            name="Top-1 Concentration (CR1)",
            dimension="concentration",
            value=0.0,
            status=MetricStatus.VALID,
            unit="ratio",
        )

    cr1_val = max(clean_shares)
    return MetricResult(
        metric_id="cr1",
        name="Top-1 Concentration (CR1)",
        dimension="concentration",
        value=cr1_val,
        status=MetricStatus.VALID,
        unit="ratio",
    )


def calc_cr3(shares: list[float] | list[dict[str, Any]]) -> MetricResult:
    if not shares:
        return MetricResult(
            metric_id="cr3",
            name="Top-3 Concentration (CR3)",
            dimension="concentration",
            value=0.0,
            status=MetricStatus.VALID,
            unit="ratio",
        )

    clean_shares = []
    for item in shares:
        val = (
            item.get("share")
            if isinstance(item, dict)
            else getattr(item, "share", item if isinstance(item, float | int) else None)
        )
        if val is not None and val >= 0:
            clean_shares.append(val)

    sorted_shares = sorted(clean_shares, reverse=True)
    cr3_val = min(1.0, sum(sorted_shares[:3]))

    return MetricResult(
        metric_id="cr3",
        name="Top-3 Concentration (CR3)",
        dimension="concentration",
        value=cr3_val,
        status=MetricStatus.VALID,
        unit="ratio",
    )


# --- Period-level calculators (risk-engine.md §5-§7) -------------------------------------------
#
# The pure list functions above take a list of shares. The engine, however, hands every
# calculator the whole latest *period*. Before these wrappers existed the engine passed the
# period dict itself to ``calc_hhi`` / ``calc_cr1`` / ``calc_cr3``; iterating a dict yields its
# keys, so no share was ever read and every concentration metric came out as 0.0 / VALID
# ("dispersed", low risk) regardless of the data. These wrappers read the real buckets.

#: Concentration buckets averaged by the Concentration dimension (risk-engine.md §7).
BUCKET_FIELDS = ("customers", "suppliers", "products", "regions")


def _valid_shares(items: Any) -> list[float]:
    """Finite, non-negative numeric shares from a bucket (dicts or objects with ``share``).

    Anything else (None, NaN, negative, strings, booleans) is ignored, not coerced. A bucket
    with no valid share carries no evidence and must not read as "dispersed".
    """
    valid: list[float] = []
    for item in items or []:
        raw = item.get("share") if isinstance(item, dict) else getattr(item, "share", item)
        if isinstance(raw, bool) or not isinstance(raw, int | float):
            continue
        if math.isfinite(raw) and raw >= 0:
            valid.append(float(raw))
    return valid


def _missing(metric_id: str, name: str, dimension: str, message: str) -> MetricResult:
    return MetricResult(
        metric_id=metric_id,
        name=name,
        dimension=dimension,
        value=None,
        status=MetricStatus.MISSING_INPUT,
        message=message,
        unit="ratio",
    )


def _restamp(result: MetricResult, metric_id: str, name: str, dimension: str) -> MetricResult:
    """Give a result computed by a shared calculator the identity of the metric it serves."""
    return result.model_copy(update={"metric_id": metric_id, "name": name, "dimension": dimension})


def _average_over_buckets(
    period: dict[str, Any],
    per_bucket: Callable[[list[dict[str, Any]]], MetricResult],
    metric_id: str,
    name: str,
) -> MetricResult:
    """Average a per-bucket concentration metric over the buckets that have data.

    A bucket that is absent (``None``) or empty carries no evidence, so it is skipped rather
    than counted as "dispersed". When no bucket has data the metric is MISSING_INPUT, not 0.
    """
    values: list[float] = []
    used: list[str] = []
    for bucket in BUCKET_FIELDS:
        valid = _valid_shares(period.get(bucket))
        if not valid:
            continue  # absent, empty or all-invalid: no evidence, so not "dispersed"
        result = per_bucket([{"share": v} for v in valid])
        if result.value is not None:
            values.append(result.value)
            used.append(bucket)
    if not values:
        return _missing(
            metric_id,
            name,
            "concentration",
            "No customer, supplier, product or region shares reported",
        )
    return MetricResult(
        metric_id=metric_id,
        name=name,
        dimension="concentration",
        value=sum(values) / len(values),
        status=MetricStatus.VALID,
        unit="ratio",
        inputs_used={"buckets": used, "bucket_count": len(used)},
    )


def calc_hhi_buckets(period: dict[str, Any]) -> MetricResult:
    """HHI per bucket (customers/suppliers/products/regions), averaged over reported buckets."""
    return _average_over_buckets(period, calc_hhi, "hhi", "Herfindahl-Hirschman Index (HHI)")


def calc_cr1_buckets(period: dict[str, Any]) -> MetricResult:
    """Largest share per bucket, averaged over reported buckets."""
    return _average_over_buckets(period, calc_cr1, "cr1", "Top-1 Concentration (CR1)")


def calc_cr3_buckets(period: dict[str, Any]) -> MetricResult:
    """Top-3 share sum per bucket, averaged over reported buckets."""
    return _average_over_buckets(period, calc_cr3, "cr3", "Top-3 Concentration (CR3)")


def _single_bucket_hhi(
    period: dict[str, Any], bucket: str, metric_id: str, name: str, dimension: str, label: str
) -> MetricResult:
    valid = _valid_shares(period.get(bucket))
    if not valid:
        return _missing(metric_id, name, dimension, f"No valid {label} shares reported")
    result = _restamp(calc_hhi([{"share": v} for v in valid]), metric_id, name, dimension)
    return result.model_copy(update={"inputs_used": {**result.inputs_used, "bucket": bucket}})


def calc_receivables_concentration(period: dict[str, Any]) -> MetricResult:
    """HHI of customer shares (risk-engine.md §5), reported as ``receivables_concentration``."""
    return _single_bucket_hhi(
        period,
        "customers",
        "receivables_concentration",
        "Receivables Concentration",
        "credit",
        "customer",
    )


def calc_supplier_concentration(period: dict[str, Any]) -> MetricResult:
    """HHI of supplier shares (risk-engine.md §6), reported as ``supplier_concentration``."""
    return _single_bucket_hhi(
        period,
        "suppliers",
        "supplier_concentration",
        "Supplier Concentration",
        "operational",
        "supplier",
    )
