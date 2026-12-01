"""Concentration metrics must read the company's real share data (Phase C fix).

Before the fix the engine passed the whole period dict to ``calc_hhi``/``calc_cr1``/``calc_cr3``;
iterating a dict yields its keys, so no share was read and every concentration metric came out as
0.0 / VALID regardless of the data (concentration score a constant 18.33, operational 46.67).
The pure list functions were always correct and are covered by test_risk_engine.py and
test_risk_fixtures.py; these tests cover the *wiring* (risk-engine.md §5-§7).
"""

from __future__ import annotations

from typing import Any

import pytest

from backend.data_engine.contracts import CompanyDataset, SyntheticCompanyConfig
from backend.data_engine.ingest.synthetic import generate_company
from backend.risk_engine.contracts import MetricStatus
from backend.risk_engine.engine import QuantitativeRiskEngine
from backend.risk_engine.metrics.concentration import (
    calc_cr1_buckets,
    calc_cr3_buckets,
    calc_hhi_buckets,
    calc_receivables_concentration,
    calc_supplier_concentration,
)


def _shares(*values: float) -> list[dict[str, Any]]:
    return [{"name_hash": f"h{i}", "name": None, "share": v} for i, v in enumerate(values)]


def _hhi(*values: float) -> float:
    return sum(v * v for v in values)


CUSTOMERS = (0.5, 0.3, 0.2)  # HHI 0.38, CR1 0.5, CR3 1.0
SUPPLIERS = (0.4, 0.3, 0.2, 0.1)  # HHI 0.30, CR1 0.4, CR3 0.9
PRODUCTS = (0.25, 0.25, 0.25, 0.25)  # HHI 0.25, CR1 0.25, CR3 0.75


# --- period-level calculators ---------------------------------------------------------------


def test_receivables_concentration_is_the_hhi_of_customers_only() -> None:
    period = {"customers": _shares(*CUSTOMERS), "suppliers": _shares(*SUPPLIERS)}
    result = calc_receivables_concentration(period)
    assert result.value == pytest.approx(_hhi(*CUSTOMERS))
    assert result.status is MetricStatus.VALID
    assert (result.metric_id, result.dimension) == ("receivables_concentration", "credit")
    assert result.inputs_used["bucket"] == "customers"


def test_supplier_concentration_is_the_hhi_of_suppliers_only() -> None:
    period = {"customers": _shares(*CUSTOMERS), "suppliers": _shares(*SUPPLIERS)}
    result = calc_supplier_concentration(period)
    assert result.value == pytest.approx(_hhi(*SUPPLIERS))
    assert (result.metric_id, result.dimension) == ("supplier_concentration", "operational")
    assert result.inputs_used["bucket"] == "suppliers"


@pytest.mark.parametrize("value", [None, []])
def test_missing_or_empty_bucket_is_missing_input_not_dispersed(value: Any) -> None:
    for calc, key in (
        (calc_receivables_concentration, "customers"),
        (calc_supplier_concentration, "suppliers"),
    ):
        result = calc({key: value})
        assert result.status is MetricStatus.MISSING_INPUT
        assert result.value is None


def test_bucket_averages_follow_the_spec() -> None:
    period = {
        "customers": _shares(*CUSTOMERS),
        "suppliers": _shares(*SUPPLIERS),
        "products": _shares(*PRODUCTS),
        "regions": None,  # not reported: skipped, not counted as zero
    }
    hhi, cr1, cr3 = calc_hhi_buckets(period), calc_cr1_buckets(period), calc_cr3_buckets(period)
    assert hhi.value == pytest.approx((0.38 + 0.30 + 0.25) / 3)
    assert cr1.value == pytest.approx((0.5 + 0.4 + 0.25) / 3)
    assert cr3.value == pytest.approx((1.0 + 0.9 + 0.75) / 3)
    for result in (hhi, cr1, cr3):
        assert result.status is MetricStatus.VALID
        assert result.dimension == "concentration"
        assert result.inputs_used["buckets"] == ["customers", "suppliers", "products"]
    assert (hhi.metric_id, cr1.metric_id, cr3.metric_id) == ("hhi", "cr1", "cr3")


def test_single_reported_bucket_is_used_as_is() -> None:
    result = calc_hhi_buckets({"regions": _shares(0.6, 0.4)})
    assert result.value == pytest.approx(0.52)
    assert result.inputs_used["bucket_count"] == 1


def test_no_buckets_at_all_is_missing_input() -> None:
    for calc in (calc_hhi_buckets, calc_cr1_buckets, calc_cr3_buckets):
        result = calc({"customers": None, "suppliers": [], "products": None, "regions": None})
        assert result.status is MetricStatus.MISSING_INPUT
        assert result.value is None


def test_extreme_concentration_reads_as_extreme() -> None:
    result = calc_hhi_buckets({"customers": _shares(1.0)})
    assert result.value == pytest.approx(1.0)


# --- through the real engine -------------------------------------------------------------------


def _company(seed: int = 1001) -> CompanyDataset:
    generated = generate_company(SyntheticCompanyConfig(seed=seed, periods=24))
    return CompanyDataset.model_validate(generated.model_dump(mode="json"))


def _metrics(dataset: CompanyDataset) -> dict[tuple[str, str], Any]:
    report = QuantitativeRiskEngine().evaluate_company(dataset)
    return {
        (dim_id, m.metric_id): m
        for dim_id, dim in report.composite.dimensions.items()
        for m in dim.metrics
    }


