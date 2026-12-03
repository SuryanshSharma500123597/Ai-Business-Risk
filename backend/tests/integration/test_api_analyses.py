"""Phase E2: analyses, results and scenario confirmation through the real API.

Background tasks run inside the TestClient request cycle, so a run has finished
(or paused) by the time ``POST`` returns. The AI translator is driven by a fake
chat model (no network); without it the text scenario would degrade.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.services import analyses as analyses_service
from backend.database.models import AgentRun, AuditLog, GuardrailEventRow, Scenario
from backend.tests.agents.fakes import FakeChatModel
from backend.tests.integration.conftest import synthetic_company_body

Headers = Callable[[str], dict[str, str]]


def _company(client: TestClient, headers: dict[str, str], **overrides: Any) -> str:
    response = client.post(
        "/api/v1/companies", json=synthetic_company_body(**overrides), headers=headers
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _analyse(
    client: TestClient, headers: dict[str, str], company_id: str, **body: Any
) -> dict[str, Any]:
    response = client.post(
        f"/api/v1/companies/{company_id}/analyses", json=body, headers=headers
    )
    assert response.status_code == 202, response.text
    return dict(response.json())


def _get(client: TestClient, headers: dict[str, str], path: str) -> Any:
    response = client.get(path, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _translator_model(**candidate: Any) -> FakeChatModel:
    params = {"name": "AI revenue shock", "revenue_change_pct": -12.0, **candidate}
    return FakeChatModel(
        responses={
            "scenario": json.dumps(
                {"candidate": params, "mapping_notes": ["mapped the revenue decline"]}
            )
        }
    )


@pytest.fixture()
def owner(make_user: Headers) -> dict[str, str]:
    return make_user("owner@example.com")


# --- plain analysis --------------------------------------------------------------------------


def test_plain_analysis_completes_with_scores(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    company_id = _company(api_client, owner)
    accepted = _analyse(api_client, owner, company_id)
    assert accepted["status"] == "pending"
    assert accepted["scenario_confirmation_required"] is False
    status = _get(api_client, owner, f"/api/v1/analyses/{accepted['analysis_id']}")
    assert status["status"] == "completed"
    assert status["company_id"] == company_id
    assert isinstance(status["composite_score"], float)
    assert status["severity"]
    assert status["graph_version"] and status["registry_version"] == "1.2.0"
    assert status["started_at"] and status["finished_at"]
    assert status["error"] is None and status["pending_scenario_id"] is None


def test_risks_match_the_stored_run(
    api_client: TestClient, owner: dict[str, str], api_session_factory: sessionmaker[Session]
) -> None:
    analysis_id = _analyse(api_client, owner, _company(api_client, owner))["analysis_id"]
    risks = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/risks")
    composite = risks["composite"]
    assert abs(sum(composite["contributions"].values()) - composite["score"]) < 1e-6
    assert set(risks["dimensions"]) <= set(composite["weights_used"])
    assert all(d["metrics"] for d in risks["dimensions"].values())
    status = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}")
    assert status["composite_score"] == composite["score"]
    with api_session_factory() as session:
        run = session.scalars(select(AgentRun)).one()
        final_state = run.final_state
        assert final_state is not None
        assert final_state["composite"]["score"] == composite["score"]
        assert run.status == "completed" and run.ended_at is not None
        stored = session.scalar(select(func.count()).select_from(GuardrailEventRow))
        assert stored == len(final_state["guardrail_events"]) > 0


def test_no_scenario_run_has_no_report_and_no_mitigations(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    analysis_id = _analyse(api_client, owner, _company(api_client, owner))["analysis_id"]
    assert _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/mitigations") == {"items": []}
    report = api_client.get(f"/api/v1/analyses/{analysis_id}/report", headers=owner)
    assert report.status_code == 404
    assert report.json()["error"]["code"] == "NOT_FOUND"
    anomalies = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/anomalies")
    assert anomalies == {
        "enabled": False,
        "items": [],
        "status": "not_requested",
        "reason": None,
        "run": None,
    }


def test_include_ml_returns_anomaly_findings(api_client: TestClient, owner: dict[str, str]) -> None:
    analysis_id = _analyse(
        api_client, owner, _company(api_client, owner), include_ml=True
    )["analysis_id"]
    anomalies = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/anomalies")
    assert anomalies["enabled"] is True
    assert anomalies["status"] == "completed" and anomalies["reason"] is None
    assert anomalies["run"]["model"] == "isolation_forest"
    assert anomalies["run"]["periods_total"] == 24
    for item in anomalies["items"]:
        assert item["period"] and isinstance(item["score"], float)


def test_short_history_reports_ml_as_skipped(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    company = _company(api_client, owner, generator_config={"seed": 1001, "periods": 12})
    analysis_id = _analyse(api_client, owner, company, include_ml=True)["analysis_id"]
    anomalies = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/anomalies")
    assert (anomalies["enabled"], anomalies["status"], anomalies["run"]) == (False, "skipped", None)
    assert "complete feature row" in anomalies["reason"]


def test_model_failure_is_reported_and_the_analysis_completes(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: Any, **__: Any) -> Any:
        raise RuntimeError("secret detail")

    monkeypatch.setattr("backend.agents.nodes.orchestration.fit_isolation_forest", broken)
    company = _company(api_client, owner)
    analysis_id = _analyse(api_client, owner, company, include_ml=True)["analysis_id"]
    assert _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/risks")["composite"]
    anomalies = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/anomalies")
    assert anomalies["status"] == "failed" and "RuntimeError" in anomalies["reason"]
    assert "secret detail" not in anomalies["reason"]
    layers = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/explanations")["layers"]
    shap = next(layer for layer in layers if layer["layer"] == "shap")
    assert shap["payload"]["reason"] == anomalies["reason"]


def test_trace_lists_node_steps_and_events(api_client: TestClient, owner: dict[str, str]) -> None:
    analysis_id = _analyse(api_client, owner, _company(api_client, owner))["analysis_id"]
    trace = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/trace")
    nodes = [step["node"] for step in trace["steps"]]
    assert nodes[0] == "validate_data" and nodes[-1] == "finalize"
    assert "scenario_translator" not in nodes
    seqs = [e["seq"] for e in trace["guardrail_events"]]
    assert seqs == list(range(len(seqs)))
    assert trace["run"]["status"] == "completed"


# --- scenarios: params / preset ----------------------------------------------------------------


def test_params_scenario_runs_stress_mitigation_and_verified_report(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    accepted = _analyse(
        api_client,
        owner,
        _company(api_client, owner),
        scenario={"mode": "params", "params": {"name": "rev shock", "revenue_change_pct": -10.0}},
    )
    analysis_id = accepted["analysis_id"]
    assert _get(api_client, owner, f"/api/v1/analyses/{analysis_id}")["status"] == "completed"
    report = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/report")
    assert report["status"] == "verified"
    assert report["verification"]["passed"] is True
    assert report["result_pack_ref"].startswith("sha256:")
    assert report["stress"]["breaches"]
    mitigations = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/mitigations")["items"]
    assert mitigations and all(m["verified_numbers"] for m in mitigations)
    assert mitigations[0]["id"] == f"{analysis_id}:0"


def test_preset_scenario_is_stored_as_preset(
    api_client: TestClient, owner: dict[str, str], api_session_factory: sessionmaker[Session]
) -> None:
    presets = _get(api_client, owner, "/api/v1/scenarios/presets")
    preset_id = presets[0]["preset_id"]
    analysis_id = _analyse(
        api_client,
        owner,
        _company(api_client, owner),
        scenario={"mode": "preset", "preset_id": preset_id},
    )["analysis_id"]
    assert _get(api_client, owner, f"/api/v1/analyses/{analysis_id}")["status"] in (
        "completed",
        "needs_review",
    )
    with api_session_factory() as session:
        scenario = session.scalars(select(Scenario)).one()
        assert (scenario.type, scenario.status) == ("preset", "validated")


def test_out_of_bounds_params_are_rejected_before_running(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    company_id = _company(api_client, owner)
    response = api_client.post(
        f"/api/v1/companies/{company_id}/analyses",
        json={"scenario": {"mode": "params", "params": {"name": "x", "revenue_change_pct": -500}}},
        headers=owner,
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "SCENARIO_OUT_OF_BOUNDS"
    listed = _get(api_client, owner, f"/api/v1/companies/{company_id}/analyses")
    assert listed["total"] == 0


@pytest.mark.parametrize(
    "scenario",
    [
        {"mode": "params"},
        {"mode": "text"},
        {"mode": "none", "text": "x"},
        {"mode": "preset", "preset_id": "x", "params": {}},
    ],
)
def test_scenario_fields_must_match_mode(
    api_client: TestClient, owner: dict[str, str], scenario: dict[str, Any]
) -> None:
    company_id = _company(api_client, owner)
    response = api_client.post(
        f"/api/v1/companies/{company_id}/analyses", json={"scenario": scenario}, headers=owner
    )
    assert response.status_code == 422


def test_unknown_preset_is_not_found(api_client: TestClient, owner: dict[str, str]) -> None:
    company_id = _company(api_client, owner)
    response = api_client.post(
        f"/api/v1/companies/{company_id}/analyses",
        json={"scenario": {"mode": "preset", "preset_id": "no_such_preset"}},
        headers=owner,
    )
    assert response.status_code == 404


# --- scenarios: AI text -> confirm / cancel ----------------------------------------------------


@pytest.fixture()
def translator(monkeypatch: pytest.MonkeyPatch) -> FakeChatModel:
    model = _translator_model()
    monkeypatch.setattr(analyses_service, "get_chat_model", lambda: model)
    return model


def _paused_text_analysis(client: TestClient, headers: dict[str, str]) -> tuple[str, str]:
    accepted = _analyse(
        client,
        headers,
        _company(client, headers),
        scenario={"mode": "text", "text": "revenue drops about 12%"},
    )
    assert accepted["scenario_confirmation_required"] is True
    status = _get(client, headers, f"/api/v1/analyses/{accepted['analysis_id']}")
    assert status["status"] == "running"
    assert status["pending_scenario_id"]
    return accepted["analysis_id"], status["pending_scenario_id"]


def test_text_scenario_pauses_then_confirm_completes(
    api_client: TestClient,
    owner: dict[str, str],
    translator: FakeChatModel,
    api_session_factory: sessionmaker[Session],
) -> None:
    analysis_id, scenario_id = _paused_text_analysis(api_client, owner)
    with api_session_factory() as session:
        stored = session.get(Scenario, uuid.UUID(scenario_id))
        assert stored is not None
        assert (stored.type, stored.status) == ("ai", "awaiting_confirmation")
        assert stored.params["revenue_change_pct"] == -12.0
        assert stored.translation == {"mapping_notes": ["mapped the revenue decline"]}
    confirmed = api_client.post(f"/api/v1/scenarios/{scenario_id}/confirm", headers=owner)
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["validated_params"]["revenue_change_pct"] == -12.0
    status = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}")
    assert status["status"] == "completed"
    assert status["pending_scenario_id"] is None
    report = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/report")
    assert report["status"] == "verified"
    assert report["stress"] is not None
    events = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/trace")["guardrail_events"]
    assert any(e["rule"] == "scenario_confirm" and e["action"] == "confirmed" for e in events)
    again = api_client.post(f"/api/v1/scenarios/{scenario_id}/confirm", headers=owner)
    assert again.status_code == 409


def test_confirm_keeps_the_scenario_when_the_provider_fails_after_the_pause(
    api_client: TestClient, owner: dict[str, str], translator: FakeChatModel
) -> None:
    analysis_id, scenario_id = _paused_text_analysis(api_client, owner)
    translator._fail_for.add("scenario")
    confirmed = api_client.post(f"/api/v1/scenarios/{scenario_id}/confirm", headers=owner)
    assert confirmed.status_code == 200, confirmed.text
    report = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/report")
    assert report["status"] == "verified"
    assert report["stress"] is not None
    assert translator.calls["scenario"] == 1


def test_text_scenario_cancel_completes_without_stress(
    api_client: TestClient, owner: dict[str, str], translator: FakeChatModel
) -> None:
    analysis_id, scenario_id = _paused_text_analysis(api_client, owner)
    cancelled = api_client.post(f"/api/v1/scenarios/{scenario_id}/cancel", headers=owner)
    assert cancelled.status_code == 200
    assert cancelled.json() == {"scenario_id": scenario_id, "status": "cancelled"}
    status = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}")
    assert status["status"] == "completed"
    report = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/report")
    assert report["stress"] is None


def test_cancel_analysis_while_awaiting_confirmation(
    api_client: TestClient, owner: dict[str, str], translator: FakeChatModel
) -> None:
    analysis_id, scenario_id = _paused_text_analysis(api_client, owner)
    response = api_client.post(f"/api/v1/analyses/{analysis_id}/cancel", headers=owner)
    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"
    confirm = api_client.post(f"/api/v1/scenarios/{scenario_id}/confirm", headers=owner)
    assert confirm.status_code == 409
    again = api_client.post(f"/api/v1/analyses/{analysis_id}/cancel", headers=owner)
    assert again.status_code == 409


def test_completed_analysis_cannot_be_cancelled(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    analysis_id = _analyse(api_client, owner, _company(api_client, owner))["analysis_id"]
    response = api_client.post(f"/api/v1/analyses/{analysis_id}/cancel", headers=owner)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "RUN_STATE_INVALID"


def test_text_scenario_without_llm_degrades_and_completes(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    accepted = _analyse(
        api_client,
        owner,
        _company(api_client, owner),
        scenario={"mode": "text", "text": "revenue drops"},
    )
    status = _get(api_client, owner, f"/api/v1/analyses/{accepted['analysis_id']}")
    assert status["status"] == "completed"
    assert status["pending_scenario_id"] is None


# --- failures, ownership, recovery, audit ------------------------------------------------------


def test_company_without_periods_cannot_be_analysed(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    created = api_client.post(
        "/api/v1/companies", json={"name": "Empty", "sector": "retail"}, headers=owner
    )
    response = api_client.post(
        f"/api/v1/companies/{created.json()['id']}/analyses", json={}, headers=owner
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DATA_COVERAGE_LOW"


def test_graph_crash_marks_analysis_failed_without_leaking_details(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(analyses_service, "run_graph_compact", boom)
    analysis_id = _analyse(api_client, owner, _company(api_client, owner))["analysis_id"]
    status = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}")
    assert status["status"] == "failed"
    assert status["error"]["code"] == "INTERNAL_ERROR"
    assert "correlation_id" in status["error"]["details"]
    assert "secret internal detail" not in json.dumps(status)
    risks = api_client.get(f"/api/v1/analyses/{analysis_id}/risks", headers=owner)
    assert risks.status_code == 409


def test_other_users_cannot_see_or_act_on_an_analysis(
    api_client: TestClient, owner: dict[str, str], make_user: Headers, translator: FakeChatModel
) -> None:
    analysis_id, scenario_id = _paused_text_analysis(api_client, owner)
    intruder = make_user("intruder@example.com")
    base = f"/api/v1/analyses/{analysis_id}"
    for path in ("", "/risks", "/anomalies", "/mitigations", "/report", "/trace"):
        assert api_client.get(base + path, headers=intruder).status_code == 404
    assert api_client.post(f"{base}/cancel", headers=intruder).status_code == 404
    for action in ("confirm", "cancel"):
        url = f"/api/v1/scenarios/{scenario_id}/{action}"
        assert api_client.post(url, headers=intruder).status_code == 404
    company_id = _get(api_client, owner, base)["company_id"]
    response = api_client.post(
        f"/api/v1/companies/{company_id}/analyses", json={}, headers=intruder
    )
    assert response.status_code == 404
    # the owner's paused run is untouched
    assert _get(api_client, owner, base)["pending_scenario_id"] == scenario_id


def test_paused_run_lost_on_restart_is_reported(
    api_client: TestClient, owner: dict[str, str], translator: FakeChatModel
) -> None:
    analysis_id, scenario_id = _paused_text_analysis(api_client, owner)
    runner = api_client.app.state.analysis_runner  # type: ignore[attr-defined]
    runner.discard(uuid.UUID(analysis_id))  # simulates a restart losing the paused graph
    response = api_client.post(f"/api/v1/scenarios/{scenario_id}/confirm", headers=owner)
    assert response.status_code == 409
    assert "no longer available" in response.json()["error"]["message"]


def test_startup_fails_orphaned_runs(api_session_factory: sessionmaker[Session]) -> None:
    from backend.database.models import Analysis, Company, User

    with api_session_factory() as session:
        user = User(email="x@example.com", password_hash="!unusable", role="analyst")
        session.add(user)
        session.flush()
        company = Company(name="C", sector="retail", data_origin="manual", user_id=user.id)
        session.add(company)
        session.flush()
        for state in ("pending", "running", "completed"):
            session.add(Analysis(company_id=company.id, status=state, config={}))
        session.commit()
    assert analyses_service.recover_orphaned_analyses(api_session_factory) == 2
    with api_session_factory() as session:
        statuses = sorted(a.status for a in session.scalars(select(Analysis)))
        assert statuses == ["completed", "failed", "failed"]


def test_restart_cancels_the_lost_runs_pending_scenario(
    api_client: TestClient,
    owner: dict[str, str],
    translator: FakeChatModel,
    api_session_factory: sessionmaker[Session],
) -> None:
    """The paused graph that could confirm a run's AI scenario dies with the process, so the
    scenario must not stay ``awaiting_confirmation`` (nothing could ever confirm it)."""
    analysis_id, scenario_id = _paused_text_analysis(api_client, owner)
    before = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/scenarios")["items"][0]
    assert before["status"] == "awaiting_confirmation"

    runner = api_client.app.state.analysis_runner  # type: ignore[attr-defined]
    runner.discard(uuid.UUID(analysis_id))  # the restart loses the paused graph ...
    assert analyses_service.recover_orphaned_analyses(api_session_factory) == 1  # ... startup runs

    status = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}")
    assert status["status"] == "failed"
    assert status["pending_scenario_id"] is None  # nothing is waiting for a confirmation any more
    (after,) = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/scenarios")["items"]
    assert (after["id"], after["status"]) == (scenario_id, "cancelled")
    assert after["params"] == before["params"]  # the translation is kept for reference
    assert after["mapping_notes"] == before["mapping_notes"]
    assert after["updated_at"] >= before["updated_at"]
    for action in ("confirm", "cancel"):
        response = api_client.post(f"/api/v1/scenarios/{scenario_id}/{action}", headers=owner)
        assert response.status_code == 409
        assert "not awaiting confirmation" in response.json()["error"]["message"]
    with api_session_factory() as session:
        confirmed = session.scalars(
            select(AuditLog).where(AuditLog.action == "scenario.confirm")
        ).all()
        assert confirmed == []  # cancelling by recovery never looks like a confirmation


def test_restart_recovery_leaves_every_other_scenario_alone(
    api_client: TestClient,
    owner: dict[str, str],
    translator: FakeChatModel,
    api_session_factory: sessionmaker[Session],
) -> None:
    company_id = _company(api_client, owner)
    # a finished analysis with a run-origin params scenario and two standalone ones
    finished = _analyse(
        api_client,
        owner,
        company_id,
        scenario={"mode": "params", "params": {"name": "kept", "revenue_change_pct": -10.0}},
    )["analysis_id"]
    standalone_pending = api_client.post(
        f"/api/v1/analyses/{finished}/scenarios",
        json={"mode": "text", "text": "revenue falls"},
        headers=owner,
    ).json()["scenario_id"]
    standalone_ok = api_client.post(
        f"/api/v1/analyses/{finished}/scenarios",
        json={"mode": "params", "params": {"name": "plain", "revenue_change_pct": -5.0}},
        headers=owner,
    ).json()["scenario_id"]
    # a separate paused run that the restart really orphans
    paused_id, paused_scenario = _paused_text_analysis(api_client, owner)
    api_client.app.state.analysis_runner.discard(uuid.UUID(paused_id))  # type: ignore[attr-defined]

    assert analyses_service.recover_orphaned_analyses(api_session_factory) == 1

    listing = _get(api_client, owner, f"/api/v1/analyses/{finished}/scenarios")["items"]
    items = {i["id"]: i for i in listing}
    assert items[standalone_pending]["status"] == "awaiting_confirmation"  # still confirmable
    assert items[standalone_ok]["status"] == "validated"
    assert sorted(i["name"] for i in items.values() if i["origin"] == "run") == ["kept"]
    assert [i["status"] for i in items.values() if i["origin"] == "run"] == ["validated"]
    assert _get(api_client, owner, f"/api/v1/analyses/{finished}")["status"] == "completed"
    (lost,) = _get(api_client, owner, f"/api/v1/analyses/{paused_id}/scenarios")["items"]
    assert (lost["id"], lost["status"]) == (paused_scenario, "cancelled")
    # the surviving standalone scenario can still be confirmed and stress-tested
    confirmed = api_client.post(f"/api/v1/scenarios/{standalone_pending}/confirm", headers=owner)
    assert confirmed.status_code == 200
    stress = api_client.post(
        f"/api/v1/analyses/{finished}/stress-tests",
        json={"scenario_id": standalone_pending},
        headers=owner,
    )
    assert stress.status_code == 200


def test_startup_repairs_a_stale_pending_scenario_of_an_already_failed_analysis(
    api_client: TestClient,
    owner: dict[str, str],
    translator: FakeChatModel,
    api_session_factory: sessionmaker[Session],
) -> None:
    """Databases written before the fix can hold a run-origin ``awaiting_confirmation`` scenario
    whose analysis was already marked failed; the next startup repairs it."""
    analysis_id, scenario_id = _paused_text_analysis(api_client, owner)
    api_client.app.state.analysis_runner.discard(uuid.UUID(analysis_id))  # type: ignore[attr-defined]
    with api_session_factory() as session:  # the old behaviour: analysis failed, scenario untouched
        analysis = session.get(analyses_service.Analysis, uuid.UUID(analysis_id))
        assert analysis is not None
        analysis.status = "failed"
        session.commit()
    stale = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/scenarios")["items"][0]
    assert stale["status"] == "awaiting_confirmation"

    assert analyses_service.recover_orphaned_analyses(api_session_factory) == 0  # nothing to fail
    (fixed,) = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/scenarios")["items"]
    assert (fixed["id"], fixed["status"]) == (scenario_id, "cancelled")
    assert _get(api_client, owner, f"/api/v1/analyses/{analysis_id}")["pending_scenario_id"] is None


def test_restart_recovery_is_idempotent(
    api_client: TestClient,
    owner: dict[str, str],
    translator: FakeChatModel,
    api_session_factory: sessionmaker[Session],
) -> None:
    analysis_id, scenario_id = _paused_text_analysis(api_client, owner)
    api_client.app.state.analysis_runner.discard(uuid.UUID(analysis_id))  # type: ignore[attr-defined]
    assert analyses_service.recover_orphaned_analyses(api_session_factory) == 1
    with api_session_factory() as session:
        first = session.get(Scenario, uuid.UUID(scenario_id))
        assert first is not None
        stamp = first.updated_at
    assert analyses_service.recover_orphaned_analyses(api_session_factory) == 0
    with api_session_factory() as session:
        second = session.get(Scenario, uuid.UUID(scenario_id))
        assert second is not None
        assert (second.status, second.updated_at) == ("cancelled", stamp)  # not touched again


def test_listing_and_audit_trail(
    api_client: TestClient, owner: dict[str, str], api_session_factory: sessionmaker[Session]
) -> None:
    company_id = _company(api_client, owner)
    first = _analyse(api_client, owner, company_id)["analysis_id"]
    second = _analyse(api_client, owner, company_id)["analysis_id"]
    listed = _get(api_client, owner, f"/api/v1/companies/{company_id}/analyses?limit=1")
    assert listed["total"] == 2 and len(listed["items"]) == 1
    with api_session_factory() as session:
        actions = sorted(
            (row.action, row.object_id) for row in session.scalars(select(AuditLog))
        )
        assert ("analysis.create", first) in actions and ("analysis.create", second) in actions


def test_deleting_a_company_deletes_its_analyses(
    api_client: TestClient, owner: dict[str, str], api_session_factory: sessionmaker[Session]
) -> None:
    company_id = _company(api_client, owner)
    analysis_id = _analyse(api_client, owner, company_id)["analysis_id"]
    assert api_client.delete(f"/api/v1/companies/{company_id}", headers=owner).status_code == 204
    assert api_client.get(f"/api/v1/analyses/{analysis_id}", headers=owner).status_code == 404
    with api_session_factory() as session:
        assert session.scalar(select(func.count()).select_from(AgentRun)) == 0
        assert session.scalar(select(func.count()).select_from(GuardrailEventRow)) == 0
