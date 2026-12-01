"""Phase 9 M4-C1: scenario translation + guardrail node tests (approved roster).

C1 scope only: node-level behaviour against the real frozen scenario engine —
no graph routing and no interrupt (those are C2/C3). Both nodes are raw
control nodes (self-auditing, ``supervisor_gate`` convention), so unit calls
against partial ``GraphState`` dicts are the correct isolation level for this
checkpoint. Clamp/reject parity is asserted through the real engine, never
re-implemented.
"""

from __future__ import annotations

import json
from typing import Any, Literal
from uuid import UUID, uuid4

import pytest
from langgraph.types import Command

from backend.agents import prompts
from backend.agents.graph import build_orchestration_graph
from backend.agents.graph_state import GraphState
from backend.agents.nodes.scenario import (
    guardrail_scenario_bounds,
    make_scenario_translator_node,
)
from backend.agents.runner import run_graph_compact
from backend.agents.state import (
    GuardrailEvent,
    RiskState,
    RunConfig,
    RunStatus,
    ScenarioRequest,
    ValidatedScenario,
)
from backend.core.errors import AppError, ErrorCode
from backend.data_engine.contracts import CompanyDataset, SyntheticCompanyConfig
from backend.data_engine.ingest.synthetic import generate_company
from backend.simulation.scenarios import (
    FIELD_BOUNDS,
    SHOCK_FIELDS,
    ScenarioOrigin,
    validate_params,
)
from backend.tests.agents.fakes import FakeChatModel

RequestKind = Literal["none", "text", "params"]


def _state(
    *,
    kind: RequestKind = "none",
    text: str | None = None,
    params: dict[str, Any] | None = None,
    status: RunStatus = "running",
    scenario: ValidatedScenario | None = None,
    events: list[GuardrailEvent] | None = None,
) -> GraphState:
    state: GraphState = {
        "config": RunConfig(
            scenario_request=ScenarioRequest(kind=kind, text=text, params=params)
        ),
        "status": status,
    }
    if scenario is not None:
        state["scenario"] = scenario
    if events is not None:
        state["guardrail_events"] = events
    return state


def _candidate_dict(**overrides: Any) -> dict[str, Any]:
    candidate: dict[str, Any] = {
        "name": "Revenue contraction",
        "horizon_months": 12,
        "ramp_months": 3,
        "revenue_change_pct": -10.0,
    }
    candidate.update(overrides)
    return {
        "candidate": candidate,
        "mapping_notes": ["mapped the stated revenue decline"],
    }


def _candidate_json(**overrides: Any) -> str:
    return json.dumps(_candidate_dict(**overrides))


def _echo_confirm(payload: dict[str, Any], *args: Any, **kwargs: Any) -> dict[str, Any]:
    """Stand-in for ``interrupt``: a human who confirms exactly what was shown."""
    return {"decision": "confirm", "params": payload["params"]}


def _stored_form_scenario() -> ValidatedScenario:
    """A canonical stored scenario produced by the real engine."""
    validated = validate_params(
        {"name": "canonical", "revenue_change_pct": -10.0},
        origin=ScenarioOrigin.FORM,
    )
    return ValidatedScenario(
        params=validated.params.model_dump(),
        provenance="form",
        mapping_notes=list(validated.mapping_notes),
    )


def _domain(update: dict[str, Any]) -> GuardrailEvent:
    events = update["guardrail_events"]
    assert len(events) == 2, "expected exactly lifecycle + one domain event"
    return events[1]


# --- translator: request kinds ---------------------------------------------


def test_none_request_returns_no_scenario_and_skips_llm() -> None:
    model = FakeChatModel(responses={"scenario": _candidate_json()})
    node = make_scenario_translator_node(model)
    update = node(_state(kind="none"))
    assert "scenario" not in update
    assert model.calls == {}
    assert [(e.seq, e.rule, e.action) for e in update["guardrail_events"]] == [
        (0, "node_execution", "executed")
    ]


