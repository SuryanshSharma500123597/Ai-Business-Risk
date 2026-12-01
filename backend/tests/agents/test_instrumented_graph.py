"""M8 P1 step 6: the orchestration graph with a run recorder.

Covers: steps match node executions, counters match LLM calls, behaviour is
otherwise unchanged, pause/resume continuity, concurrent-run isolation and the
failure path.
"""

from __future__ import annotations

import json
import threading
from typing import Any
from uuid import UUID, uuid4

import pytest

from backend.agents import graph as graph_module
from backend.agents.graph import build_orchestration_graph
from backend.agents.runner import RunOutcome, resume_graph_compact, run_graph_compact
from backend.agents.state import RunConfig, RunCounters, ScenarioRequest
from backend.data_engine.ingest.synthetic import SyntheticCompanyConfig, generate_company
from backend.observability.run_trace import RunRecorder, instrument_model
from backend.tests.agents.fakes import FakeChatModel, UsageFakeChatModel

SCENARIO = json.dumps(
    {
        "candidate": {"name": "ai shock", "revenue_change_pct": -12.0},
        "mapping_notes": ["mapped the revenue decline"],
    }
)


def _dataset() -> Any:
    return generate_company(SyntheticCompanyConfig(seed=1001, periods=24))


def _ids() -> dict[str, UUID]:
    return {"run_id": uuid4(), "analysis_id": uuid4(), "company_id": uuid4()}


def _run(model: Any, config: RunConfig, recorder: RunRecorder | None, **ids: UUID) -> tuple[
    Any, RunOutcome
]:
    graph = build_orchestration_graph(
        _dataset,
        model=instrument_model(model, recorder) if recorder is not None else model,
        recorder=recorder,
    )
    return graph, run_graph_compact(graph, config=config, **(ids or _ids()))


def _event_nodes(outcome: RunOutcome) -> list[str]:
    assert outcome.state is not None
    prefix = "node '"
    return [
        str(e.detail)[len(prefix) :].split("'", 1)[0]
        for e in outcome.state.guardrail_events
        if e.rule == "node_execution"
    ]


def test_steps_match_node_executions_and_counters_match_calls() -> None:
    recorder = RunRecorder()
    model = UsageFakeChatModel(usage=(100, 40))
    _, outcome = _run(model, RunConfig(seed=1001), recorder)
    assert outcome.status == "completed"
    steps = recorder.steps
    assert [s.node for s in steps] == _event_nodes(outcome)
    assert [s.seq for s in steps] == list(range(len(steps)))
    assert all(s.status == "ok" for s in steps)
    total_calls = sum(model.calls.values())
    assert total_calls == len(recorder.calls) == 5  # supervisor + four specialists
    assert sum(s.output_summary["llm_calls"] for s in steps) == total_calls
    assert {c.purpose for c in recorder.calls} == {
        "supervisor",
        "financial",
        "market",
        "operational",
        "macro",
    }
    assert outcome.state is not None
    assert outcome.state.counters == RunCounters(
        llm_calls=5, tokens_in=500, tokens_out=200
    )


def test_instrumentation_changes_nothing_but_the_counters() -> None:
    ids = _ids()
    shock = {"name": "p", "revenue_change_pct": -10.0}
    config = RunConfig(seed=1001, scenario_request=ScenarioRequest(kind="params", params=shock))
    _, plain = _run(FakeChatModel(), config, None, **ids)
    _, traced = _run(FakeChatModel(), config, RunRecorder(), **ids)
    assert plain.status == traced.status == "completed"
    assert plain.state is not None and traced.state is not None
    exclude = {"counters"}
    assert plain.state.model_dump(exclude=exclude) == traced.state.model_dump(exclude=exclude)
    assert plain.state.counters == RunCounters()
    assert traced.state.counters.llm_calls == 5


def test_no_llm_configured_records_steps_without_calls() -> None:
    recorder = RunRecorder()
    _, outcome = _run(None, RunConfig(seed=1001), recorder)
    assert outcome.status == "completed"
    assert recorder.calls == () and len(recorder.steps) == len(_event_nodes(outcome))
    assert outcome.state is not None and outcome.state.counters == RunCounters()


