"""Tests for the ``ml_anomaly`` node's explicit degradation (Phase C).

Before this change the node crashed on thin or empty data (``KeyError`` / ``ValueError``) and
silently dropped periods whose base ratios are undefined. It now skips with a recorded reason.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from backend.agents.graph import build_orchestration_graph
from backend.agents.graph_state import GraphState
from backend.agents.nodes.orchestration import (
    MIN_ML_COMPLETE_ROWS,
    UNDEFINED_LEVERAGE_SENTINEL,
    _impute_undefined_leverage,
    make_ml_anomaly_node,
)
from backend.agents.runner import run_graph_compact
from backend.agents.state import RunConfig, ValidatedData
from backend.data_engine.contracts import (
    AnomalyInjection,
    AnomalyType,
    CompanyDataset,
    SyntheticCompanyConfig,
)
from backend.data_engine.ingest.synthetic import generate_company
from backend.ml_engine.features import FEATURE_NAMES, build_feature_frame


def _dataset(periods: int = 24, seed: int = 1001, **config: Any) -> CompanyDataset:
    company = generate_company(SyntheticCompanyConfig(seed=seed, periods=periods, **config))
    return CompanyDataset.model_validate(company.model_dump(mode="json"))


def _state(dataset: CompanyDataset, *, include_ml: bool = True, **extra: Any) -> GraphState:
    data = ValidatedData(
        financials=dataset.model_dump(mode="json"),
        currency=str(dataset.profile.currency),
        blocked=bool(extra.pop("blocked", False)),
    )
    state: GraphState = {
        "config": RunConfig(include_ml=include_ml, seed=1001),
        "data": data,
        "status": extra.pop("status", "running"),
        "guardrail_events": [],
    }
    return state


def _only_lifecycle(result: dict[str, Any]) -> None:
    assert set(result) == {"guardrail_events"}
    events = result["guardrail_events"]
    assert [(e.seq, e.rule) for e in events] == [(0, "node_execution")]


# --- silent paths (unchanged behaviour: ml stays None, one lifecycle event) ----------------


def test_disabled_ml_is_silent() -> None:
    _only_lifecycle(make_ml_anomaly_node()(_state(_dataset(), include_ml=False)))


def test_failed_run_is_skipped_silently() -> None:
    _only_lifecycle(make_ml_anomaly_node()(_state(_dataset(), status="failed")))


def test_blocked_data_is_skipped_silently() -> None:
    _only_lifecycle(make_ml_anomaly_node()(_state(_dataset(), blocked=True)))


# --- thin data: skip with a reason instead of crashing ----------------------------------------


@pytest.mark.parametrize("periods", [12, 15, 16])
def test_too_few_complete_rows_skips_with_degrade_event(periods: int) -> None:
    dataset = _dataset(periods=periods)
    complete = len(build_feature_frame(dataset.periods).dropna())
    assert complete < MIN_ML_COMPLETE_ROWS
    result = make_ml_anomaly_node()(_state(dataset))
    assert "ml" not in result
    lifecycle, degrade = result["guardrail_events"]
    assert (lifecycle.seq, lifecycle.rule) == (0, "node_execution")
    assert (degrade.seq, degrade.rule, degrade.severity, degrade.action) == (
        1,
        "ml_anomaly",
        "degrade",
        "skipped",
    )
    assert f"{complete} complete feature row(s) from {periods} period(s)" in degrade.detail
    assert f"at least {MIN_ML_COMPLETE_ROWS}" in degrade.detail


@pytest.mark.parametrize("keep", [0, 1, 3, 7, 8])
def test_truncated_series_no_longer_crashes(keep: int) -> None:
    """0 periods raised KeyError and <8 raised ValueError before the guard."""
    dataset = _dataset(periods=12)
    truncated = dataset.model_copy(update={"periods": dataset.periods[:keep]})
    result = make_ml_anomaly_node()(_state(truncated))
    assert "ml" not in result
    assert result["guardrail_events"][1].action == "skipped"


def test_empty_feature_frame_has_the_27_contract_columns() -> None:
    frame = build_feature_frame([])
    assert frame.empty
    assert list(frame.columns) == list(FEATURE_NAMES)
    assert len(frame.columns) == 27


def test_annual_series_cannot_qualify() -> None:
    # Annual data allows 3..10 periods, i.e. at most 3 complete rows (< MIN_ML_COMPLETE_ROWS).
    dataset = _dataset(periods=10, frequency="annual")
    assert len(build_feature_frame(dataset.periods).dropna()) == 3 < MIN_ML_COMPLETE_ROWS
    result = make_ml_anomaly_node()(_state(dataset))
    assert "ml" not in result
    assert result["guardrail_events"][1].action == "skipped"


# --- healthy path ------------------------------------------------------------------------------


def test_sufficient_data_produces_findings_and_one_lifecycle_event() -> None:
    result = make_ml_anomaly_node()(_state(_dataset(periods=24)))
    assert result["ml"] is not None and result["ml"].anomalies
    assert [e.rule for e in result["guardrail_events"]] == ["node_execution"]


def test_scored_scores_are_bounded_and_explained() -> None:
    result = make_ml_anomaly_node()(_state(_dataset(periods=24)))
    for anomaly in result["ml"].anomalies:
        assert 0.0 <= anomaly.score <= 1.0
        assert anomaly.top_drivers


# --- periods with undefined leverage (EBITDA <= 0) stay scored -------------------------------


def _anomaly_dataset(
    typ: AnomalyType, seed: int = 2001, periods: int = 24
) -> tuple[CompanyDataset, AnomalyInjection]:
    injection = AnomalyInjection(
        type=typ, start_month=periods - 6, duration_months=3, magnitude=0.6
    )
    dataset = _dataset(periods=periods, seed=seed, inject_anomalies=[injection])
    return dataset, injection


def _injected_period_labels(dataset: CompanyDataset, injection: AnomalyInjection) -> set[str]:
    first = injection.start_month - 1
    return {
        str(dataset.periods[i].period_end)
        for i in range(first, first + injection.duration_months)
    }


def test_negative_ebitda_periods_are_imputed_and_reported() -> None:
    dataset, _ = _anomaly_dataset(AnomalyType.MARGIN_COLLAPSE)
    assert sum(1 for p in dataset.periods if p.ebitda is not None and p.ebitda <= 0) == 3
    result = make_ml_anomaly_node()(_state(dataset))
    assert result["ml"] is not None
    notes = [e for e in result["guardrail_events"] if e.rule == "ml_anomaly"]
    assert len(notes) == 1
    assert (notes[0].severity, notes[0].action) == ("info", "imputed")
    assert "3 of 24 period(s) have EBITDA <= 0" in notes[0].detail
    assert str(int(UNDEFINED_LEVERAGE_SENTINEL)) in notes[0].detail


@pytest.mark.parametrize("typ", [AnomalyType.MARGIN_COLLAPSE, AnomalyType.COST_EXPLOSION])
@pytest.mark.parametrize("seed", [2001, 2002, 2003, 2004])
def test_injected_distress_periods_are_now_flagged(typ: AnomalyType, seed: int) -> None:
    """Before the sentinel fix these periods never reached the model (recall 0.0 / 0.68)."""
    dataset, injection = _anomaly_dataset(typ, seed)
    result = make_ml_anomaly_node()(_state(dataset))
    flagged = {a.period for a in result["ml"].anomalies}
    assert flagged & _injected_period_labels(dataset, injection)


def test_healthy_company_has_no_imputation_note() -> None:
    result = make_ml_anomaly_node()(_state(_dataset(periods=24)))
    assert [e.rule for e in result["guardrail_events"]] == ["node_execution"]


def test_missing_debt_is_not_imputed_and_is_reported_as_partial() -> None:
    """A ratio that is missing for lack of inputs is NOT the same as an undefined one."""
    dataset = _dataset(periods=24)
    broken = dataset.periods[15].model_copy(
        update={"total_debt": None, "st_debt": None, "lt_debt": None}
    )
    periods = list(dataset.periods)
    periods[15] = broken
    result = make_ml_anomaly_node()(_state(dataset.model_copy(update={"periods": periods})))
    assert result["ml"] is not None
    notes = [e for e in result["guardrail_events"] if e.rule == "ml_anomaly"]
    assert [(e.severity, e.action) for e in notes] == [("degrade", "partial")]
    assert "1 of 24 period(s)" in notes[0].detail


def test_positive_ebitda_with_missing_debt_is_never_filled() -> None:
    dataset = _dataset(periods=24)
    frame = build_feature_frame(dataset.periods)
    filled, count = _impute_undefined_leverage(frame, list(dataset.periods))
    assert count == 0
    assert filled.equals(frame) or filled.fillna(-1).equals(frame.fillna(-1))


def test_imputation_does_not_touch_other_columns_or_the_input_frame() -> None:
    dataset, _ = _anomaly_dataset(AnomalyType.MARGIN_COLLAPSE)
    frame = build_feature_frame(dataset.periods)
    before = frame.copy()
    filled, count = _impute_undefined_leverage(frame, list(dataset.periods))
    assert count == 3
    assert frame.equals(before) or frame.fillna(-1).equals(before.fillna(-1))  # input untouched
    other = [c for c in frame.columns if c != "debt_to_ebitda"]
    assert filled[other].fillna(-1).equals(frame[other].fillna(-1))
    still_missing = int(filled["debt_to_ebitda"].isna().sum())
    assert still_missing == int(frame["debt_to_ebitda"].isna().sum()) - 3
    assert (filled["debt_to_ebitda"] == UNDEFINED_LEVERAGE_SENTINEL).sum() == 3


# --- through the real graph -------------------------------------------------------------------


def test_graph_run_with_thin_data_completes_and_records_why_ml_is_empty() -> None:
    dataset = _dataset(periods=12)
    graph = build_orchestration_graph(dataset_factory=lambda: dataset, model=None)
    outcome = run_graph_compact(
        graph,
        run_id=uuid4(),
        analysis_id=uuid4(),
        company_id=uuid4(),
        config=RunConfig(include_ml=True, seed=1001),
    )
    assert outcome.status == "completed"
    state = outcome.state
    assert state is not None
    assert state.ml is None
    skipped = [e for e in state.guardrail_events if e.rule == "ml_anomaly"]
    assert len(skipped) == 1 and skipped[0].action == "skipped"
    assert [e.seq for e in state.guardrail_events] == list(range(len(state.guardrail_events)))
    assert state.composite is not None  # the deterministic score is unaffected
