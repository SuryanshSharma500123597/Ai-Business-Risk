"""M5-F graph integration tests.

Runs the real orchestration graph (real nodes, ``model=None`` so no LLM) in two modes:

* **No scenario** (``scenario_request.kind == "none"``): ``supervisor_gate`` routes straight to
  ``finalize``; the scenario and M5 nodes must NOT run.
* **Deterministic scenario** (``kind == "params"``): the full chain
  ``scenario_translator -> guardrail_scenario_bounds -> stress_engine -> mitigation -> report
  -> numeric_verifier -> finalize`` must run and populate the M5 channels.
"""

from __future__ import annotations

import re
from typing import Any
from uuid import uuid4

import pytest

from backend.agents.graph import build_orchestration_graph
from backend.agents.runner import RunOutcome, run_graph_compact
from backend.agents.state import RunConfig, ScenarioRequest
from backend.data_engine.ingest.synthetic import SyntheticCompanyConfig, generate_company

BASE_NODES = [
    "validate_data",
    "supervisor",
    "financial",
    "market",
    "operational",
    "macro",
    "ml_anomaly",
    "aggregator",
    "supervisor_gate",
]
SCENARIO_NODES = ["scenario_translator", "guardrail_scenario_bounds"]
M5_NODES = ["stress_engine", "mitigation", "report", "numeric_verifier"]

_NODE_RE = re.compile(r"node '([a-z_]+)' completed")


def _dataset_factory() -> Any:
    return generate_company(SyntheticCompanyConfig(seed=1001, periods=24))


def _run(config: RunConfig) -> RunOutcome:
    graph = build_orchestration_graph(dataset_factory=_dataset_factory, model=None)
    return run_graph_compact(
        graph,
        run_id=uuid4(),
        analysis_id=uuid4(),
        company_id=uuid4(),
        config=config,
    )


def _executed_nodes(outcome: RunOutcome) -> list[str]:
    assert outcome.state is not None
    nodes: list[str] = []
    for event in outcome.state.guardrail_events:
        match = _NODE_RE.fullmatch(event.detail)
        if event.rule == "node_execution" and match:
            nodes.append(match.group(1))
    return nodes


@pytest.fixture(scope="module")
def no_scenario_outcome() -> RunOutcome:
    return _run(RunConfig(seed=1001))


@pytest.fixture(scope="module")
def scenario_outcome() -> RunOutcome:
    request = ScenarioRequest(
        kind="params", params={"name": "rev shock", "revenue_change_pct": -10.0}
    )
    return _run(RunConfig(seed=1001, scenario_request=request))


# -- A. No scenario: base path only ----------------------------------------------------


def test_no_scenario_run_completes(no_scenario_outcome: RunOutcome) -> None:
    assert no_scenario_outcome.status == "completed"
    assert no_scenario_outcome.error is None
    assert no_scenario_outcome.state is not None
    assert no_scenario_outcome.state.composite is not None


def test_no_scenario_skips_scenario_and_m5_nodes(no_scenario_outcome: RunOutcome) -> None:
    assert _executed_nodes(no_scenario_outcome) == [*BASE_NODES, "finalize"]
    state = no_scenario_outcome.state
    assert state is not None
    assert state.scenario is None
    assert state.sim_baseline is None
    assert state.sim_stressed is None
    assert state.stress_comparison is None
    assert state.report is None
    assert state.verification is None
    assert state.mitigations == []


# -- B. Scenario: the M5 chain really runs ---------------------------------------------


def test_scenario_run_completes(scenario_outcome: RunOutcome) -> None:
    assert scenario_outcome.status == "completed"
    assert scenario_outcome.error is None


def test_scenario_run_executes_m5_nodes_in_order(scenario_outcome: RunOutcome) -> None:
    assert _executed_nodes(scenario_outcome) == [
        *BASE_NODES,
        *SCENARIO_NODES,
        *M5_NODES,
        "finalize",
    ]


def test_scenario_run_populates_m5_channels(scenario_outcome: RunOutcome) -> None:
    state = scenario_outcome.state
    assert state is not None
    assert state.scenario is not None
    assert state.scenario.provenance == "form"
    assert state.sim_baseline is not None
    assert state.sim_stressed is not None
    assert state.stress_comparison is not None
    assert state.stress_comparison.deltas
    assert state.report is not None
    assert state.report.sections
    assert state.verification is not None
    # The composite from the deterministic engine is untouched by the scenario path.
    assert state.composite is not None


def test_scenario_stress_breaches_drive_mitigations(scenario_outcome: RunOutcome) -> None:
    state = scenario_outcome.state
    assert state is not None and state.stress_comparison is not None
    assert state.stress_comparison.breaches, "revenue shock on seed 1001 is expected to breach"
    assert state.mitigations, "breaches must produce mitigation candidates"
    assert all(m.library_id for m in state.mitigations)


def test_scenario_report_matches_committed_numbers(scenario_outcome: RunOutcome) -> None:
    state = scenario_outcome.state
    assert state is not None and state.report is not None and state.composite is not None
    assert f"composite score {state.composite.score:.2f}" in state.report.summary
    assert f"{len(state.stress_comparison.breaches)} breach(es)" in state.report.summary  # type: ignore[union-attr]


def test_scenario_audit_sequence_is_contiguous(scenario_outcome: RunOutcome) -> None:
    state = scenario_outcome.state
    assert state is not None
    assert [e.seq for e in state.guardrail_events] == list(range(len(state.guardrail_events)))