def test_pause_and_resume_continue_one_trace_without_loss_or_duplication() -> None:
    recorder = RunRecorder()
    model = UsageFakeChatModel({"scenario": SCENARIO}, usage=(20, 10))
    request = ScenarioRequest(kind="text", text="revenue falls")
    config = RunConfig(seed=1001, scenario_request=request)
    ids = _ids()
    graph, paused = _run(model, config, recorder, **ids)
    assert paused.status == "awaiting_confirmation"
    before_steps, before_calls = recorder.steps, recorder.calls
    assert before_steps[-1].node == "scenario_translator"
    assert before_steps[-1].status == "interrupted"
    assert [c.purpose for c in before_calls][-1] == "scenario_translator"
    assert paused.pending_confirmation is not None

    resumed = resume_graph_compact(
        graph,
        config=config,
        decision={"decision": "confirm", "params": paused.pending_confirmation["params"]},
        **ids,
    )
    assert resumed.status in ("completed", "needs_review")
    steps, calls = recorder.steps, recorder.calls
    assert steps[: len(before_steps)] == before_steps  # nothing rewritten
    assert calls[: len(before_calls)] == before_calls
    assert [s.seq for s in steps] == list(range(len(steps)))  # one contiguous sequence
    assert [c.seq for c in calls] == list(range(len(calls)))
    translator = [s for s in steps if s.node == "scenario_translator"]
    assert [s.status for s in translator] == ["interrupted", "ok"]  # re-executed on resume
    assert steps[len(before_steps)].node == "scenario_translator"
    assert steps[-1].node == "finalize"
    # LangGraph re-runs the translator from the top, so it really calls the model again.
    assert [c.purpose for c in calls].count("scenario_translator") == 2
    assert model.calls["scenario"] == 2
    assert resumed.state is not None
    assert resumed.state.counters.llm_calls == len(calls) == 7
    assert resumed.state.counters.tokens_in == 20 * len(calls)


def test_concurrent_runs_never_share_records() -> None:
    barrier = threading.Barrier(2, timeout=30)

    class Gate(UsageFakeChatModel):
        """Blocks its first call until the other run is also inside a node."""

        waited = False

        def complete(self, *, system: str, user: str) -> str:
            if not self.waited:
                self.waited = True
                barrier.wait()
            return super().complete(system=system, user=user)

    models = {
        "a": Gate(usage=(3, 1), provider="prov-a", model_name="model-a"),
        "b": Gate(usage=(500, 200), provider="prov-b", model_name="model-b"),
    }
    recorders = {key: RunRecorder() for key in models}
    outcomes: dict[str, RunOutcome] = {}
    errors: list[BaseException] = []

    def work(key: str) -> None:
        try:
            outcomes[key] = _run(models[key], RunConfig(seed=1001), recorders[key])[1]
        except BaseException as exc:  # noqa: BLE001 - surfaced by the assertion below
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(key,)) for key in models]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=120)
    assert not errors
    for key, usage in (("a", (3, 1)), ("b", (500, 200))):
        recorder, model = recorders[key], models[key]
        assert {(c.provider, c.model) for c in recorder.calls} == {
            (f"prov-{key}", f"model-{key}")
        }
        assert {(c.tokens_in, c.tokens_out) for c in recorder.calls} == {usage}
        assert len(recorder.calls) == sum(model.calls.values()) == 5
        assert [s.seq for s in recorder.steps] == list(range(len(recorder.steps)))
        state = outcomes[key].state
        assert state is not None
        assert state.counters.tokens_in == usage[0] * 5


def test_a_crashing_node_is_recorded_as_an_error_step(monkeypatch: pytest.MonkeyPatch) -> None:
    def crashing_ml_node() -> Any:
        def ml_anomaly(state: Any) -> Any:
            raise RuntimeError("boom with private detail")

        return ml_anomaly

    monkeypatch.setattr(graph_module, "make_ml_anomaly_node", crashing_ml_node)
    recorder = RunRecorder()
    with pytest.raises(RuntimeError):
        _run(UsageFakeChatModel(), RunConfig(seed=1001), recorder)
    steps = recorder.steps
    assert steps[-1].node == "ml_anomaly"
    assert steps[-1].status == "error"
    assert steps[-1].error == {"type": "RuntimeError"}
    assert all(s.status == "ok" for s in steps[:-1])
    assert [s.node for s in steps[:2]] == ["validate_data", "supervisor"]
