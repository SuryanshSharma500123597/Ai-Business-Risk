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


# -- Known defects (strict xfail: flip to pass once fixed) -----------------------------


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Known defect: numeric_verifier fails every real run (its regex tokenizes digits "
        "inside identifiers like 'MIT-DSCR-002' / 'dscr_below_1_2' and counts), yet the run "
        "still ends 'completed' instead of needs_review."
    ),
)
def test_scenario_numeric_verification_passes(scenario_outcome: RunOutcome) -> None:
    state = scenario_outcome.state
    assert state is not None and state.verification is not None
    assert state.verification.passed is True
