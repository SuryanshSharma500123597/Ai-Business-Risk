"""M8 P1 step 4: scenarios added to an existing analysis, and safe confirm/cancel.

A standalone scenario never re-runs or changes the analysis; confirming or
cancelling any scenario is one conditional UPDATE, so a repeated or concurrent
request gets 409 instead of acting twice.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.services import analyses as analyses_service
from backend.app.services.analyses import AnalysisRunner, AnalysisService
from backend.core.errors import AppError
from backend.database.models import (
    AgentRun,
    Analysis,
    AuditLog,
    GuardrailEventRow,
    RiskAssessment,
    RiskFactor,
    Scenario,
)
from backend.tests.agents.fakes import FakeChatModel
from backend.tests.integration.conftest import synthetic_company_body

Headers = Callable[[str], dict[str, str]]
PARAMS = {"name": "rev shock", "revenue_change_pct": -10.0}


@pytest.fixture()
def owner(make_user: Headers) -> dict[str, str]:
    return make_user("owner@example.com")


@pytest.fixture()
def translator(monkeypatch: pytest.MonkeyPatch) -> FakeChatModel:
    model = FakeChatModel(
        responses={
            "scenario": json.dumps(
                {
                    "candidate": {"name": "AI shock", "revenue_change_pct": -12.0},
                    "mapping_notes": ["mapped the revenue decline"],
                }
            )
        }
    )
    monkeypatch.setattr(analyses_service, "get_chat_model", lambda: model)
    return model


@pytest.fixture()
def resumes(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """Records every resume the API schedules (standalone scenarios must schedule none)."""
    calls: list[Any] = []
    real = AnalysisRunner.resume

    def record(self: AnalysisRunner, analysis_id: Any, decision: Any, factory: Any) -> None:
        calls.append(decision)
        real(self, analysis_id, decision, factory)

    monkeypatch.setattr(AnalysisRunner, "resume", record)
    return calls


def _completed_analysis(client: TestClient, headers: dict[str, str]) -> str:
    company = client.post("/api/v1/companies", json=synthetic_company_body(), headers=headers)
    accepted = client.post(
        f"/api/v1/companies/{company.json()['id']}/analyses", json={}, headers=headers
    ).json()
    status = client.get(f"/api/v1/analyses/{accepted['analysis_id']}", headers=headers).json()
    assert status["status"] == "completed"
    return str(accepted["analysis_id"])


def _add(client: TestClient, headers: dict[str, str], analysis_id: str, **body: Any) -> Any:
    return client.post(f"/api/v1/analyses/{analysis_id}/scenarios", json=body, headers=headers)


def _snapshot(factory: sessionmaker[Session], analysis_id: str) -> dict[str, Any]:
    """Everything an added scenario must never change."""
    aid = uuid.UUID(analysis_id)
    with factory() as session:
        analysis = session.get(Analysis, aid)
        assert analysis is not None
        runs = session.scalars(select(AgentRun).where(AgentRun.analysis_id == aid)).all()
        run_ids = [r.id for r in runs]
        return {
            "analysis": (
                analysis.status,
                str(analysis.finished_at),
                analysis.error,
                analysis.input_snapshot,
                analysis.config,
            ),
            "runs": [(r.id, r.status, json.dumps(r.final_state, sort_keys=True)) for r in runs],
            "events": [
                (e.seq, e.rule, e.action)
                for e in session.scalars(
                    select(GuardrailEventRow).where(GuardrailEventRow.agent_run_id.in_(run_ids))
                )
            ],
            "assessments": [
                (r.dimension, r.score, json.dumps(r.metric_scores, sort_keys=True))
                for r in session.scalars(
                    select(RiskAssessment).where(RiskAssessment.analysis_id == aid)
                )
            ],
            "factors": [
                (f.formula_id, f.value, f.score)
                for f in session.scalars(select(RiskFactor).where(RiskFactor.analysis_id == aid))
            ],
            "run_scenarios": [
                (s.id, s.status)
                for s in session.scalars(
                    select(Scenario).where(Scenario.analysis_id == aid, Scenario.origin == "run")
                )
            ],
        }


# --- creation -----------------------------------------------------------------------------------


def test_params_scenario_matches_api_md_and_leaves_the_analysis_untouched(
    api_client: TestClient, owner: dict[str, str], api_session_factory: sessionmaker[Session]
) -> None:
    analysis_id = _completed_analysis(api_client, owner)
    before = _snapshot(api_session_factory, analysis_id)
    response = _add(api_client, owner, analysis_id, mode="params", params=PARAMS)
    assert response.status_code == 201, response.text
    body = response.json()
    assert set(body) == {"scenario_id", "validated_params", "clamped"}
    assert body["validated_params"]["revenue_change_pct"] == -10.0 and body["clamped"] == []
    assert _snapshot(api_session_factory, analysis_id) == before
    with api_session_factory() as session:
        row = session.get(Scenario, uuid.UUID(body["scenario_id"]))
        assert row is not None
        assert (row.origin, row.type, row.status) == ("standalone", "form", "validated")


def test_text_scenario_awaits_confirmation_then_confirm_runs_nothing(
    api_client: TestClient,
    owner: dict[str, str],
    translator: FakeChatModel,
    resumes: list[Any],
    api_session_factory: sessionmaker[Session],
) -> None:
    analysis_id = _completed_analysis(api_client, owner)
    before = _snapshot(api_session_factory, analysis_id)
    response = _add(api_client, owner, analysis_id, mode="text", text="revenue falls 12%")
    assert response.status_code == 201, response.text
    body = response.json()
    assert set(body) == {"scenario_id", "translated_params", "mapping_notes", "status"}
    assert body["status"] == "awaiting_confirmation"
    assert body["translated_params"]["revenue_change_pct"] == -12.0
    assert body["mapping_notes"] == ["mapped the revenue decline"]
    confirm = api_client.post(f"/api/v1/scenarios/{body['scenario_id']}/confirm", headers=owner)
    assert confirm.status_code == 200, confirm.text
    assert confirm.json() == {
        "scenario_id": body["scenario_id"],
        "validated_params": body["translated_params"],
        "clamped": [],
    }
    assert resumes == []  # a standalone scenario resumes no run
    assert _snapshot(api_session_factory, analysis_id) == before
    with api_session_factory() as session:
        row = session.get(Scenario, uuid.UUID(body["scenario_id"]))
        assert row is not None and (row.origin, row.type, row.status) == (
            "standalone",
            "ai",
            "validated",
        )


def test_text_scenario_cancel(
    api_client: TestClient, owner: dict[str, str], translator: FakeChatModel, resumes: list[Any]
) -> None:
    analysis_id = _completed_analysis(api_client, owner)
    scenario_id = _add(api_client, owner, analysis_id, mode="text", text="revenue falls").json()[
        "scenario_id"
    ]
    cancelled = api_client.post(f"/api/v1/scenarios/{scenario_id}/cancel", headers=owner)
    assert cancelled.status_code == 200
    assert cancelled.json() == {"scenario_id": scenario_id, "status": "cancelled"}
    assert resumes == []
    again = api_client.post(f"/api/v1/scenarios/{scenario_id}/confirm", headers=owner)
    assert again.status_code == 409


def test_text_without_llm_is_refused_clearly(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    analysis_id = _completed_analysis(api_client, owner)
    response = _add(api_client, owner, analysis_id, mode="text", text="revenue falls")
    assert response.status_code == 409
    assert "no LLM is configured" in response.json()["error"]["message"]


def test_text_with_unavailable_provider_is_409_without_a_row(
    api_client: TestClient,
    owner: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    api_session_factory: sessionmaker[Session],
) -> None:
    model = FakeChatModel(fail_for={"scenario"})  # configured, but the provider fails
    monkeypatch.setattr(analyses_service, "get_chat_model", lambda: model)
    analysis_id = _completed_analysis(api_client, owner)
    before = _snapshot(api_session_factory, analysis_id)
    response = _add(api_client, owner, analysis_id, mode="text", text="revenue falls")
    assert response.status_code == 409, response.text
    error = response.json()["error"]
    assert error["code"] == "RUN_STATE_INVALID"
    assert "unavailable right now" in error["message"]
    with api_session_factory() as session:
        rows = session.scalars(
            select(Scenario).where(Scenario.analysis_id == uuid.UUID(analysis_id))
        ).all()
        assert rows == []
    assert _snapshot(api_session_factory, analysis_id) == before


def test_rejected_translation_is_422_with_the_engine_code(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    model = FakeChatModel(
        responses={
            "scenario": json.dumps(
                {"candidate": {"name": "x", "revenue_change_pct": -500.0}, "mapping_notes": []}
            )
        }
    )
    monkeypatch.setattr(analyses_service, "get_chat_model", lambda: model)
    analysis_id = _completed_analysis(api_client, owner)
    response = _add(api_client, owner, analysis_id, mode="text", text="revenue collapses")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "SCENARIO_OUT_OF_BOUNDS"


@pytest.mark.parametrize(
    "body",
    [
        {"mode": "params"},
        {"mode": "text"},
        {"mode": "params", "params": PARAMS, "text": "x"},
        {"mode": "preset", "preset_id": "rate_shock"},  # api.md: text | params only
    ],
)
def test_body_must_match_the_mode(
    api_client: TestClient, owner: dict[str, str], body: dict[str, Any]
) -> None:
    analysis_id = _completed_analysis(api_client, owner)
    response = api_client.post(
        f"/api/v1/analyses/{analysis_id}/scenarios", json=body, headers=owner
    )
    assert response.status_code == 422


def test_out_of_bounds_params_are_rejected_without_a_row(
    api_client: TestClient, owner: dict[str, str], api_session_factory: sessionmaker[Session]
) -> None:
    analysis_id = _completed_analysis(api_client, owner)
    bad = {"name": "x", "revenue_change_pct": -500.0}
    response = _add(api_client, owner, analysis_id, mode="params", params=bad)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "SCENARIO_OUT_OF_BOUNDS"
    with api_session_factory() as session:
        standalone = session.scalars(select(Scenario).where(Scenario.origin == "standalone"))
        assert standalone.all() == []


def test_only_finished_analyses_accept_scenarios(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    company = api_client.post("/api/v1/companies", json=synthetic_company_body(), headers=owner)
    with monkeypatch.context() as m:
        m.setattr(AnalysisRunner, "start", lambda self, *a, **k: None)  # stays pending
        pending = api_client.post(
            f"/api/v1/companies/{company.json()['id']}/analyses", json={}, headers=owner
        ).json()["analysis_id"]
    response = _add(api_client, owner, pending, mode="params", params=PARAMS)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "RUN_STATE_INVALID"
    api_client.post(f"/api/v1/analyses/{pending}/cancel", headers=owner)
    cancelled = _add(api_client, owner, pending, mode="params", params=PARAMS)
    assert cancelled.status_code == 409


def test_other_users_get_404(
    api_client: TestClient, owner: dict[str, str], make_user: Headers, translator: FakeChatModel
) -> None:
    analysis_id = _completed_analysis(api_client, owner)
    scenario_id = _add(api_client, owner, analysis_id, mode="text", text="revenue falls").json()[
        "scenario_id"
    ]
    intruder = make_user("intruder@example.com")
    assert _add(api_client, intruder, analysis_id, mode="params", params=PARAMS).status_code == 404
    for action in ("confirm", "cancel"):
        url = f"/api/v1/scenarios/{scenario_id}/{action}"
        assert api_client.post(url, headers=intruder).status_code == 404
    owner_confirm = api_client.post(f"/api/v1/scenarios/{scenario_id}/confirm", headers=owner)
    assert owner_confirm.status_code == 200


# --- duplicate-request safety (both origins) ---------------------------------------------


def test_stale_request_cannot_confirm_twice(
    api_client: TestClient,
    owner: dict[str, str],
    translator: FakeChatModel,
    api_session_factory: sessionmaker[Session],
) -> None:
    """A request that read the scenario before another request confirmed it must lose:
    the guard is the conditional UPDATE, not the earlier status check."""
    analysis_id = _completed_analysis(api_client, owner)
    scenario_id = _add(api_client, owner, analysis_id, mode="text", text="revenue falls").json()[
        "scenario_id"
    ]
    with api_session_factory() as stale_session:
        service = AnalysisService(stale_session)
        stale = stale_session.get(Scenario, uuid.UUID(scenario_id))
        analysis = stale_session.get(Analysis, uuid.UUID(analysis_id))
        assert stale is not None and analysis is not None
        assert stale.status == "awaiting_confirmation"
        winner = api_client.post(f"/api/v1/scenarios/{scenario_id}/confirm", headers=owner)
        assert winner.status_code == 200
        assert stale.status == "awaiting_confirmation"  # this request still sees the old state
        runner = api_client.app.state.analysis_runner  # type: ignore[attr-defined]
        with pytest.raises(AppError) as exc:
            service.confirm(stale, analysis, runner, uuid.uuid4())
        assert exc.value.code == "RUN_STATE_INVALID"
    with api_session_factory() as session:
        confirms = session.scalars(
            select(AuditLog).where(
                AuditLog.action == "scenario.confirm", AuditLog.object_id == scenario_id
            )
        ).all()
        assert len(confirms) == 1  # the losing request left no audit row


def test_run_origin_repeated_confirm_resumes_once(
    api_client: TestClient,
    owner: dict[str, str],
    translator: FakeChatModel,
    resumes: list[Any],
    api_session_factory: sessionmaker[Session],
) -> None:
    company = api_client.post("/api/v1/companies", json=synthetic_company_body(), headers=owner)
    accepted = api_client.post(
        f"/api/v1/companies/{company.json()['id']}/analyses",
        json={"scenario": {"mode": "text", "text": "revenue falls 12%"}},
        headers=owner,
    ).json()
    status = api_client.get(f"/api/v1/analyses/{accepted['analysis_id']}", headers=owner).json()
    scenario_id = status["pending_scenario_id"]
    first = api_client.post(f"/api/v1/scenarios/{scenario_id}/confirm", headers=owner)
    second = api_client.post(f"/api/v1/scenarios/{scenario_id}/confirm", headers=owner)
    late_cancel = api_client.post(f"/api/v1/scenarios/{scenario_id}/cancel", headers=owner)
    assert (first.status_code, second.status_code, late_cancel.status_code) == (200, 409, 409)
    assert len(resumes) == 1
    with api_session_factory() as session:
        row = session.get(Scenario, uuid.UUID(scenario_id))
        assert row is not None and (row.origin, row.status) == ("run", "validated")
        audits = session.scalars(
            select(AuditLog).where(AuditLog.object_id == scenario_id)
        ).all()
        assert [a.action for a in audits] == ["scenario.confirm"]


def test_cancelling_the_analysis_leaves_standalone_scenarios_alone(
    api_client: TestClient,
    owner: dict[str, str],
    translator: FakeChatModel,
    api_session_factory: sessionmaker[Session],
) -> None:
    """Analysis cancel only cancels the run's own pending scenario."""
    company = api_client.post("/api/v1/companies", json=synthetic_company_body(), headers=owner)
    accepted = api_client.post(
        f"/api/v1/companies/{company.json()['id']}/analyses",
        json={"scenario": {"mode": "text", "text": "revenue falls"}},
        headers=owner,
    ).json()
    analysis_id = accepted["analysis_id"]
    cancel = api_client.post(f"/api/v1/analyses/{analysis_id}/cancel", headers=owner)
    assert cancel.status_code == 200
    with api_session_factory() as session:
        rows = session.scalars(
            select(Scenario).where(Scenario.analysis_id == uuid.UUID(analysis_id))
        ).all()
        assert [(r.origin, r.status) for r in rows] == [("run", "cancelled")]
