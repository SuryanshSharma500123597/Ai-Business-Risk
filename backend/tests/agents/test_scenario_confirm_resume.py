"""Phase D: scenario_confirm pause/resume contract and the runner's paused outcome.

LangGraph resumes an interrupted node by re-running it from the top; the
translator reuses the candidate it showed instead of calling the model again.
These tests use a model that returns a DIFFERENT valid candidate on every call
(the existing C3 tests use a constant model, which would hide a second call) and
that can be made to fail after the pause.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID, uuid4

import pytest

from backend.agents.graph import _state_model_allowlist, build_orchestration_graph
from backend.agents.llm import ProviderUnavailable
from backend.agents.nodes.scenario import (
    ConfirmationDecision,
    confirmation_payload,
    parse_confirmation,
)
from backend.agents.runner import resume_graph_compact, run_graph_compact
from backend.agents.state import RiskState, RunConfig, ScenarioRequest
from backend.core.errors import AppError, ErrorCode
from backend.data_engine.ingest.synthetic import SyntheticCompanyConfig, generate_company
from backend.observability.run_trace import RunRecorder, TokenBudgetExceeded, instrument_model
from backend.simulation.scenarios import ScenarioOrigin, validate_params
from backend.tests.agents.fakes import UsageFakeChatModel, tag_from_system


class DriftingModel:
    """A chat model whose scenario translation changes on every call.

    Only the scenario translator prompt gets an answer; every other agent sees
    an unavailable provider (so specialists degrade deterministically).
    """

    def __init__(self) -> None:
        self.scenario_calls = 0  # successful translations
        self.attempts = 0  # every scenario translator call, failed ones included
        self.failure: str | None = None  # "unavailable" | "malformed" | "out_of_bounds"

    def complete(self, *, system: str, user: str) -> str:
        del user
        if tag_from_system(system) != "scenario":
            raise ProviderUnavailable("only the scenario translator is scripted")
        self.attempts += 1
        if self.failure == "unavailable":
            raise ProviderUnavailable("provider down")
        if self.failure == "malformed":
            return "not json"
        if self.failure == "out_of_bounds":
            return json.dumps({"candidate": {"name": "x", "revenue_change_pct": -500.0}})
        self.scenario_calls += 1
        return json.dumps(
            {
                "candidate": {
                    "name": f"ai shock {self.scenario_calls}",
                    "revenue_change_pct": -5.0 * self.scenario_calls,
                },
                "mapping_notes": [f"translation {self.scenario_calls}"],
            }
        )


def _dataset() -> Any:
    return generate_company(SyntheticCompanyConfig(seed=1001, periods=24))


def _text_config() -> RunConfig:
    return RunConfig(seed=1001, scenario_request=ScenarioRequest(kind="text", text="revenue falls"))


def _ids() -> dict[str, UUID]:
    return {"run_id": uuid4(), "analysis_id": uuid4(), "company_id": uuid4()}


def _start(model: DriftingModel) -> tuple[Any, dict[str, UUID], Any]:
    graph = build_orchestration_graph(dataset_factory=_dataset, model=model)
    ids = _ids()
    outcome = run_graph_compact(graph, config=_text_config(), **ids)
    return graph, ids, outcome


# --- runner: a paused run is a normal outcome --------------------------------------


def test_run_graph_compact_reports_awaiting_confirmation() -> None:
    _, _, outcome = _start(DriftingModel())
    assert outcome.status == "awaiting_confirmation"
    assert outcome.error is None
    assert outcome.state is not None
    assert outcome.state.status == "running"  # RiskState statuses are unchanged
    assert outcome.state.scenario is None  # nothing committed before confirmation
    payload = outcome.pending_confirmation
    assert payload is not None and payload["type"] == "scenario_confirm"
    assert payload["params"]["name"] == "ai shock 1"
    assert payload["params"]["revenue_change_pct"] == -5.0
    assert payload["mapping_notes"] == ["translation 1"]


def test_confirm_commits_the_shown_scenario_not_the_retranslation() -> None:
    model = DriftingModel()
    graph, ids, paused = _start(model)
    shown = paused.pending_confirmation["params"]
    resumed = resume_graph_compact(
        graph,
        config=_text_config(),
        decision={"decision": "confirm", "params": shown},
        **ids,
    )
    assert model.attempts == 1  # the resumed node reused the shown candidate
    assert resumed.status == "completed"
    state = resumed.state
    assert state is not None and state.scenario is not None
    assert state.scenario.params["name"] == "ai shock 1"  # what the human saw
    assert state.scenario.params["revenue_change_pct"] == -5.0
    assert state.scenario.provenance == "ai"
    assert state.scenario.mapping_notes == ["translation 1"]
    confirm = [e for e in state.guardrail_events if e.rule == "scenario_confirm"]
    assert len(confirm) == 1 and confirm[0].action == "confirmed"
    assert confirm[0].detail == "confirmed scenario committed"
    assert state.stress_comparison is not None  # the confirmed scenario was stress-tested
    assert state.verification is not None and state.verification.passed is True


def test_confirm_can_echo_mapping_notes() -> None:
    graph, ids, paused = _start(DriftingModel())
    payload = paused.pending_confirmation
    resumed = resume_graph_compact(
        graph,
        config=_text_config(),
        decision={
            "decision": "confirm",
            "params": payload["params"],
            "mapping_notes": payload["mapping_notes"],
        },
        **ids,
    )
    assert resumed.state is not None and resumed.state.scenario is not None
    assert resumed.state.scenario.mapping_notes == ["translation 1"]


def test_cancel_commits_nothing_and_skips_stress() -> None:
    model = DriftingModel()
    graph, ids, _ = _start(model)
    model.failure = "unavailable"
    resumed = resume_graph_compact(graph, config=_text_config(), decision="cancel", **ids)
    assert resumed.status == "completed"
    assert model.attempts == 1
    state = resumed.state
    assert state is not None
    assert state.scenario is None
    assert state.stress_comparison is None
    assert any(
        e.rule == "scenario_confirm" and e.action == "cancelled" for e in state.guardrail_events
    )


def test_confirmed_params_out_of_bounds_are_blocked() -> None:
    graph, ids, paused = _start(DriftingModel())
    bad = dict(paused.pending_confirmation["params"], revenue_change_pct=-500.0)
    resumed = resume_graph_compact(
        graph, config=_text_config(), decision={"decision": "confirm", "params": bad}, **ids
    )
    state = resumed.state
    assert state is not None
    assert state.scenario is None
    blocks = [e for e in state.guardrail_events if e.rule == "scenario_confirm"]
    assert len(blocks) == 1 and (blocks[0].severity, blocks[0].action) == ("block", "denied")


def test_bare_confirm_is_rejected() -> None:
    graph, ids, _ = _start(DriftingModel())
    with pytest.raises(ValueError, match="must echo the confirmed params"):
        resume_graph_compact(graph, config=_text_config(), decision="confirm", **ids)


def _shown(paused: Any) -> dict[str, Any]:
    params: dict[str, Any] = paused.pending_confirmation["params"]
    return params


def _confirm(graph: Any, ids: dict[str, UUID], params: dict[str, Any]) -> Any:
    return resume_graph_compact(
        graph, config=_text_config(), decision={"decision": "confirm", "params": params}, **ids
    )


@pytest.mark.parametrize("failure", ["unavailable", "malformed", "out_of_bounds"])
def test_failing_model_after_the_pause_does_not_drop_the_confirmed_scenario(
    failure: str,
) -> None:
    model = DriftingModel()
    graph, ids, paused = _start(model)
    model.failure = failure
    resumed = _confirm(graph, ids, _shown(paused))
    assert model.attempts == 1  # no call on resume
    assert resumed.status == "completed"
    state = resumed.state
    assert state is not None and state.scenario is not None
    assert state.scenario.params["name"] == "ai shock 1"
    assert state.stress_comparison is not None
    assert state.mitigations
    assert state.verification is not None and state.verification.passed is True
    assert not [e for e in state.guardrail_events if e.rule == "scenario_translation"]


def test_confirmed_params_may_differ_from_the_shown_candidate() -> None:
    graph, ids, paused = _start(DriftingModel())
    edited = dict(_shown(paused), revenue_change_pct=-7.0)
    state = _confirm(graph, ids, edited).state
    assert state is not None and state.scenario is not None
    assert state.scenario.params["revenue_change_pct"] == -7.0
    assert state.scenario.mapping_notes == []  # the notes describe other params
    confirm = [e for e in state.guardrail_events if e.rule == "scenario_confirm"]
    assert "differs from the translated candidate" in confirm[0].detail


def test_two_paused_runs_on_one_graph_keep_their_own_candidates() -> None:
    model = DriftingModel()
    graph, first_ids, first = _start(model)
    second_ids = _ids()
    second = run_graph_compact(graph, config=_text_config(), **second_ids)
    assert second.status == "awaiting_confirmation"
    for ids, paused, name in (
        (second_ids, second, "ai shock 2"),
        (first_ids, first, "ai shock 1"),
    ):
        state = _confirm(graph, ids, _shown(paused)).state
        assert state is not None and state.scenario is not None
        assert state.scenario.params["name"] == name
        assert state.scenario.mapping_notes == [f"translation {name[-1]}"]
    assert model.attempts == 2  # one per run


def test_a_rejected_resume_value_keeps_the_candidate() -> None:
    """LangGraph replays the first resume value, so a later valid decision raises the
    same error; the replay must still not call the model again."""
    model = DriftingModel()
    graph, ids, paused = _start(model)
    model.failure = "unavailable"
    with pytest.raises(ValueError, match="must echo the confirmed params"):
        resume_graph_compact(graph, config=_text_config(), decision="confirm", **ids)
    with pytest.raises(ValueError, match="must echo the confirmed params"):
        _confirm(graph, ids, _shown(paused))
    assert model.attempts == 1


# --- token budget ------------------------------------------------------------------

#: Tokens per call, and the calls the graph makes before the translator
#: (supervisor and four specialists).
_PER_CALL = 30
_CALLS_BEFORE_TRANSLATOR = 5


def _budgeted(budget: int) -> tuple[Any, UsageFakeChatModel, RunRecorder]:
    recorder = RunRecorder(token_budget=budget)
    model = UsageFakeChatModel(
        {"scenario": json.dumps({"candidate": {"name": "p", "revenue_change_pct": -12.0}})},
        usage=(20, 10),
    )
    graph = build_orchestration_graph(
        _dataset, model=instrument_model(model, recorder), recorder=recorder
    )
    return graph, model, recorder


def test_budget_used_up_by_the_translation_does_not_stop_the_confirmation() -> None:
    graph, model, recorder = _budgeted(_CALLS_BEFORE_TRANSLATOR * _PER_CALL + 1)
    ids = _ids()
    paused = run_graph_compact(graph, config=_text_config(), **ids)
    assert paused.status == "awaiting_confirmation"
    with pytest.raises(TokenBudgetExceeded):
        recorder.check_token_budget()  # nothing is left for another call
    state = _confirm(graph, ids, _shown(paused)).state
    assert state is not None and state.scenario is not None
    assert state.stress_comparison is not None
    assert model.calls["scenario"] == 1


def test_budget_used_up_before_a_candidate_exists_still_stops_the_run() -> None:
    graph, model, _ = _budgeted(_CALLS_BEFORE_TRANSLATOR * _PER_CALL)
    with pytest.raises(TokenBudgetExceeded):
        run_graph_compact(graph, config=_text_config(), **_ids())
    assert "scenario" not in model.calls


def test_resume_without_pending_confirmation_raises() -> None:
    graph = build_orchestration_graph(dataset_factory=_dataset, model=DriftingModel())
    with pytest.raises(AppError) as exc:
        resume_graph_compact(
            graph, config=_text_config(), decision="cancel", **_ids()
        )
    assert exc.value.code == ErrorCode.RUN_STATE_INVALID


def test_resume_after_completion_raises() -> None:
    graph, ids, paused = _start(DriftingModel())
    resume_graph_compact(graph, config=_text_config(), decision="cancel", **ids)
    with pytest.raises(AppError) as exc:
        resume_graph_compact(graph, config=_text_config(), decision="cancel", **ids)
    assert exc.value.code == ErrorCode.RUN_STATE_INVALID


# --- parse_confirmation / payload units --------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("cancel", ConfirmationDecision("cancel")),
        ({"decision": "cancel"}, ConfirmationDecision("cancel")),
        (
            {"decision": "confirm", "params": {"name": "x"}},
            ConfirmationDecision("confirm", {"name": "x"}, None),
        ),
        (
            {"decision": "confirm", "params": {"name": "x"}, "mapping_notes": ["n"]},
            ConfirmationDecision("confirm", {"name": "x"}, ["n"]),
        ),
    ],
)
def test_parse_confirmation_accepts(value: Any, expected: ConfirmationDecision) -> None:
    assert parse_confirmation(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "confirm",
        "garbage",
        None,
        {"decision": "confirm"},
        {"decision": "confirm", "params": "not a dict"},
        {"decision": "confirm", "params": {}, "extra": 1},
        {"decision": "confirm", "params": {}, "mapping_notes": "not a list"},
        {"decision": "maybe", "params": {}},
    ],
)
def test_parse_confirmation_rejects(value: Any) -> None:
    with pytest.raises(ValueError):
        parse_confirmation(value)


def test_confirmation_payload_shape() -> None:
    validated = validate_params(
        {"name": "x", "revenue_change_pct": -10.0},
        origin=ScenarioOrigin.AI,
        mapping_notes=["note"],
    )
    payload = confirmation_payload(validated)
    assert payload == {
        "type": "scenario_confirm",
        "params": validated.params.model_dump(mode="json"),
        "provenance": "ai",
        "mapping_notes": ["note"],
        "clamped": [],
    }
    json.dumps(payload)  # JSON-serializable, ready for an API response


# --- checkpointer allowlist -----------------------------------------------------------


def test_checkpointer_allowlist_covers_every_state_model() -> None:
    allowlist = _state_model_allowlist()
    names = {name for _, name in allowlist}
    assert {"RiskState", "RunConfig", "GuardrailEvent", "ValidatedScenario"} <= names
    assert all(module == "backend.agents.state" for module, _ in allowlist)


def test_paused_state_round_trips_through_the_checkpointer() -> None:
    graph, ids, _ = _start(DriftingModel())
    snapshot = graph.get_state({"configurable": {"thread_id": str(ids["run_id"])}})
    restored = RiskState.model_validate(dict(snapshot.values))
    assert restored.config.scenario_request.kind == "text"
    assert restored.composite is not None
    assert snapshot.next == ("scenario_translator",)