def test_params_request_validates_without_llm() -> None:
    model = FakeChatModel()
    node = make_scenario_translator_node(model)
    update = node(
        _state(kind="params", params={"name": "Structured pass", "revenue_change_pct": 10.0})
    )
    assert model.calls == {}
    scenario: ValidatedScenario = update["scenario"]
    assert set(scenario.model_dump()) == {"params", "provenance", "mapping_notes"}
    assert scenario.provenance == "form"  # FD-3: params validate directly
    assert scenario.params["name"] == "Structured pass"
    assert scenario.params["revenue_change_pct"] == 10.0
    assert scenario.params["cogs_change_pct"] == 0.0  # frozen schema default filled
    assert len(update["guardrail_events"]) == 1  # lifecycle only


def test_params_request_clamps_within_engine_limit() -> None:
    node = make_scenario_translator_node(FakeChatModel())
    update = node(
        _state(kind="params", params={"name": "clamp", "revenue_change_pct": 55.0})
    )
    # 55.0 sits within 1.25x of the 50.0 bound -> frozen engine clamps, not rejects.
    assert update["scenario"].params["revenue_change_pct"] == 50.0


def test_params_out_of_range_blocks_on_first_attempt() -> None:
    node = make_scenario_translator_node(FakeChatModel())
    update = node(
        _state(kind="params", params={"name": "reject", "revenue_change_pct": -500.0})
    )
    assert "scenario" not in update
    domain = _domain(update)
    assert (domain.severity, domain.rule, domain.action) == (
        "block",
        "scenario_validation",
        "denied",
    )
    assert ErrorCode.SCENARIO_OUT_OF_BOUNDS in domain.detail
    assert "-500" not in domain.detail  # sanitized: raw values never recorded


def test_params_schema_violation_blocks() -> None:
    node = make_scenario_translator_node(FakeChatModel())
    update = node(_state(kind="params", params={"name": "x", "mystery_field": 1}))
    assert "scenario" not in update
    domain = _domain(update)
    assert domain.severity == "block"
    assert ErrorCode.VALIDATION_ERROR in domain.detail
    assert "mystery_field" not in domain.detail


def test_params_missing_payload_degrades_without_llm_call() -> None:
    model = FakeChatModel()
    node = make_scenario_translator_node(model)
    update = node(_state(kind="params", params=None))
    assert "scenario" not in update
    assert model.calls == {}
    domain = _domain(update)
    assert (domain.severity, domain.rule, domain.action) == (
        "degrade",
        "scenario_translation",
        "degraded",
    )


# --- translator: model-mediated (text) path --------------------------------


def test_text_request_translates_via_model_protocol(monkeypatch: pytest.MonkeyPatch) -> None:
    model = FakeChatModel(responses={"scenario": _candidate_json()})
    node = make_scenario_translator_node(model)
    monkeypatch.setattr("backend.agents.nodes.scenario.interrupt", _echo_confirm)
    update = node(_state(kind="text", text="Revenue will fall 10% next quarter"))
    scenario: ValidatedScenario = update["scenario"]
    assert scenario.provenance == "ai"  # AI origin forces confirmation later (FD-3)
    assert scenario.params["name"] == "Revenue contraction"
    assert scenario.params["revenue_change_pct"] == -10.0
    assert scenario.mapping_notes == ["mapped the stated revenue decline"]
    assert model.calls == {"scenario": 1}
    # lifecycle + the scenario_confirm "confirmed" record (one domain event)
    assert [e.rule for e in update["guardrail_events"]] == ["node_execution", "scenario_confirm"]
    assert update["guardrail_events"][1].action == "confirmed"


def test_text_missing_request_degrades_without_llm_call() -> None:
    model = FakeChatModel(responses={"scenario": _candidate_json()})
    node = make_scenario_translator_node(model)
    update = node(_state(kind="text", text=None))
    assert "scenario" not in update
    assert model.calls == {}
    domain = _domain(update)
    assert domain.severity == "degrade"


