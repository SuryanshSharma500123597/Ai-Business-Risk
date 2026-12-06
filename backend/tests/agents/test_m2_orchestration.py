"""Phase 9 M2 orchestration tests (approved roster).

Every behavioural test drives the **real compiled graph** through
``run_graph_compact`` with a scripted ``FakeChatModel`` — no real provider
calls, no reducer-only substitutes for graph behaviour. Reducer/ownership
mechanics that are precisely isolable are unit-tested directly and labelled as
such. M1b/M1c behaviour is asserted unchanged (regression).
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from backend.agents.graph import build_deterministic_graph, build_orchestration_graph
from backend.agents.graph_state import merge_findings
from backend.agents.nodes._wrapper import FIELD_OWNERS, guarded_node
from backend.agents.runner import run_graph_compact
from backend.agents.state import AgentFinding, RunConfig
from backend.core.errors import AppError, ErrorCode
from backend.data_engine.contracts import SyntheticCompanyConfig
from backend.data_engine.ingest.synthetic import generate_company
from backend.risk_engine.engine import QuantitativeRiskEngine
from backend.tests.agents.fakes import FakeChatModel

_ALL = ("financial", "market", "operational", "macro")


def _canonical_dataset() -> Any:
    return generate_company(SyntheticCompanyConfig(seed=1001, periods=24))


def _plan_json(agents: tuple[str, ...]) -> str:
    items = ", ".join(f'{{"agent": "{a}", "ask": "Assess {a} risk."}}' for a in agents)
    return f'{{"items": [{items}]}}'


def _run(dataset: Any, *, model: FakeChatModel | None, include_ml: bool, engine: Any = None) -> Any:
    graph = build_orchestration_graph(lambda: dataset, engine, model)
    return run_graph_compact(
        graph,
        run_id=uuid4(),
        analysis_id=uuid4(),
        company_id=uuid4(),
        config=RunConfig(include_ml=include_ml, seed=1001),
    )


def test_m2_topology_is_sequential_no_fanout() -> None:
    graph = build_orchestration_graph(lambda: _canonical_dataset(), model=FakeChatModel())
    drawable = graph.get_graph()
    nodes = {str(node) for node in drawable.nodes}
    expected = {
        "validate_data", "supervisor", "financial", "market", "operational",
        "macro", "ml_anomaly", "aggregator", "supervisor_gate", "finalize",
    }
    assert expected <= nodes
    # Parallel fan-out means two or more UNCONDITIONAL edges from one node (all of them
    # would run). Conditional edges (the gate's Command targets, the bounds router) are
    # mutually exclusive choices: exactly one is taken.
    out_degree: dict[str, int] = {}
    for edge in drawable.edges:
        if edge.conditional:
            continue
        src = str(edge.source)
        out_degree[src] = out_degree.get(src, 0) + 1
    assert max(out_degree.values()) <= 1  # strictly sequential, no parallel fan-out
    conditional_sources = {str(e.source) for e in drawable.edges if e.conditional}
    assert conditional_sources == {"supervisor_gate", "guardrail_scenario_bounds"}


def test_m2_normal_path_completes_with_all_findings() -> None:
    outcome = _run(_canonical_dataset(), model=FakeChatModel(), include_ml=False)
    assert outcome.status == "completed"
    assert outcome.error is None
    state = outcome.state
    assert state is not None
    assert set(state.findings) == set(_ALL)
    # No macro series is connected, so that finding is degraded whatever the model says
    # (agents.md §7 "degraded: no_data"); the other three have evidence and commentary.
    assert {a for a, f in state.findings.items() if f.status != "ok"} == {"macro"}
    assert state.composite is not None
    assert len(state.dimension_scores) == 7
    assert state.ml is None  # ML disabled
    assert state.counters.replans == 0
    assert state.errors == []


def test_m2_ml_integration_populates_anomalies() -> None:
    outcome = _run(_canonical_dataset(), model=FakeChatModel(), include_ml=True)
    assert outcome.status == "completed"
    state = outcome.state
    assert state is not None and state.ml is not None
    assert len(state.ml.anomalies) >= 1
    for anomaly in state.ml.anomalies:
        assert 0.0 <= anomaly.score <= 1.0
        assert anomaly.period  # a period label is attached
        assert anomaly.top_drivers  # explainability wired through the frozen path


def test_m2_replan_is_bounded_to_one() -> None:
    # First supervisor plan omits 'operational' (so its finding is missing and
    # the gate replans once); the second plan is complete.
    model = FakeChatModel(
        responses={"supervisor": [_plan_json(("financial", "market", "macro")), _plan_json(_ALL)]}
    )
    outcome = _run(_canonical_dataset(), model=model, include_ml=False)
    state = outcome.state
    assert outcome.status == "completed"
    assert state is not None
    assert state.counters.replans == 1  # exactly one replan
    assert model.calls.get("supervisor") == 2  # supervisor re-planned once
    assert model.calls.get("operational") == 1  # ran only on the second pass
    assert set(state.findings) == set(_ALL)  # completed after the single replan


def test_m2_all_specialists_unavailable_completes_degraded() -> None:
    # Case 3 (approved): deterministic core succeeds -> completed (degraded);
    # all four findings degraded, never fabricated, composite still authoritative.
    model = FakeChatModel(fail_for=set(_ALL))
    outcome = _run(_canonical_dataset(), model=model, include_ml=False)
    state = outcome.state
    assert outcome.status == "completed"
    assert state is not None
    assert set(state.findings) == set(_ALL)
    assert all(f.status == "degraded" for f in state.findings.values())
    assert state.composite is not None and len(state.dimension_scores) == 7
    assert state.counters.replans == 0  # findings present (degraded) -> no replan


def test_m2_specialist_malformed_output_degrades_only_that_specialist() -> None:
    model = FakeChatModel(responses={"market": "this is not json"})
    outcome = _run(_canonical_dataset(), model=model, include_ml=False)
    state = outcome.state
    assert outcome.status == "completed"
    assert state is not None
    assert state.findings["market"].status == "degraded"
    assert state.findings["financial"].status == "ok"
    assert state.findings["operational"].status == "ok"
    assert state.findings["macro"].status == "degraded"  # no macro series (agents.md §7)


def test_merge_findings_replaces_same_specialist_only() -> None:
    # Pure reducer unit test: key-merge replaces only the same specialist's key.
    first = AgentFinding(agent="financial", status="ok", narrative="first")
    market = AgentFinding(agent="market", status="ok", narrative="m")
    second = AgentFinding(agent="financial", status="degraded", narrative="second")
    merged = merge_findings({"financial": first, "market": market}, {"financial": second})
    assert set(merged) == {"financial", "market"}
    assert merged["financial"] is second  # replaced
    assert merged["market"] is market  # preserved


def test_findings_ownership_rejects_foreign_key() -> None:
    # Wrapper unit test: a specialist may only write its own findings key.
    foreign = AgentFinding(agent="market", status="ok")
    node = guarded_node(
        "financial", FIELD_OWNERS, lambda state: {"findings": {"market": foreign}}
    )
    update = node({})
    assert "findings" not in update  # foreign-key write dropped
    events = update["guardrail_events"]
    assert any(e.rule == "finding_ownership_violation" for e in events)
    assert update.get("errors")  # and logged


def test_m1b_deterministic_graph_remains_unchanged() -> None:
    # Regression: the M1b graph and its 3-event audit trail are untouched by M2.
    dataset = _canonical_dataset()
    graph = build_deterministic_graph(lambda: dataset)
    outcome = run_graph_compact(
        graph,
        run_id=uuid4(),
        analysis_id=uuid4(),
        company_id=uuid4(),
        config=RunConfig(include_ml=False, seed=1001),
    )
    assert outcome.status == "completed"
    state = outcome.state
    assert state is not None and state.composite is not None
    assert len(state.dimension_scores) == 7
    assert [e.seq for e in state.guardrail_events] == [0, 1, 2]


def test_m2_missing_score_invariant_propagates() -> None:
    # The aggregator's missing-score guard raises AppError(RUN_STATE_INVALID)
    # and run_graph_compact must propagate it unchanged (not a structured
    # failure) — same engine-invariant contract pinned in M1c.

    class _NoneCompositeScoreEngine(QuantitativeRiskEngine):
        def evaluate_company(self, dataset: Any, *args: Any, **kwargs: Any) -> Any:
            report = super().evaluate_company(dataset, *args, **kwargs)
            broken = report.composite.model_copy(update={"score": None})
            return report.model_copy(update={"composite": broken})

    graph = build_orchestration_graph(
        lambda: _canonical_dataset(), _NoneCompositeScoreEngine(), FakeChatModel()
    )
    with pytest.raises(AppError) as excinfo:
        run_graph_compact(
            graph,
            run_id=uuid4(),
            analysis_id=uuid4(),
            company_id=uuid4(),
            config=RunConfig(include_ml=False, seed=1001),
        )
    assert excinfo.value.code == ErrorCode.RUN_STATE_INVALID

