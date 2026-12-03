"""The supervisor/specialist commentary gate: no unneeded LLM calls, scenario translation kept."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from backend.agents.graph import build_orchestration_graph
from backend.agents.runner import run_graph_compact
from backend.agents.state import RunConfig, ScenarioRequest
from backend.core.config import Settings
from backend.data_engine.contracts import SyntheticCompanyConfig
from backend.data_engine.ingest.synthetic import generate_company
from backend.tests.agents.fakes import FakeChatModel

_COMMENTARY = ("supervisor", "financial", "market", "operational", "macro")


def _dataset() -> Any:
    return generate_company(SyntheticCompanyConfig(seed=1001, periods=24))


def _run(model: FakeChatModel, *, agent_commentary: bool, config: RunConfig) -> Any:
    dataset = _dataset()
    graph = build_orchestration_graph(
        lambda: dataset, model=model, agent_commentary=agent_commentary
    )
    return run_graph_compact(
        graph, run_id=uuid4(), analysis_id=uuid4(), company_id=uuid4(), config=config
    )


def test_application_default_is_commentary_off() -> None:
    assert Settings(_env_file=None).llm_agent_commentary is False


def test_commentary_off_makes_no_supervisor_or_specialist_call() -> None:
    model = FakeChatModel()
    result = _run(model, agent_commentary=False, config=RunConfig(include_ml=False, seed=1001))
    assert model.calls == {}  # not one LLM call without a text scenario
    findings = result.state.findings
    assert sorted(findings) == ["financial", "macro", "market", "operational"]
    for finding in findings.values():
        assert finding.status == "degraded"
        assert "turned off" in finding.narrative
    assert result.state.composite is not None  # scoring never depended on the LLM


def test_commentary_off_does_not_change_the_score() -> None:
    config = RunConfig(include_ml=False, seed=1001)
    off = _run(FakeChatModel(), agent_commentary=False, config=config)
    on = _run(FakeChatModel(), agent_commentary=True, config=config)
    assert off.state.composite.score == on.state.composite.score


def test_commentary_off_still_translates_a_text_scenario() -> None:
    reply = '{"candidate": {"name": "demand dip", "revenue_change_pct": -10}, "mapping_notes": []}'
    model = FakeChatModel({"scenario": reply})
    config = RunConfig(
        include_ml=False,
        seed=1001,
        scenario_request=ScenarioRequest(kind="text", text="Revenue falls 10 percent"),
    )
    _run(model, agent_commentary=False, config=config)
    assert not set(model.calls) & set(_COMMENTARY)
    assert model.calls == {"scenario": 1}  # the one LLM call: the scenario translator