def test_engine_concentration_metrics_match_hand_computation_from_the_data() -> None:
    dataset = _company()
    latest = dataset.periods[-1].model_dump()
    names = ("customers", "suppliers", "products", "regions")
    shares = {b: [e["share"] for e in latest[b]] for b in names}
    metrics = _metrics(dataset)

    assert metrics[("credit", "receivables_concentration")].value == pytest.approx(
        _hhi(*shares["customers"])
    )
    assert metrics[("operational", "supplier_concentration")].value == pytest.approx(
        _hhi(*shares["suppliers"])
    )
    buckets = list(shares.values())
    assert metrics[("concentration", "hhi")].value == pytest.approx(
        sum(_hhi(*b) for b in buckets) / len(buckets)
    )
    assert metrics[("concentration", "cr1")].value == pytest.approx(
        sum(max(b) for b in buckets) / len(buckets)
    )
    assert metrics[("concentration", "cr3")].value == pytest.approx(
        sum(min(1.0, sum(sorted(b, reverse=True)[:3])) for b in buckets) / len(buckets)
    )
    # Not the old "no data -> 0.0 dispersed" artefact.
    assert metrics[("concentration", "hhi")].value > 0.05


def test_engine_labels_each_result_with_its_own_metric_id_and_dimension() -> None:
    metrics = _metrics(_company())
    # The shared calculator used to stamp every result as ("hhi", "concentration").
    assert ("credit", "hhi") not in metrics
    assert ("operational", "hhi") not in metrics
    assert metrics[("credit", "receivables_concentration")].dimension == "credit"
    assert metrics[("operational", "supplier_concentration")].dimension == "operational"
    assert metrics[("concentration", "hhi")].dimension == "concentration"


def test_concentration_scores_now_depend_on_the_company() -> None:
    """The old scores were identical constants for every company."""
    scores = set()
    for seed in (1001, 1002, 1003, 1004, 1005):
        report = QuantitativeRiskEngine().evaluate_company(_company(seed))
        scores.add(round(report.composite.dimensions["concentration"].score or 0.0, 6))
    assert len(scores) == 5
    assert 18.333333 not in scores


def test_company_without_share_data_gets_no_concentration_score() -> None:
    dataset = _company()
    stripped = [
        p.model_copy(
            update={"customers": None, "suppliers": None, "products": None, "regions": None}
        )
        for p in dataset.periods
    ]
    metrics = _metrics(dataset.model_copy(update={"periods": stripped}))
    for key in (
        ("credit", "receivables_concentration"),
        ("operational", "supplier_concentration"),
        ("concentration", "hhi"),
        ("concentration", "cr1"),
        ("concentration", "cr3"),
    ):
        assert metrics[key].status is MetricStatus.MISSING_INPUT
        assert metrics[key].score is None, key  # absent data must not read as "low risk"
    report = QuantitativeRiskEngine().evaluate_company(
        dataset.model_copy(update={"periods": stripped})
    )
    assert report.composite.dimensions["concentration"].score is None
    assert report.composite.score is not None  # the composite renormalises over the rest


# --- invalid share data must read as "no evidence", never as "dispersed" ---------------------


class _Entry:
    """Object-style share entry (like ``ShareEntry``) instead of a dict."""

    def __init__(self, share: Any) -> None:
        self.share = share


@pytest.mark.parametrize(
    "bad",
    [
        [{"share": None}, {"share": -1}],
        [{"share": float("nan")}],
        [{"share": float("inf")}],
        [{"share": "0.5"}],
        [{"share": True}],
        [{"foo": 1}],
        [None],
    ],
)
def test_all_invalid_bucket_is_not_a_reported_bucket(bad: list[Any]) -> None:
    for calc, key in (
        (calc_receivables_concentration, "customers"),
        (calc_supplier_concentration, "suppliers"),
    ):
        result = calc({key: bad})
        assert result.status is MetricStatus.MISSING_INPUT, (key, bad)
        assert result.value is None
    for calc in (calc_hhi_buckets, calc_cr1_buckets, calc_cr3_buckets):
        assert calc({"customers": bad}).status is MetricStatus.MISSING_INPUT


def test_invalid_bucket_does_not_dilute_the_average_of_the_valid_ones() -> None:
    """Regression from review: 3 buckets reported, 2 all-invalid -> used to give 0.273, not 0.82."""
    period = {
        "customers": _shares(0.9, 0.1),
        "suppliers": [{"share": None}, {"share": -1}],
        "products": [{"foo": 1}],
    }
    result = calc_hhi_buckets(period)
    assert result.value == pytest.approx(0.82)
    assert result.inputs_used["buckets"] == ["customers"]


def test_invalid_entries_inside_a_valid_bucket_are_ignored() -> None:
    period = {"customers": [{"share": 0.6}, {"share": None}, {"share": -0.2}, {"share": 0.4}]}
    assert calc_hhi_buckets(period).value == pytest.approx(0.52)
    assert calc_receivables_concentration(period).inputs_used["share_count"] == 2


def test_object_style_entries_are_supported() -> None:
    period = {"customers": [_Entry(0.7), _Entry(0.3)]}
    assert calc_hhi_buckets(period).value == pytest.approx(0.58)
    assert calc_cr1_buckets(period).value == pytest.approx(0.7)
