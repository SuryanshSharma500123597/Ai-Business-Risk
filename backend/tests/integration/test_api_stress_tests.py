"""M8 P1 step 5: stress tests against a finished analysis (frozen engine reused)."""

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
from backend.app.services.stress_tests import (
    StressTestService,
    _engine_scenario,
    rebuild_engine_result,
    recomputed_hash,
)
from backend.data_engine.contracts import SyntheticCompanyConfig
from backend.data_engine.ingest.synthetic import generate_company
from backend.data_engine.storage import load_company
from backend.database.models import (
    AgentRun,
    Analysis,
    AuditLog,
    Scenario,
    SimulationRun,
    StressComparison,
)
from backend.simulation import scenarios as sc
from backend.simulation.stress import run_stress
from backend.tests.agents.fakes import FakeChatModel
from backend.tests.integration.conftest import synthetic_company_body

Headers = Callable[[str], dict[str, str]]
SHOCK = {"name": "rev shock", "revenue_change_pct": -10.0}


@pytest.fixture()
def owner(make_user: Headers) -> dict[str, str]:
    return make_user("owner@example.com")


def _analysis(client: TestClient, headers: dict[str, str], **body: Any) -> str:
    company = client.post("/api/v1/companies", json=synthetic_company_body(), headers=headers)
    accepted = client.post(
        f"/api/v1/companies/{company.json()['id']}/analyses", json=body, headers=headers
    ).json()
    status = client.get(f"/api/v1/analyses/{accepted['analysis_id']}", headers=headers).json()
    assert status["status"] in ("completed", "needs_review"), status
    return str(accepted["analysis_id"])