# -- C. Numeric verification on the real scenario run (formerly a strict xfail) --------


def test_scenario_numeric_verification_passes(scenario_outcome: RunOutcome) -> None:
    """The real report (identifiers such as MIT-DSCR-002, rule names such as
    dscr_below_1_2, the weights version 1.1.0, KPI/breach/mitigation counts)
    verifies cleanly against the committed result pack."""
    state = scenario_outcome.state
    assert state is not None and state.verification is not None
    assert state.verification.passed is True
    assert state.verification.mismatches == []
    assert state.verification.attempts == 1


def test_scenario_report_has_stable_content_reference(scenario_outcome: RunOutcome) -> None:
    state = scenario_outcome.state
    assert state is not None and state.report is not None
    ref = state.report.result_pack_ref
    assert ref is not None and re.fullmatch(r"sha256:[0-9a-f]{64}", ref)
    request = ScenarioRequest(
        kind="params", params={"name": "rev shock", "revenue_change_pct": -10.0}
    )
    again = _run(RunConfig(seed=1001, scenario_request=request))
    assert again.state is not None and again.state.report is not None
    assert again.state.report.result_pack_ref == ref


# -- D. Failed verification escalates the whole run to needs_review ---------------------


def test_failed_verification_ends_run_needs_review(monkeypatch: pytest.MonkeyPatch) -> None:
    """A report number missing from the result pack must not ship as 'completed':
    the verifier sets needs_review and finalize preserves it."""
    from backend.agents.nodes import numeric_verifier as nv

    monkeypatch.setattr(nv, "_build_result_pack", lambda state: {"unrelated": 123456.0})
    request = ScenarioRequest(
        kind="params", params={"name": "rev shock", "revenue_change_pct": -10.0}
    )
    outcome = _run(RunConfig(seed=1001, scenario_request=request))
    assert outcome.status == "needs_review"
    state = outcome.state
    assert state is not None and state.verification is not None
    assert state.verification.passed is False
    assert state.verification.mismatches
    assert _executed_nodes(outcome)[-2:] == ["numeric_verifier", "finalize"]
    blocks = [e for e in state.guardrail_events if e.rule == "numeric_verifier"]
    assert len(blocks) == 1 and blocks[0].severity == "block"
    assert "needs_review" in blocks[0].detail


# -- E. A bounds-guardrail block is enforced (stress and mitigation skipped) ------------


def test_bounds_block_skips_stress_and_mitigation(monkeypatch: pytest.MonkeyPatch) -> None:
    """If the bounds re-check rejects the committed scenario, the rejected scenario is
    never stress-tested: the run goes straight to report and discloses the gap."""
    import backend.agents.graph as graph_module
    from backend.agents.state import GuardrailEvent

    def blocking_bounds(state: Any) -> dict[str, Any]:
        base = len(state.get("guardrail_events") or [])
        return {
            "guardrail_events": [
                GuardrailEvent(
                    seq=base,
                    rule="node_execution",
                    severity="info",
                    action="executed",
                    detail="node 'guardrail_scenario_bounds' completed",
                ),
                GuardrailEvent(
                    seq=base + 1,
                    rule="scenario_bounds",
                    severity="block",
                    action="denied",
                    detail="stored scenario failed bounds revalidation (test)",
                ),
            ]
        }

    monkeypatch.setattr(graph_module, "guardrail_scenario_bounds", blocking_bounds)
    request = ScenarioRequest(
        kind="params", params={"name": "rev shock", "revenue_change_pct": -10.0}
    )
    outcome = _run(RunConfig(seed=1001, scenario_request=request))
    nodes = _executed_nodes(outcome)
    assert nodes == [*BASE_NODES, *SCENARIO_NODES, "report", "numeric_verifier", "finalize"]
    state = outcome.state
    assert state is not None
    assert state.stress_comparison is None
    assert state.sim_stressed is None
    assert state.mitigations == []
    assert state.report is not None
    assert any("not available" in s.body_md for s in state.report.sections)
    assert any(
        e.rule == "scenario_bounds" and e.severity == "block" for e in state.guardrail_events
    )


def test_orchestration_graph_topology_is_fully_drawn() -> None:
    """Every node is reachable in the drawn graph, the gate's Command targets are
    declared, and no edge goes from the gate to END (it always passes finalize)."""
    graph = build_orchestration_graph(dataset_factory=_dataset_factory, model=None)
    edges = graph.get_graph().edges
    pairs = {(e.source, e.target) for e in edges}
    gate_targets = {t for s, t in pairs if s == "supervisor_gate"}
    assert gate_targets == {"supervisor", "scenario_translator", "finalize"}
    drawn = {e.source for e in edges} | {e.target for e in edges}
    assert {*BASE_NODES, *SCENARIO_NODES, *M5_NODES, "finalize"} <= drawn
    assert ("finalize", "__end__") in pairs
    assert not any(t == "__end__" and s != "finalize" for s, t in pairs)


def test_orchestration_graph_bounds_edge_targets() -> None:
    graph = build_orchestration_graph(dataset_factory=_dataset_factory, model=None)
    edges = graph.get_graph().edges
    out_of_bounds = sorted(e.target for e in edges if e.source == "guardrail_scenario_bounds")
    assert out_of_bounds == ["report", "stress_engine"]
    stress_to_mitigation = [
        e for e in edges if e.source == "stress_engine" and e.target == "mitigation"
    ]
    assert len(stress_to_mitigation) == 1
