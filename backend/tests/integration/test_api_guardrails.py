"""Stage 4B through the real API: guardrail 13 (run limits) and guardrail 11 (human review).

Background tasks run inside the TestClient request cycle, so a run has finished (or paused) by the
time ``POST`` returns. Models are fakes; the deadline clock is a fake, so nothing sleeps.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from backend.agents.nodes import human_review
from backend.app.services import analyses as analyses_service
from backend.core.config import Settings
from backend.database.models import AgentRun, Analysis, GuardrailEventRow, LLMCall
from backend.observability.run_trace import RunRecorder
from backend.tests.agents.fakes import FakeChatModel, UsageFakeChatModel
from backend.tests.integration.conftest import synthetic_company_body

Headers = Callable[[str], dict[str, str]]


pytestmark = pytest.mark.usefixtures("agent_commentary_on")


@pytest.fixture()
def owner(make_user: Headers) -> dict[str, str]:
    return make_user("owner@example.com")


class Clock:
    def __init__(self) -> None:
        self.now = 5000.0

    def __call__(self) -> float:
        return self.now


def _settings(monkeypatch: pytest.MonkeyPatch, **limits: int) -> None:
    settings = Settings(_env_file=None).model_copy(update=limits)
    monkeypatch.setattr(analyses_service, "get_settings", lambda: settings)


def _model(monkeypatch: pytest.MonkeyPatch, model: Any) -> None:
    monkeypatch.setattr(analyses_service, "get_chat_model", lambda: model)


def _company(client: TestClient, headers: dict[str, str]) -> str:
    response = client.post("/api/v1/companies", json=synthetic_company_body(), headers=headers)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _analyse(client: TestClient, headers: dict[str, str], **body: Any) -> str:
    response = client.post(
        f"/api/v1/companies/{_company(client, headers)}/analyses", json=body, headers=headers
    )
    assert response.status_code == 202, response.text
    return str(response.json()["analysis_id"])


def _status(client: TestClient, headers: dict[str, str], analysis_id: str) -> Any:
    response = client.get(f"/api/v1/analyses/{analysis_id}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _trace(client: TestClient, headers: dict[str, str], analysis_id: str) -> Any:
    response = client.get(f"/api/v1/analyses/{analysis_id}/trace", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


# --- guardrail 13: token budget --------


def test_the_configured_budgets_are_stored_with_the_run(
    api_client: TestClient,
    owner: dict[str, str],
    api_session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _settings(monkeypatch, run_budget_tokens=4321, run_timeout_seconds=77)
    _model(monkeypatch, UsageFakeChatModel(usage=(1, 1)))
    analysis_id = _analyse(api_client, owner)
    assert _status(api_client, owner, analysis_id)["status"] == "completed"
    with api_session_factory() as session:
        config = session.scalars(select(Analysis)).one().config
    assert config["run_config"]["budgets"] == {"tokens": 4321, "timeout_seconds": 77}


def test_the_token_budget_stops_the_run_with_a_structured_error_and_a_partial_trace(
    api_client: TestClient,
    owner: dict[str, str],
    api_session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _settings(monkeypatch, run_budget_tokens=100)
    model = UsageFakeChatModel(usage=(60, 50))  # 110 tokens: the first call overshoots the budget
    _model(monkeypatch, model)
    analysis_id = _analyse(api_client, owner)
    status = _status(api_client, owner, analysis_id)
    assert status["status"] == "failed"
    assert status["error"]["code"] == "GUARDRAIL_BLOCKED"
    assert "token budget exhausted" in status["error"]["message"]
    assert status["error"]["details"]["rule"] == "token_budget"
    assert status["error"]["details"]["tokens_used"] == 110
    assert sum(model.calls.values()) == 1  # no further provider call was started
    trace = _trace(api_client, owner, analysis_id)
    assert len(trace["llm_calls"]) == 1  # accumulated usage preserved
    assert trace["usage"]["tokens_in"] == 60 and trace["usage"]["tokens_out"] == 50
    assert trace["steps"][-1]["status"] == "error"
    stops = [e for e in trace["guardrail_events"] if e["rule"] == "token_budget"]
    assert len(stops) == 1 and stops[0]["severity"] == "block" and stops[0]["action"] == "fail_run"
    seqs = [e["seq"] for e in trace["guardrail_events"]]
    assert seqs == list(range(len(seqs)))  # the stop took the next free seq


def test_a_budget_that_is_not_reached_changes_nothing(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _settings(monkeypatch, run_budget_tokens=1_000_000)
    _model(monkeypatch, UsageFakeChatModel(usage=(100, 40)))
    analysis_id = _analyse(api_client, owner)
    status = _status(api_client, owner, analysis_id)
    assert status["status"] == "completed" and status["error"] is None
    events = _trace(api_client, owner, analysis_id)["guardrail_events"]
    assert not [e for e in events if e["rule"] in ("token_budget", "run_timeout")]


def test_providers_without_usage_are_never_blocked_and_never_given_invented_usage(
    api_client: TestClient,
    owner: dict[str, str],
    api_session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _settings(monkeypatch, run_budget_tokens=1)  # would stop immediately if any usage were invented
    _model(monkeypatch, FakeChatModel())  # reports no usage
    analysis_id = _analyse(api_client, owner)
    assert _status(api_client, owner, analysis_id)["status"] == "completed"
    with api_session_factory() as session:
        calls = session.scalars(select(LLMCall)).all()
    assert calls and all(c.tokens_in is None and c.tokens_out is None for c in calls)


# --- guardrail 13: execution timeout --------


def test_the_timeout_stops_the_run_before_the_next_node_with_a_structured_error(
    api_client: TestClient,
    owner: dict[str, str],
    api_session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _settings(monkeypatch, run_timeout_seconds=30)
    _model(monkeypatch, UsageFakeChatModel())
    clock = Clock()

    class SteppingModel(UsageFakeChatModel):
        """The first call takes 31 'seconds': the deadline passes while a node is running."""

        def complete_with_usage(self, *, system: str, user: str) -> Any:
            clock.now += 31
            return super().complete_with_usage(system=system, user=user)

    _model(monkeypatch, SteppingModel())
    monkeypatch.setattr(
        analyses_service, "RunRecorder", lambda **limits: RunRecorder(**limits, clock=clock)
    )
    analysis_id = _analyse(api_client, owner)
    status = _status(api_client, owner, analysis_id)
    assert status["status"] == "failed"
    assert status["error"]["code"] == "GUARDRAIL_BLOCKED"
    assert status["error"]["details"]["rule"] == "run_timeout"
    assert "run time limit of 30s" in status["error"]["message"]
    trace = _trace(api_client, owner, analysis_id)
    ok_steps = [s["node"] for s in trace["steps"] if s["status"] == "ok"]
    assert "finalize" not in [s["node"] for s in trace["steps"]]  # no node started after the stop
    assert trace["steps"][-1]["status"] == "error" and trace["steps"][-1]["node"] not in ok_steps
    stops = [e for e in trace["guardrail_events"] if e["rule"] == "run_timeout"]
    assert len(stops) == 1 and stops[0]["action"] == "fail_run"
    with api_session_factory() as session:
        assert session.scalars(select(AgentRun)).one().status == "failed"


def test_waiting_for_a_scenario_confirmation_does_not_use_the_run_deadline(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _settings(monkeypatch, run_timeout_seconds=60)
    candidate = {"name": "AI revenue shock", "revenue_change_pct": -12.0}
    _model(
        monkeypatch,
        FakeChatModel(
            responses={"scenario": json.dumps({"candidate": candidate, "mapping_notes": ["m"]})}
        ),
    )
    clock = Clock()
    monkeypatch.setattr(
        analyses_service, "RunRecorder", lambda **limits: RunRecorder(**limits, clock=clock)
    )
    analysis_id = _analyse(
        api_client, owner, scenario={"mode": "text", "text": "Revenue drops about 12 percent"}
    )
    status = _status(api_client, owner, analysis_id)
    assert status["pending_scenario_id"]
    clock.now += 7 * 86_400  # the user takes a week to confirm
    confirmed = api_client.post(
        f"/api/v1/scenarios/{status['pending_scenario_id']}/confirm", headers=owner
    )
    assert confirmed.status_code == 200, confirmed.text
    final = _status(api_client, owner, analysis_id)
    assert final["status"] in ("completed", "needs_review") and final["error"] is None


# --- guardrail 11 --------


def test_a_run_flagged_for_review_says_so_and_why(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(human_review, "COMPOSITE_REVIEW_THRESHOLD", 0.0)
    _model(monkeypatch, UsageFakeChatModel())
    analysis_id = _analyse(api_client, owner)
    status = _status(api_client, owner, analysis_id)
    assert status["status"] == "needs_review"
    assert status["composite_score"] is not None  # scores are untouched by the review
    events = _trace(api_client, owner, analysis_id)["guardrail_events"]
    (review,) = [e for e in events if e["rule"] == "human_review"]
    assert review["action"] == "human_review" and review["severity"] == "degrade"
    assert "composite_score_above_85" in review["detail"]
    assert "agent disagreement not evaluable" in review["detail"]


def test_a_clean_run_is_not_flagged(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _model(monkeypatch, UsageFakeChatModel())
    analysis_id = _analyse(api_client, owner)
    assert _status(api_client, owner, analysis_id)["status"] == "completed"
    events = _trace(api_client, owner, analysis_id)["guardrail_events"]
    assert not [e for e in events if e["rule"] == "human_review"]


def test_a_budget_stop_is_a_failure_not_a_review(
    api_client: TestClient,
    owner: dict[str, str],
    api_session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # G13 ends the run by exception before finalize, so G11 never runs and nothing is "reviewed".
    monkeypatch.setattr(human_review, "COMPOSITE_REVIEW_THRESHOLD", 0.0)
    _settings(monkeypatch, run_budget_tokens=10)
    _model(monkeypatch, UsageFakeChatModel(usage=(10, 10)))
    analysis_id = _analyse(api_client, owner)
    assert _status(api_client, owner, analysis_id)["status"] == "failed"
    with api_session_factory() as session:
        rules = set(session.scalars(select(GuardrailEventRow.rule)).all())
    assert "token_budget" in rules and "human_review" not in rules
