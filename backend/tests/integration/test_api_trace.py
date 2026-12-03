"""M8 P1 step 6: persisted agent steps and LLM calls behind ``GET /analyses/{id}/trace``.

The analysis runs in the background task, which ``TestClient`` executes before the
POST returns. LLMs are fakes, or the real OpenAI-compatible adapter over a patched
``httpx.post`` (no network).
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from backend.agents import graph as graph_module
from backend.agents import llm
from backend.agents.llm import OpenAICompatChatModel
from backend.app.services import analyses as analyses_service
from backend.database.models import AgentRun, AgentStep, Analysis, Explanation, LLMCall
from backend.tests.agents.fakes import (
    FakeChatModel,
    UsageFakeChatModel,
    _default_response,
    tag_from_system,
)
from backend.tests.integration.conftest import synthetic_company_body

Headers = Callable[[str], dict[str, str]]
pytestmark = pytest.mark.usefixtures("agent_commentary_on")


SCENARIO_TEXT = "PRIVATE-SCENARIO-TEXT revenue drops about 12%"
SCENARIO = json.dumps(
    {
        "candidate": {"name": "ai shock", "revenue_change_pct": -12.0},
        "mapping_notes": ["mapped the revenue decline"],
    }
)


@pytest.fixture()
def owner(make_user: Headers) -> dict[str, str]:
    return make_user("owner@example.com")


def _use_model(monkeypatch: pytest.MonkeyPatch, model: Any) -> None:
    monkeypatch.setattr(analyses_service, "get_chat_model", lambda: model)


def _analyse(client: TestClient, headers: dict[str, str], **body: Any) -> str:
    company = client.post("/api/v1/companies", json=synthetic_company_body(), headers=headers)
    assert company.status_code == 201, company.text
    accepted = client.post(
        f"/api/v1/companies/{company.json()['id']}/analyses", json=body, headers=headers
    )
    assert accepted.status_code == 202, accepted.text
    return str(accepted.json()["analysis_id"])


def _trace(client: TestClient, headers: dict[str, str], analysis_id: str) -> Any:
    response = client.get(f"/api/v1/analyses/{analysis_id}/trace", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _run_id(factory: sessionmaker[Session], analysis_id: str) -> uuid.UUID:
    with factory() as session:
        run = session.scalars(
            select(AgentRun).where(AgentRun.analysis_id == uuid.UUID(analysis_id))
        ).one()
        return run.id


def _rows(factory: sessionmaker[Session], model: Any, run_id: uuid.UUID) -> list[dict[str, Any]]:
    with factory() as session:
        rows = session.scalars(
            select(model).where(model.agent_run_id == run_id).order_by(model.seq)
        ).all()
        columns = [c.name for c in model.__table__.columns if c.name != "created_at"]
        return [{name: getattr(row, name) for name in columns} for row in rows]


# --- steps, calls, usage ------------------------------------------------------------------


def test_trace_returns_persisted_steps_calls_and_usage(
    api_client: TestClient,
    owner: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    api_session_factory: sessionmaker[Session],
) -> None:
    model = UsageFakeChatModel(usage=(100, 40))
    _use_model(monkeypatch, model)
    analysis_id = _analyse(api_client, owner)
    trace = _trace(api_client, owner, analysis_id)
    run_id = _run_id(api_session_factory, analysis_id)
    step_rows = _rows(api_session_factory, AgentStep, run_id)
    call_rows = _rows(api_session_factory, LLMCall, run_id)

    assert trace["run"]["status"] == "completed"
    assert [s["seq"] for s in trace["steps"]] == list(range(len(step_rows)))
    assert [s["node"] for s in trace["steps"]] == [r["node"] for r in step_rows]
    assert trace["steps"][0]["node"] == "validate_data"
    assert trace["steps"][-1]["node"] == "finalize"
    for step in trace["steps"]:
        assert set(step) == {"seq", "node", "agent", "status", "input_summary",
                             "output_summary", "tool_calls", "latency_ms", "error"}
        assert step["status"] == "ok" and step["tool_calls"] == []
        assert isinstance(step["latency_ms"], int)
    agents = {s["node"]: s["agent"] for s in trace["steps"]}
    assert agents["supervisor"] == "supervisor" and agents["aggregator"] is None

    assert len(trace["llm_calls"]) == len(call_rows) == sum(model.calls.values()) == 5
    for call in trace["llm_calls"]:
        assert (call["provider"], call["model"], call["status"]) == (
            "fake-provider",
            "fake-model-1",
            "ok",
        )
        assert (call["tokens_in"], call["tokens_out"]) == (100, 40)
    assert trace["usage"] == {
        "instrumented": True,
        "steps": len(step_rows),
        "steps_failed": 0,
        "llm_calls": 5,
        "llm_calls_failed": 0,
        "calls_without_usage": 0,
        "tokens_in": 500,
        "tokens_out": 200,
        "llm_latency_ms": sum(c["latency_ms"] for c in trace["llm_calls"]),
    }
    with api_session_factory() as session:
        run = session.get(AgentRun, run_id)
        assert run is not None and run.final_state is not None
        counters = run.final_state["counters"]
    assert (counters["llm_calls"], counters["tokens_in"], counters["tokens_out"]) == (5, 500, 200)
    assert all(r["cost_estimate"] is None for r in call_rows)  # never estimated


def test_missing_usage_is_reported_as_unknown_not_zero_tokens(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _use_model(monkeypatch, FakeChatModel())  # reports no usage at all
    trace = _trace(api_client, owner, _analyse(api_client, owner))
    assert len(trace["llm_calls"]) == 5
    assert all(c["tokens_in"] is None and c["tokens_out"] is None for c in trace["llm_calls"])
    assert all(c["provider"] is None for c in trace["llm_calls"])
    usage = trace["usage"]
    assert (usage["llm_calls"], usage["calls_without_usage"]) == (5, 5)
    assert (usage["tokens_in"], usage["tokens_out"]) == (0, 0)


def test_without_an_llm_steps_are_still_recorded(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _use_model(monkeypatch, None)
    trace = _trace(api_client, owner, _analyse(api_client, owner))
    assert trace["llm_calls"] == [] and trace["usage"]["llm_calls"] == 0
    assert trace["usage"]["instrumented"] is True and trace["steps"]


def test_provider_errors_are_recorded_per_call(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _use_model(monkeypatch, FakeChatModel(fail_for={"financial", "market"}))
    trace = _trace(api_client, owner, _analyse(api_client, owner))
    failed = [c for c in trace["llm_calls"] if c["status"] == "error"]
    assert sorted(c["purpose"] for c in failed) == ["financial", "market"]
    assert trace["usage"]["llm_calls_failed"] == 2
    assert trace["run"]["status"] == "completed"  # specialists degrade, the run goes on


# --- pause / resume -----------------------------------------------------------------------


def test_pause_and_resume_keep_one_continuous_trace(
    api_client: TestClient,
    owner: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    api_session_factory: sessionmaker[Session],
) -> None:
    _use_model(monkeypatch, UsageFakeChatModel({"scenario": SCENARIO}, usage=(20, 10)))
    analysis_id = _analyse(
        api_client, owner, scenario={"mode": "text", "text": SCENARIO_TEXT}
    )
    status = api_client.get(f"/api/v1/analyses/{analysis_id}", headers=owner).json()
    assert status["status"] == "running" and status["pending_scenario_id"]
    run_id = _run_id(api_session_factory, analysis_id)
    paused_steps = _rows(api_session_factory, AgentStep, run_id)
    paused_calls = _rows(api_session_factory, LLMCall, run_id)
    assert paused_steps[-1]["node"] == "scenario_translator"
    assert paused_steps[-1]["status"] == "interrupted"
    paused_trace = _trace(api_client, owner, analysis_id)
    assert paused_trace["run"]["status"] == "awaiting_confirmation"
    assert len(paused_trace["steps"]) == len(paused_steps)

    confirmed = api_client.post(
        f"/api/v1/scenarios/{status['pending_scenario_id']}/confirm", headers=owner
    )
    assert confirmed.status_code == 200, confirmed.text
    steps = _rows(api_session_factory, AgentStep, run_id)
    calls = _rows(api_session_factory, LLMCall, run_id)
    assert steps[: len(paused_steps)] == paused_steps  # rows saved at the pause are untouched
    assert calls[: len(paused_calls)] == paused_calls
    assert [s["seq"] for s in steps] == list(range(len(steps)))
    assert [c["seq"] for c in calls] == list(range(len(calls)))
    assert [s["status"] for s in steps if s["node"] == "scenario_translator"] == [
        "interrupted",
        "ok",
    ]
    assert steps[-1]["node"] == "finalize"
    trace = _trace(api_client, owner, analysis_id)
    assert trace["run"]["status"] == "completed"
    assert [c["purpose"] for c in trace["llm_calls"]].count("scenario_translator") == 1
    assert trace["usage"]["llm_calls"] == len(calls) == 6


# --- failure paths ------------------------------------------------------------------------


def test_a_crashed_run_keeps_its_partial_trace(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def crashing_ml_node() -> Any:
        def ml_anomaly(state: Any) -> Any:
            raise RuntimeError("boom")

        return ml_anomaly

    monkeypatch.setattr(graph_module, "make_ml_anomaly_node", crashing_ml_node)
    _use_model(monkeypatch, UsageFakeChatModel())
    analysis_id = _analyse(api_client, owner)
    status = api_client.get(f"/api/v1/analyses/{analysis_id}", headers=owner).json()
    assert status["status"] == "failed"
    assert status["error"]["code"] == "INTERNAL_ERROR"
    trace = _trace(api_client, owner, analysis_id)
    assert trace["run"]["status"] == "failed"
    assert trace["steps"][-1]["node"] == "ml_anomaly"
    assert trace["steps"][-1]["status"] == "error"
    assert trace["steps"][-1]["error"] == {"type": "RuntimeError"}
    assert all(s["status"] == "ok" for s in trace["steps"][:-1])
    assert len(trace["llm_calls"]) == 5  # made before the crash, all persisted
    assert trace["usage"]["steps_failed"] == 1


def test_a_trace_write_failure_never_leaves_the_run_running(
    api_client: TestClient,
    owner: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    api_session_factory: sessionmaker[Session],
) -> None:
    def broken_save(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(analyses_service, "save_trace", broken_save)
    _use_model(monkeypatch, UsageFakeChatModel())
    analysis_id = _analyse(api_client, owner)
    status = api_client.get(f"/api/v1/analyses/{analysis_id}", headers=owner).json()
    assert status["status"] == "failed"
    assert status["error"]["message"] == "the run finished but its results could not be saved"
    with api_session_factory() as session:
        run = session.get(AgentRun, _run_id(api_session_factory, analysis_id))
        assert run is not None and run.status == "failed" and run.ended_at is not None


# --- privacy ------------------------------------------------------------------------------


def test_prompts_scenario_text_responses_and_keys_are_never_persisted(
    api_client: TestClient,
    owner: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    api_session_factory: sessionmaker[Session],
) -> None:
    """The real adapter (patched transport) end to end, then a scan of every stored row."""
    api_key = "sk-test-PRIVATE-KEY-0123456789"
    seen: list[str] = []

    def fake_post(url: str, **kwargs: Any) -> httpx.Response:
        messages = kwargs["json"]["messages"]
        system, user = messages[0]["content"], messages[1]["content"]
        seen.extend([system, user])
        tag = tag_from_system(system)
        text = SCENARIO if tag == "scenario" else _default_response(tag)
        seen.append(text)
        body = {
            "choices": [{"message": {"content": text}}],
            "usage": {"prompt_tokens": 50, "completion_tokens": 20},
        }
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))

    monkeypatch.setattr(llm.httpx, "post", fake_post)
    _use_model(
        monkeypatch,
        OpenAICompatChatModel(
            base_url="http://llm.test/v1", api_key=api_key, model="glm-test", provider="glm"
        ),
    )
    analysis_id = _analyse(
        api_client, owner, scenario={"mode": "text", "text": SCENARIO_TEXT}
    )
    scenario_id = api_client.get(f"/api/v1/analyses/{analysis_id}", headers=owner).json()[
        "pending_scenario_id"
    ]
    confirm = api_client.post(f"/api/v1/scenarios/{scenario_id}/confirm", headers=owner)
    assert confirm.status_code == 200, confirm.text
    run_id = _run_id(api_session_factory, analysis_id)
    stored = json.dumps(
        _rows(api_session_factory, AgentStep, run_id) + _rows(api_session_factory, LLMCall, run_id),
        default=str,
    )
    trace = json.dumps(_trace(api_client, owner, analysis_id))
    for secret in [api_key, SCENARIO_TEXT, "PRIVATE-SCENARIO-TEXT", "llm.test", *seen]:
        assert secret not in stored
        assert secret not in trace
    calls = _rows(api_session_factory, LLMCall, run_id)
    assert {(c["provider"], c["model"], c["tokens_in"], c["tokens_out"]) for c in calls} == {
        ("glm", "glm-test", 50, 20)
    }
    assert all(len(c["prompt_sha"]) == 64 and len(c["response_sha"]) == 64 for c in calls)


# --- access -------------------------------------------------------------------------------


def test_trace_is_owner_only(
    api_client: TestClient, owner: dict[str, str], make_user: Headers
) -> None:
    analysis_id = _analyse(api_client, owner)
    intruder = make_user("intruder@example.com")
    path = f"/api/v1/analyses/{analysis_id}/trace"
    foreign = api_client.get(path, headers=intruder)
    assert foreign.status_code == 404
    assert foreign.json()["error"]["code"] == "NOT_FOUND"
    assert api_client.get(path).status_code == 401
    for bad in ("not-a-uuid", str(uuid.uuid4())):
        response = api_client.get(f"/api/v1/analyses/{bad}/trace", headers=owner)
        assert response.status_code == 404


def test_runs_stored_before_instrumentation_fall_back_to_derived_steps(
    api_client: TestClient, owner: dict[str, str], api_session_factory: sessionmaker[Session]
) -> None:
    analysis_id = _analyse(api_client, owner)
    run_id = _run_id(api_session_factory, analysis_id)
    with api_session_factory() as session:  # as if written before migration 0005
        for model in (AgentStep, LLMCall):
            for row in session.scalars(select(model).where(model.agent_run_id == run_id)):
                session.delete(row)
        session.commit()
    trace = _trace(api_client, owner, analysis_id)
    assert trace["usage"]["instrumented"] is False
    assert trace["steps"][0]["node"] == "validate_data" and trace["steps"][-1]["node"] == "finalize"
    assert all(s["status"] == "ok" and s["latency_ms"] is None for s in trace["steps"])
    assert trace["llm_calls"] == []


def test_company_deletion_removes_steps_calls_and_explanations(
    api_client: TestClient,
    owner: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    api_session_factory: sessionmaker[Session],
) -> None:
    _use_model(monkeypatch, UsageFakeChatModel())
    analysis_id = _analyse(api_client, owner)
    with api_session_factory() as session:
        analysis = session.get(Analysis, uuid.UUID(analysis_id))
        assert analysis is not None
        company_id = analysis.company_id
        session.add(
            Explanation(
                analysis_id=analysis.id, layer="deterministic", payload={"k": 1}, caveats=[]
            )
        )
        session.commit()
        assert (session.scalar(select(func.count()).select_from(AgentStep)) or 0) > 0
        assert session.scalar(select(func.count()).select_from(LLMCall)) == 5
    deleted = api_client.delete(f"/api/v1/companies/{company_id}", headers=owner)
    assert deleted.status_code == 204
    with api_session_factory() as session:
        for model in (AgentStep, LLMCall, Explanation):
            assert session.scalar(select(func.count()).select_from(model)) == 0
