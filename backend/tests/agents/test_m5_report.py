"""Phase 9 M5-F: report-generation node tests."""
from __future__ import annotations

from backend.agents.graph_state import GraphState
from backend.agents.nodes.report import make_report_node
from backend.agents.state import RunConfig


def _minimal_state() -> GraphState:
    """Minimal state for report node testing."""
    from backend.agents.state import ValidatedData
    from backend.data_engine.ingest.synthetic import SyntheticCompanyConfig, generate_company

    config = SyntheticCompanyConfig(seed=1001, periods=24)
    dataset = generate_company(config)
    data = ValidatedData(
        financials=dataset.model_dump(mode="json"),
        currency=str(dataset.profile.currency),
    )
    st: GraphState = {
        "config": RunConfig(seed=1001),
        "data": data,
        "status": "running",
        "guardrail_events": [],
    }
    return st


def _missing_upstream_state() -> GraphState:
    """State missing optional upstream data."""
    from backend.agents.state import ValidatedData
    from backend.data_engine.ingest.synthetic import SyntheticCompanyConfig, generate_company

    config = SyntheticCompanyConfig(seed=1001, periods=24)
    dataset = generate_company(config)
    data = ValidatedData(
        financials=dataset.model_dump(mode="json"),
        currency=str(dataset.profile.currency),
    )
    st: GraphState = {
        "config": RunConfig(seed=1001),
        "data": data,
        "status": "running",
        "guardrail_events": [],
    }
    return st


# -- Report generated from valid committed state

def test_report_generated_from_valid_state() -> None:
    """Report built from committed state with all required channels."""
    node = make_report_node()
    state = _minimal_state()
    result = node(state)
    assert "report" in result
    r = result["report"]
    assert len(r.sections) > 0
    assert len(r.summary) > 0
    assert len(r.disclaimers) > 0


# -- Report with composite and stress data

def test_report_with_composite_and_stress() -> None:
    """Report text and summary carry the committed composite score and stress breaches."""
    from backend.agents.state import CompositeResult, StressComparison

    node = make_report_node()
    state = _minimal_state()
    state["composite"] = CompositeResult(
        score=41.47,
        weights={"financial": 1.0},
        weights_version="v-test",
        contributions={"financial": 41.47},
        sensitivity_summary={},
    )
    state["stress_comparison"] = StressComparison(
        deltas={"revenue": -10.0}, breaches=["dscr_below_1_2"], waterfall=[]
    )
    result = node(state)

    report = result["report"]
    assert "composite score 41.47" in report.summary
    assert "1 breach(es)" in report.summary
    bodies = {s.title: s.body_md for s in report.sections}
    assert "Composite risk score: 41.47" in bodies["Composite Risk Score"]
    assert "financial=41.47" in bodies["Composite Risk Score"]
    assert "dscr_below_1_2" in bodies["Stress Test Results"]
    assert "1 KPI deltas" in bodies["Stress Test Results"]
    # Complete inputs -> not degraded.
    assert len(report.disclaimers) == 2
    domain = [e for e in result["guardrail_events"] if e.rule == "report"]
    assert len(domain) == 1
    assert domain[0].severity == "info"
    assert "degraded" not in domain[0].detail


# -- Report with missing upstream information

def test_report_missing_upstream_info() -> None:
    """Report built with missing upstream data is degraded but functional."""
    node = make_report_node()
    state = _missing_upstream_state()
    result = node(state)
    assert "report" in result
    events = result.get("guardrail_events") or []
    degraded_events = [
        e for e in events
        if e.rule == "report" and "degraded" in e.detail
    ]
    assert len(degraded_events) >= 1


# -- Degraded report behavior

def test_report_degraded_behavior() -> None:
    """Report node emits degraded domain event when upstream data is missing."""
    node = make_report_node()
    state = _missing_upstream_state()
    result = node(state)
    events = result.get("guardrail_events") or []
    degraded_events = [
        e for e in events
        if e.rule == "report" and "degraded" in e.detail
    ]
    assert len(degraded_events) == 1
    assert "degraded" in degraded_events[0].detail


# -- Report field ownership and audit integrity

def test_report_audit_integrity() -> None:
    """Report node only writes authorized channels and maintains audit sequence integrity."""
    node = make_report_node()
    state = _minimal_state()
    result = node(state)
    assert "report" in result
    assert set(result.keys()) == {"report", "guardrail_events"}
    all_events = state["guardrail_events"] + (result["guardrail_events"] or [])
    seqs = [e.seq for e in all_events]
    assert len(seqs) == len(set(seqs)), f"Duplicate seqs found: {seqs}"


# -- Deterministic report behavior

def test_report_deterministic_output() -> None:
    """Report generated twice from same state produces identical output."""
    node = make_report_node()
    state1 = _minimal_state()
    result1 = node(state1)
    state2 = _minimal_state()
    result2 = node(state2)
    r1 = result1["report"]
    r2 = result2["report"]
    assert r1.summary == r2.summary
    assert r1.sections == r2.sections
    assert r1.disclaimers == r2.disclaimers


# -- Source traceability in report

def test_report_source_traceability() -> None:
    """Report sections reference source state fields through body_md."""
    node = make_report_node()
    state = _minimal_state()
    result = node(state)
    assert "report" in result
    r = result["report"]
    for section in r.sections:
        assert isinstance(section.title, str)
        assert isinstance(section.body_md, str)
        assert len(section.body_md) > 0
        assert isinstance(section.figures_ref, list)


# -- Report node audit event

def test_report_node_audit_event() -> None:
    """Report node emits lifecycle and domain events."""
    node = make_report_node()
    state = _minimal_state()
    result = node(state)
    events = result.get("guardrail_events") or []
    report_events = [e for e in events if e.rule == "report"]
    lifecycle_events = [e for e in events if e.rule == "node_execution"]
    assert len(report_events) >= 1
    assert len(lifecycle_events) >= 1
    if report_events:
        assert "report" in report_events[0].detail