def _scenario(client: TestClient, headers: dict[str, str], analysis_id: str, **params: Any) -> str:
    response = client.post(
        f"/api/v1/analyses/{analysis_id}/scenarios",
        json={"mode": "params", "params": {**SHOCK, **params}},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return str(response.json()["scenario_id"])


def _stress(client: TestClient, headers: dict[str, str], analysis_id: str, **body: Any) -> Any:
    return client.post(f"/api/v1/analyses/{analysis_id}/stress-tests", json=body, headers=headers)


@pytest.fixture()
def ready(api_client: TestClient, owner: dict[str, str]) -> tuple[str, str]:
    analysis_id = _analysis(api_client, owner)
    return analysis_id, _scenario(api_client, owner, analysis_id)


# --- outputs (simulation.md §5) -------------------------------------------------------------------


def test_stress_test_returns_every_frozen_output(
    api_client: TestClient, owner: dict[str, str], ready: tuple[str, str]
) -> None:
    analysis_id, scenario_id = ready
    response = _stress(api_client, owner, analysis_id, scenario_id=scenario_id)
    assert response.status_code == 200, response.text  # synchronous: 200, not 202
    body = response.json()
    horizon = body["horizon_months"]
    for run in ("baseline", "stressed"):
        trajectory = body[run]["trajectory"]
        assert len(trajectory) == horizon
        assert {"revenue", "gross_profit", "ebitda", "ebit", "net_income", "cash", "debt",
                "receivables", "inventory", "payables", "dscr", "interest_coverage",
                "runway_months"} <= set(trajectory[0])
        assert {"min_cash", "final_revenue", "final_ebitda"} <= set(body[run]["kpis"])
    scopes = {(k["metric"], k["scope"]) for k in body["kpi_comparison"]}
    assert {scope for _, scope in scopes} == {"trough", "end"}
    assert {k["metric"] for k in body["kpi_comparison"]} >= {"revenue", "ebitda", "net_income"}
    statuses = {b["rule"]: b["status"] for b in body["breaches"]}
    assert set(statuses.values()) <= {"breached", "not_breached", "unevaluable"}
    assert "unevaluable" in statuses.values()  # current-ratio proxy: reported, not invented
    assert body["dimension_deltas"] is None and body["dimension_deltas_note"]
    assert body["policy"] == {
        "breach_policy_id": None,
        "thresholds": {"runway_months": 6.0, "dscr": 1.2, "interest_coverage": 1.5},
    }
    assert body["notes"]["causality"] and body["notes"]["advice"]
    assert body["created_at"].endswith("+00:00")


def test_waterfall_closes_within_half_a_percent(
    api_client: TestClient, owner: dict[str, str], ready: tuple[str, str]
) -> None:
    analysis_id, scenario_id = ready
    body = _stress(api_client, owner, analysis_id, scenario_id=scenario_id).json()
    total = sum(p["ebitda"] for p in body["stressed"]["trajectory"]) - sum(
        p["ebitda"] for p in body["baseline"]["trajectory"]
    )
    components = sum(w["delta_ebitda"] for w in body["waterfall"])
    assert abs(components - total) <= 0.005 * abs(total) + 1e-6


# --- persistence and reconstruction ----------------------------------------------


def test_get_returns_exactly_the_created_result(
    api_client: TestClient, owner: dict[str, str], ready: tuple[str, str]
) -> None:
    analysis_id, scenario_id = ready
    created = _stress(api_client, owner, analysis_id, scenario_id=scenario_id).json()
    fetched = api_client.get(f"/api/v1/stress-tests/{created['id']}", headers=owner)
    assert fetched.status_code == 200
    assert fetched.json() == created


def test_engine_result_is_rebuilt_from_three_rows_and_its_hash_matches(
    api_client: TestClient,
    owner: dict[str, str],
    ready: tuple[str, str],
    api_session_factory: sessionmaker[Session],
) -> None:
    analysis_id, scenario_id = ready
    created = _stress(api_client, owner, analysis_id, scenario_id=scenario_id).json()
    with api_session_factory() as session:
        row = session.get(StressComparison, uuid.UUID(created["id"]))
        assert row is not None
        baseline, stressed = StressTestService(session).runs(row)
        assert (baseline.is_baseline, baseline.scenario_id) == (True, None)
        assert (stressed.is_baseline, stressed.scenario_id) == (False, row.scenario_id)
        assert session.scalar(select(func.count()).select_from(SimulationRun)) == 2
        rebuilt = rebuild_engine_result(row, baseline, stressed)
        assert recomputed_hash(rebuilt) == row.result_hash == created["result_hash"]
        # and an independent engine run on the same inputs reproduces it
        analysis = session.get(Analysis, uuid.UUID(analysis_id))
        scenario = session.get(Scenario, uuid.UUID(scenario_id))
        assert analysis is not None and scenario is not None
        dataset = load_company(session, analysis.company_id)
        assert dataset is not None
        fresh = run_stress(dataset, _engine_scenario(scenario))
        assert fresh.result_hash == created["result_hash"]


def test_same_inputs_give_the_same_result_hash(
    api_client: TestClient, owner: dict[str, str], ready: tuple[str, str]
) -> None:
    analysis_id, scenario_id = ready
    first = _stress(api_client, owner, analysis_id, scenario_id=scenario_id).json()
    second = _stress(api_client, owner, analysis_id, scenario_id=scenario_id).json()
    assert first["id"] != second["id"]
    assert first["result_hash"] == second["result_hash"]


def test_breaches_match_the_in_graph_scenario_run(
    api_client: TestClient, owner: dict[str, str], api_session_factory: sessionmaker[Session]
) -> None:
    """One engine: the graph's stress node and this API agree on the same scenario."""
    analysis_id = _analysis(api_client, owner, scenario={"mode": "params", "params": SHOCK})
    with api_session_factory() as session:
        run = session.scalars(
            select(AgentRun).where(AgentRun.analysis_id == uuid.UUID(analysis_id))
        ).one()
        assert run.final_state is not None
        graph_breaches = set(run.final_state["stress_comparison"]["breaches"])
        run_scenario = session.scalars(
            select(Scenario).where(Scenario.analysis_id == uuid.UUID(analysis_id))
        ).one()
        assert run_scenario.origin == "run"
    body = _stress(api_client, owner, analysis_id, scenario_id=str(run_scenario.id)).json()
    api_breaches = {b["rule"] for b in body["breaches"] if b["status"] == "breached"}
    assert api_breaches == graph_breaches and api_breaches


# --- breach policies -------------------------------------------------------------


def _breached(body: dict[str, Any]) -> set[str]:
    return {b["rule"] for b in body["breaches"] if b["status"] == "breached"}


def _breach_months(body: dict[str, Any]) -> set[tuple[str, int]]:
    """(rule, month) pairs that breach: thresholds change WHICH months breach."""
    return {
        (b["rule"], month)
        for b in body["breaches"]
        if b["status"] == "breached"
        for month in b["periods"]
    }


def _policy(client: TestClient, headers: dict[str, str], **thresholds: float) -> str:
    response = client.post(
        "/api/v1/breach-policies", json={"name": "p", **thresholds}, headers=headers
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def test_policies_change_breaches_in_the_expected_direction(
    api_client: TestClient, owner: dict[str, str], ready: tuple[str, str]
) -> None:
    analysis_id, scenario_id = ready
    default = _stress(api_client, owner, analysis_id, scenario_id=scenario_id).json()
    strict_id = _policy(api_client, owner, runway_months=24, dscr=5, interest_coverage=9)
    strict = _stress(
        api_client, owner, analysis_id, scenario_id=scenario_id, breach_policy_id=strict_id
    ).json()
    lenient_id = _policy(api_client, owner, dscr=0.01, interest_coverage=0.01)
    lenient = _stress(
        api_client, owner, analysis_id, scenario_id=scenario_id, breach_policy_id=lenient_id
    ).json()
    assert _breached(default)  # this shock breaches under the frozen defaults
    assert _breach_months(strict) >= _breach_months(default)
    # Stressed DSCR goes negative here, so even 0.01 still breaches in some months,
    # but strictly fewer months than under the defaults.
    assert _breach_months(lenient) < _breach_months(default)
    assert strict["policy"] == {
        "breach_policy_id": strict_id,
        "thresholds": {"runway_months": 24.0, "dscr": 5.0, "interest_coverage": 9.0},
    }
    applied = {b["rule"]: b["threshold"] for b in strict["breaches"]}
    assert applied["dscr_below_1_2"] == 5.0  # the engine applied the policy thresholds
    assert applied["interest_coverage_below_1_5"] == 9.0


def test_versioning_or_deleting_the_policy_never_changes_a_stored_result(
    api_client: TestClient, owner: dict[str, str], ready: tuple[str, str]
) -> None:
    analysis_id, scenario_id = ready
    policy = api_client.post(
        "/api/v1/breach-policies", json={"name": "p", "dscr": 3.0}, headers=owner
    ).json()
    created = _stress(
        api_client, owner, analysis_id, scenario_id=scenario_id, breach_policy_id=policy["id"]
    ).json()
    v2 = api_client.put(
        f"/api/v1/breach-policies/{policy['id']}", json={"name": "p2", "dscr": 1.0}, headers=owner
    ).json()
    api_client.delete(f"/api/v1/breach-policies/{v2['id']}", headers=owner)
    again = api_client.get(f"/api/v1/stress-tests/{created['id']}", headers=owner).json()
    assert again == created
    stale = _stress(
        api_client, owner, analysis_id, scenario_id=scenario_id, breach_policy_id=policy["id"]
    )
    assert stale.status_code == 409  # superseded version cannot be applied


# --- guards ----------------------------------------------------------------------


def _ai_scenario(
    client: TestClient,
    headers: dict[str, str],
    analysis_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> str:
    """A text scenario translated by a fake LLM; it awaits confirmation."""
    model = FakeChatModel(
        responses={
            "scenario": json.dumps(
                {
                    "candidate": {"name": "AI", "revenue_change_pct": -12.0},
                    "mapping_notes": ["mapped the revenue decline"],
                }
            )
        }
    )
    monkeypatch.setattr(analyses_service, "get_chat_model", lambda: model)
    response = client.post(
        f"/api/v1/analyses/{analysis_id}/scenarios",
        json={"mode": "text", "text": "revenue falls"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "awaiting_confirmation"
    return str(response.json()["scenario_id"])


def test_confirmed_ai_scenario_goes_through_the_engine_confirm_step(
    api_client: TestClient,
    owner: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    api_session_factory: sessionmaker[Session],
) -> None:
    analysis_id = _analysis(api_client, owner)
    scenario_id = _ai_scenario(api_client, owner, analysis_id, monkeypatch)
    confirmed = api_client.post(f"/api/v1/scenarios/{scenario_id}/confirm", headers=owner)
    assert confirmed.status_code == 200, confirmed.text
    response = _stress(api_client, owner, analysis_id, scenario_id=scenario_id)
    assert response.status_code == 200, response.text
    created = response.json()
    with api_session_factory() as session:
        scenario = session.get(Scenario, uuid.UUID(scenario_id))
        assert scenario is not None
        assert (scenario.type, scenario.status) == ("ai", "validated")
        # Revalidating stored AI params yields awaiting_confirmation; the service
        # applies the engine's confirm step, so the engine accepts the scenario.
        raw = sc.validate_params(dict(scenario.params), origin=sc.ScenarioOrigin.AI)
        assert raw.confirmation_status is sc.ScenarioConfirmationStatus.AWAITING_CONFIRMATION
        engine_scenario = _engine_scenario(scenario)
        assert engine_scenario.confirmation_status is sc.ScenarioConfirmationStatus.VALIDATED
        assert engine_scenario.mapping_notes == ["mapped the revenue decline"]
        row = session.get(StressComparison, uuid.UUID(created["id"]))
        assert row is not None and str(row.scenario_id) == scenario_id
        baseline, stressed = StressTestService(session).runs(row)
        rebuilt = rebuild_engine_result(row, baseline, stressed)
        assert recomputed_hash(rebuilt) == row.result_hash == created["result_hash"]
        analysis = session.get(Analysis, uuid.UUID(analysis_id))
        assert analysis is not None
        dataset = load_company(session, analysis.company_id)
        assert dataset is not None
        assert run_stress(dataset, engine_scenario).result_hash == created["result_hash"]


def test_pending_and_cancelled_scenarios_are_refused(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    analysis_id = _analysis(api_client, owner)
    pending = _ai_scenario(api_client, owner, analysis_id, monkeypatch)
    refused = _stress(api_client, owner, analysis_id, scenario_id=pending)
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "SCENARIO_PENDING_CONFIRM"
    api_client.post(f"/api/v1/scenarios/{pending}/cancel", headers=owner)
    cancelled = _stress(api_client, owner, analysis_id, scenario_id=pending)
    assert cancelled.status_code == 409
    assert cancelled.json()["error"]["code"] == "RUN_STATE_INVALID"


@pytest.mark.parametrize("status", ["running", "failed"])
def test_unfinished_analysis_is_refused_before_any_write(
    status: str,
    api_client: TestClient,
    owner: dict[str, str],
    ready: tuple[str, str],
    api_session_factory: sessionmaker[Session],
) -> None:
    analysis_id, scenario_id = ready
    with api_session_factory() as session:
        analysis = session.get(Analysis, uuid.UUID(analysis_id))
        assert analysis is not None
        analysis.status = status
        session.commit()
    response = _stress(api_client, owner, analysis_id, scenario_id=scenario_id)
    assert response.status_code == 409, response.text
    error = response.json()["error"]
    assert error["code"] == "RUN_STATE_INVALID"
    assert error["details"] == {"status": status}
    with api_session_factory() as session:
        assert session.scalar(select(func.count()).select_from(StressComparison)) == 0
        assert session.scalar(select(func.count()).select_from(SimulationRun)) == 0


@pytest.mark.parametrize("stress_test_id", [str(uuid.uuid4()), "not-a-uuid"])
def test_unknown_or_malformed_stress_test_id_is_404(
    stress_test_id: str, api_client: TestClient, owner: dict[str, str]
) -> None:
    response = api_client.get(f"/api/v1/stress-tests/{stress_test_id}", headers=owner)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_scenario_must_belong_to_the_analysis(
    api_client: TestClient, owner: dict[str, str], ready: tuple[str, str]
) -> None:
    analysis_id, scenario_id = ready
    other_analysis = _analysis(api_client, owner)
    response = _stress(api_client, owner, other_analysis, scenario_id=scenario_id)
    assert response.status_code == 404
    assert _stress(api_client, owner, analysis_id, scenario_id="nope").status_code == 404


def test_changed_company_data_is_refused(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    company = api_client.post(
        "/api/v1/companies",
        json={"name": "Hand Co", "sector": "manufacturing", "data_origin": "manual"},
        headers=owner,
    ).json()
    periods = [
        dict(p.model_dump(mode="json"), source="manual")
        for p in generate_company(SyntheticCompanyConfig(seed=7, periods=24)).periods
    ]
    url = f"/api/v1/companies/{company['id']}/financials"
    assert api_client.post(url, json={"periods": periods[:18]}, headers=owner).status_code == 201
    analysis_id = api_client.post(
        f"/api/v1/companies/{company['id']}/analyses", json={}, headers=owner
    ).json()["analysis_id"]
    scenario_id = _scenario(api_client, owner, analysis_id)
    assert api_client.post(url, json={"periods": periods[18:]}, headers=owner).status_code == 201
    response = _stress(api_client, owner, analysis_id, scenario_id=scenario_id)
    assert response.status_code == 409
    assert "changed after this analysis" in response.json()["error"]["message"]


def test_other_users_get_404_for_analysis_policy_and_result(
    api_client: TestClient, owner: dict[str, str], make_user: Headers, ready: tuple[str, str]
) -> None:
    analysis_id, scenario_id = ready
    created = _stress(api_client, owner, analysis_id, scenario_id=scenario_id).json()
    intruder = make_user("intruder@example.com")
    assert _stress(api_client, intruder, analysis_id, scenario_id=scenario_id).status_code == 404
    foreign_get = api_client.get(f"/api/v1/stress-tests/{created['id']}", headers=intruder)
    assert foreign_get.status_code == 404
    foreign_policy = api_client.post(
        "/api/v1/breach-policies", json={"name": "x", "dscr": 2.0}, headers=intruder
    ).json()
    response = _stress(
        api_client, owner, analysis_id, scenario_id=scenario_id,
        breach_policy_id=foreign_policy["id"],
    )
    assert response.status_code == 404


def test_audit_and_company_deletion(
    api_client: TestClient,
    owner: dict[str, str],
    ready: tuple[str, str],
    api_session_factory: sessionmaker[Session],
) -> None:
    analysis_id, scenario_id = ready
    created = _stress(api_client, owner, analysis_id, scenario_id=scenario_id).json()
    with api_session_factory() as session:
        audit = session.scalars(
            select(AuditLog).where(AuditLog.action == "stress_test.create")
        ).one()
        assert audit.object_id == created["id"]
        analysis = session.get(Analysis, uuid.UUID(analysis_id))
        assert analysis is not None
        company_id = analysis.company_id
    assert api_client.delete(f"/api/v1/companies/{company_id}", headers=owner).status_code == 204
    with api_session_factory() as session:
        assert session.scalar(select(func.count()).select_from(StressComparison)) == 0
        assert session.scalar(select(func.count()).select_from(SimulationRun)) == 0