def test_provider_unavailable_degrades_without_retry() -> None:
    model = FakeChatModel(fail_for={"scenario"})
    node = make_scenario_translator_node(model)
    update = node(_state(kind="text", text="cut opex by 5%"))
    assert "scenario" not in update
    assert model.calls == {"scenario": 1}  # ProviderUnavailable is non-retryable
    domain = _domain(update)
    assert (domain.severity, domain.action) == ("degrade", "degraded")
    assert "provider unavailable" in domain.detail


def test_malformed_output_retries_bounded_then_degrades() -> None:
    model = FakeChatModel(
        responses={
            "scenario": ["not json at all", '{"candidate": 42}', "still not json"]
        }
    )
    node = make_scenario_translator_node(model)
    update = node(_state(kind="text", text="any request"))
    assert "scenario" not in update
    assert model.calls == {"scenario": 3}  # initial attempt + _MAX_OUTPUT_RETRIES
    domain = _domain(update)
    assert (domain.severity, domain.rule, domain.action) == (
        "degrade",
        "scenario_translation",
        "degraded",
    )
    assert "malformed output" in domain.detail


def test_malformed_output_recovers_on_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    model = FakeChatModel(responses={"scenario": ["garbage first", _candidate_json()]})
    node = make_scenario_translator_node(model)
    monkeypatch.setattr("backend.agents.nodes.scenario.interrupt", _echo_confirm)
    update = node(_state(kind="text", text="any request"))
    assert update["scenario"].provenance == "ai"
    assert model.calls == {"scenario": 2}
    # no degrade/block on success: lifecycle + the "confirmed" record only
    assert [e.rule for e in update["guardrail_events"]] == ["node_execution", "scenario_confirm"]


def test_invalid_candidate_retries_bounded_then_blocks() -> None:
    # Valid candidate shape, out-of-bounds payload -> engine rejection each try.
    model = FakeChatModel(
        responses={"scenario": _candidate_json(revenue_change_pct=-500.0)}
    )
    node = make_scenario_translator_node(model)
    update = node(_state(kind="text", text="a truly enormous revenue collapse"))
    assert "scenario" not in update
    assert model.calls == {"scenario": 3}
    domain = _domain(update)
    assert (domain.severity, domain.rule, domain.action) == (
        "block",
        "scenario_validation",
        "denied",
    )
    assert ErrorCode.SCENARIO_OUT_OF_BOUNDS in domain.detail
    assert "bounded retries" in domain.detail
    assert "-500" not in domain.detail  # sanitized: raw values never recorded


def test_fatal_invariant_propagates(monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(candidate: Any) -> Any:
        del candidate
        raise AppError(ErrorCode.RUN_STATE_INVALID, "invariant violated")

    monkeypatch.setattr("backend.agents.nodes.scenario.validate_candidate", _boom)
    node = make_scenario_translator_node(
        FakeChatModel(responses={"scenario": _candidate_json()})
    )
    with pytest.raises(AppError) as excinfo:
        node(_state(kind="text", text="any request"))
    assert excinfo.value.code == ErrorCode.RUN_STATE_INVALID


def test_failed_status_short_circuits_translator() -> None:
    model = FakeChatModel(responses={"scenario": _candidate_json()})
    node = make_scenario_translator_node(model)
    update = node(_state(kind="text", text="any request", status="failed"))
    assert "scenario" not in update
    assert model.calls == {}
    assert len(update["guardrail_events"]) == 1


# --- guardrail: deterministic bounds re-check ------------------------------


def test_guardrail_verifies_canonical_scenario() -> None:
    update = guardrail_scenario_bounds(_state(scenario=_stored_form_scenario()))
    assert "scenario" not in update  # guardrail never writes the field (not owner)
    events = update["guardrail_events"]
    assert [(e.seq, e.rule, e.severity, e.action) for e in events] == [
        (0, "node_execution", "info", "executed"),
        (1, "scenario_bounds", "info", "executed"),
    ]
    assert "verified" in events[1].detail


def test_guardrail_accepts_ai_provenance() -> None:
    stored = _stored_form_scenario().model_copy(update={"provenance": "ai"})
    update = guardrail_scenario_bounds(_state(scenario=stored))
    assert update["guardrail_events"][1].severity == "info"


def test_guardrail_blocks_tampered_out_of_bounds() -> None:
    stored = _stored_form_scenario()
    tampered_params = dict(stored.params)
    tampered_params["revenue_change_pct"] = 9999.0
    tampered = ValidatedScenario(
        params=tampered_params, provenance="form", mapping_notes=[]
    )
    update = guardrail_scenario_bounds(_state(scenario=tampered))
    domain = _domain(update)
    assert (domain.severity, domain.rule, domain.action) == (
        "block",
        "scenario_bounds",
        "denied",
    )
    assert ErrorCode.SCENARIO_OUT_OF_BOUNDS in domain.detail
    assert "9999" not in domain.detail  # sanitized: raw values never recorded


def test_guardrail_blocks_drifted_clampable_params() -> None:
    # 55.0 would be clamped to 50.0 by the engine, so a stored 55.0 is not
    # reproducible -> drift is a block record, not a silent rewrite.
    stored = _stored_form_scenario()
    drifted_params = dict(stored.params)
    drifted_params["revenue_change_pct"] = 55.0
    drifted = ValidatedScenario(params=drifted_params, provenance="form", mapping_notes=[])
    update = guardrail_scenario_bounds(_state(scenario=drifted))
    domain = _domain(update)
    assert (domain.severity, domain.rule) == ("block", "scenario_bounds")
    assert "not reproducible" in domain.detail


def test_guardrail_without_scenario_is_lifecycle_only() -> None:
    update = guardrail_scenario_bounds(_state(kind="none"))
    assert [(e.seq, e.rule) for e in update["guardrail_events"]] == [(0, "node_execution")]


def test_failed_status_short_circuits_guardrail() -> None:
    update = guardrail_scenario_bounds(
        _state(scenario=_stored_form_scenario(), status="failed")
    )
    assert len(update["guardrail_events"]) == 1
    assert update["guardrail_events"][0].rule == "node_execution"


# --- audit seq allocation against committed state --------------------------


def test_seq_is_contiguous_against_committed_events() -> None:
    committed = [
        GuardrailEvent(
            seq=0, rule="node_execution", severity="info", action="executed", detail="a"
        ),
        GuardrailEvent(
            seq=1, rule="node_execution", severity="info", action="executed", detail="b"
        ),
    ]
    node = make_scenario_translator_node(FakeChatModel())
    failing = node(
        _state(kind="params", params={"name": "x", "revenue_change_pct": -500.0}, events=committed)
    )
    assert [e.seq for e in failing["guardrail_events"]] == [2, 3]  # lifecycle + block

    guardrail = guardrail_scenario_bounds(
        _state(scenario=_stored_form_scenario(), events=committed)
    )
    assert [e.seq for e in guardrail["guardrail_events"]] == [2, 3]


# --- prompt contract -------------------------------------------------------


def test_scenario_prompt_registered_and_schema_frozen() -> None:
    system = prompts.scenario_translator_system()
    assert system.startswith("You are the scenario translator")
    assert "scenario_translator" in prompts.PROMPT_HASHES
    assert prompts.PROMPT_HASHES["scenario_translator"] != prompts.PROMPT_HASHES["supervisor"]
    # Frozen schema fields are all named in the prompt.
    for field in SHOCK_FIELDS:
        assert field in system
    for name_field in ("name", "horizon_months", "ramp_months"):
        assert name_field in system
    # Bounds drift guard: the prompt's ranges must match FIELD_BOUNDS exactly.
    for field, (lower, upper) in FIELD_BOUNDS.items():
        needle = f"{field} >= {lower}" if upper is None else f"{field} in [{lower}, {upper}]"
        assert needle in system, f"prompt bound missing for {field}: {needle}"


def test_scenario_user_turn_passes_request_as_data() -> None:
    assert prompts.scenario_translator_user(text="cut costs") == "Scenario request: cut costs"


def test_existing_prompt_content_preserved() -> None:
    expected = {"version", "supervisor", "scenario_translator"} | {
        f"specialist:{agent}"
        for agent in ("financial", "market", "operational", "macro")
    }
    assert expected <= set(prompts.PROMPT_HASHES)
    assert "Do not invent data or numbers." in prompts.supervisor_system()


# --- C3: scenario_confirm interrupt lifecycle ------------------------------
# These tests drive the real compiled orchestration graph (MemorySaver
# checkpointer, thread_id = run_id) through the interrupt / Command(resume=)
# confirmation cycle. ``run_graph_compact`` is intentionally not used here:
# it performs a single ``graph.invoke`` and cannot surface an interrupt.


def _c3_dataset() -> CompanyDataset:
    return generate_company(SyntheticCompanyConfig(seed=1001, periods=24))


def _c3_config(
    kind: str = "text",
    text: str | None = "cut costs",
    params: dict[str, Any] | None = None,
) -> RunConfig:
    return RunConfig(
        include_ml=False,
        seed=1001,
        scenario_request=ScenarioRequest(kind=kind, text=text, params=params),
    )


def _c3_initial_state(config: RunConfig) -> dict[str, Any]:
    seed = RiskState(
        run_id=uuid4(), analysis_id=uuid4(), company_id=uuid4(), config=config
    )
    return {name: getattr(seed, name) for name in RiskState.model_fields}


def _c3_model() -> FakeChatModel:
    return FakeChatModel(responses={"scenario": _candidate_json()})


def _c3_graph(model: FakeChatModel | None = None) -> Any:
    return build_orchestration_graph(lambda: _c3_dataset(), model=model or _c3_model())


def _confirm_shown(paused: dict[str, Any]) -> Command:
    """Resume as a human who confirms exactly the candidate the interrupt showed."""
    return Command(
        resume={"decision": "confirm", "params": paused["__interrupt__"][0].value["params"]}
    )


def _c3_invoke(
    graph: Any,
    state: dict[str, Any],
    thread_id: UUID,
    input: Any = None,
) -> dict[str, Any]:
    return graph.invoke(
        input if input is not None else state,
        {"configurable": {"thread_id": str(thread_id)}},
    )


# --- interrupt surfacing ---------------------------------------------------


def test_interrupt_surfaced_for_ai_text_request() -> None:
    graph = _c3_graph()
    thread_id = uuid4()
    paused = _c3_invoke(graph, _c3_initial_state(_c3_config()), thread_id)
    assert "__interrupt__" in paused
    assert paused["__interrupt__"][0].value["type"] == "scenario_confirm"
    assert paused.get("scenario") is None


def test_interrupt_payload_shows_the_validated_candidate() -> None:
    graph = _c3_graph()
    thread_id = uuid4()
    paused = _c3_invoke(graph, _c3_initial_state(_c3_config()), thread_id)
    payload = paused["__interrupt__"][0].value
    assert set(payload) == {"type", "params", "provenance", "mapping_notes", "clamped"}
    assert payload["type"] == "scenario_confirm"
    assert payload["provenance"] == "ai"
    assert payload["params"]["name"] == "Revenue contraction"
    assert payload["params"]["revenue_change_pct"] == -10.0
    assert payload["mapping_notes"] == ["mapped the stated revenue decline"]
    assert payload["clamped"] == []


# --- no-interrupt paths ----------------------------------------------------


def test_no_interrupt_for_params_request() -> None:
    graph = _c3_graph()
    thread_id = uuid4()
    result = _c3_invoke(
        graph,
        _c3_initial_state(
            _c3_config(kind="params", text=None, params={"name": "x", "revenue_change_pct": -10.0})
        ),
        thread_id,
    )
    assert "__interrupt__" not in result
    validated = RiskState.model_validate(result)
    assert validated.status == "completed"
    assert validated.scenario is not None
    assert validated.scenario.provenance == "form"


def test_no_interrupt_for_none_request() -> None:
    graph = _c3_graph()
    thread_id = uuid4()
    result = _c3_invoke(
        graph, _c3_initial_state(_c3_config(kind="none", text=None)), thread_id
    )
    assert "__interrupt__" not in result
    validated = RiskState.model_validate(result)
    assert validated.status == "completed"
    assert validated.scenario is None


# --- confirm / cancel resume lifecycle ------------------------------------


def test_resume_confirm_commits_scenario() -> None:
    graph = _c3_graph()
    thread_id = uuid4()
    paused = _c3_invoke(graph, _c3_initial_state(_c3_config()), thread_id)
    assert "__interrupt__" in paused

    resumed = _c3_invoke(graph, {}, thread_id, input=_confirm_shown(paused))
    assert "__interrupt__" not in resumed
    validated = RiskState.model_validate(resumed)
    assert validated.status == "completed"
    assert validated.scenario is not None
    assert validated.scenario.provenance == "ai"
    assert validated.scenario.params["name"] == "Revenue contraction"


def test_resume_cancel_does_not_commit_scenario() -> None:
    graph = _c3_graph()
    thread_id = uuid4()
    paused = _c3_invoke(graph, _c3_initial_state(_c3_config()), thread_id)
    assert "__interrupt__" in paused

    resumed = _c3_invoke(graph, {}, thread_id, input=Command(resume="cancel"))
    assert "__interrupt__" not in resumed
    validated = RiskState.model_validate(resumed)
    assert validated.status == "completed"
    assert validated.scenario is None


def test_resume_requires_same_thread_id() -> None:
    graph = _c3_graph()
    thread_a = uuid4()
    thread_b = uuid4()
    _c3_invoke(graph, _c3_initial_state(_c3_config()), thread_a)

    # Resuming on a different thread has no pending interrupt for this graph:
    # it starts a fresh run and completes normally (no scenario requested in
    # the new initial state — kind defaults to text but the state is empty).
    resumed = _c3_invoke(
        graph, {}, thread_b, input=Command(resume={"decision": "confirm", "params": {}})
    )
    assert "__interrupt__" not in resumed


# --- guardrail events -------------------------------------------------------


def test_guardrail_events_after_confirm() -> None:
    graph = _c3_graph()
    thread_id = uuid4()
    paused = _c3_invoke(graph, _c3_initial_state(_c3_config()), thread_id)
    resumed = _c3_invoke(graph, {}, thread_id, input=_confirm_shown(paused))
    validated = RiskState.model_validate(resumed)
    events = validated.guardrail_events
    # scenario_translator: lifecycle (no domain event on success — C2 convention)
    assert any(
        e.rule == "node_execution" and "scenario_translator" in e.detail for e in events
    )
    # guardrail_scenario_bounds: lifecycle + verified domain
    assert any(
        e.rule == "scenario_bounds" and e.action == "executed" for e in events
    )


def test_guardrail_events_after_cancel() -> None:
    graph = _c3_graph()
    thread_id = uuid4()
    _c3_invoke(graph, _c3_initial_state(_c3_config()), thread_id)
    resumed = _c3_invoke(graph, {}, thread_id, input=Command(resume="cancel"))
    validated = RiskState.model_validate(resumed)
    events = validated.guardrail_events
    # scenario_translator: lifecycle + scenario_confirm(domain, cancelled)
    assert any(
        e.rule == "scenario_confirm" and e.action == "cancelled" for e in events
    )
    # No scenario written, so guardrail_scenario_bounds is lifecycle-only
    # (node_execution, not a scenario_bounds domain event).
    assert any(
        e.rule == "node_execution" and "guardrail_scenario_bounds" in e.detail
        for e in events
    )


# --- bounds node after confirm / cancel ------------------------------------


def test_bounds_node_verifies_confirmed_scenario() -> None:
    graph = _c3_graph()
    thread_id = uuid4()
    paused = _c3_invoke(graph, _c3_initial_state(_c3_config()), thread_id)
    resumed = _c3_invoke(graph, {}, thread_id, input=_confirm_shown(paused))
    validated = RiskState.model_validate(resumed)
    events = validated.guardrail_events
    bounds = [e for e in events if e.rule == "scenario_bounds"]
    assert len(bounds) == 1  # verified domain event (lifecycle is node_execution)
    assert bounds[0].severity == "info"
    assert bounds[0].action == "executed"
    assert "verified" in bounds[0].detail


def test_bounds_node_lifecycle_only_after_cancel() -> None:
    graph = _c3_graph()
    thread_id = uuid4()
    _c3_invoke(graph, _c3_initial_state(_c3_config()), thread_id)
    resumed = _c3_invoke(graph, {}, thread_id, input=Command(resume="cancel"))
    validated = RiskState.model_validate(resumed)
    events = validated.guardrail_events
    # No scenario_bounds domain event after cancel (no scenario to re-check);
    # only the node_execution lifecycle event.
    assert not any(e.rule == "scenario_bounds" for e in events)
    assert any(
        e.rule == "node_execution" and "guardrail_scenario_bounds" in e.detail
        for e in events
    )


# --- finalize ----------------------------------------------------------------


def test_finalize_completes_after_confirm() -> None:
    graph = _c3_graph()
    thread_id = uuid4()
    paused = _c3_invoke(graph, _c3_initial_state(_c3_config()), thread_id)
    resumed = _c3_invoke(graph, {}, thread_id, input=_confirm_shown(paused))
    validated = RiskState.model_validate(resumed)
    assert validated.status == "completed"


def test_finalize_completes_after_cancel() -> None:
    graph = _c3_graph()
    thread_id = uuid4()
    _c3_invoke(graph, _c3_initial_state(_c3_config()), thread_id)
    resumed = _c3_invoke(graph, {}, thread_id, input=Command(resume="cancel"))
    validated = RiskState.model_validate(resumed)
    assert validated.status == "completed"


# --- invalid resume / isolation --------------------------------------------


def test_invalid_resume_value_raises() -> None:
    graph = _c3_graph()
    thread_id = uuid4()
    _c3_invoke(graph, _c3_initial_state(_c3_config()), thread_id)
    with pytest.raises(ValueError, match="unexpected scenario_confirm resume value"):
        _c3_invoke(graph, {}, thread_id, input=Command(resume="garbage"))


def test_c2_params_still_completes_in_one_invoke() -> None:
    # C2 compatibility: params/form requests validate directly, no interrupt,
    # and complete through run_graph_compact in a single invoke.
    graph = _c3_graph()
    outcome = run_graph_compact(
        graph,
        run_id=uuid4(),
        analysis_id=uuid4(),
        company_id=uuid4(),
        config=_c3_config(
            kind="params", text=None, params={"name": "x", "revenue_change_pct": -10.0}
        ),
    )
    assert outcome.status == "completed"
    assert outcome.state is not None
    assert outcome.state.scenario is not None


def test_text_without_llm_degrades_without_interrupt() -> None:
    graph = build_orchestration_graph(lambda: _c3_dataset(), model=None)
    thread_id = uuid4()
    result = _c3_invoke(graph, _c3_initial_state(_c3_config()), thread_id)
    assert "__interrupt__" not in result
    validated = RiskState.model_validate(result)
    assert validated.status == "completed"
    assert validated.scenario is None  # degraded, nothing committed


def test_text_invalid_candidate_blocks_without_interrupt() -> None:
    model = FakeChatModel(responses={"scenario": _candidate_json(revenue_change_pct=-500.0)})
    graph = _c3_graph(model=model)
    thread_id = uuid4()
    result = _c3_invoke(graph, _c3_initial_state(_c3_config()), thread_id)
    assert "__interrupt__" not in result
    validated = RiskState.model_validate(result)
    assert validated.status == "completed"
    assert validated.scenario is None  # blocked, nothing committed
    assert any(
        e.rule == "scenario_validation" and e.action == "denied"
        for e in validated.guardrail_events
    )


