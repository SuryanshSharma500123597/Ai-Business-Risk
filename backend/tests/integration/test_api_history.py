"""Stage 4A: persistent scenario and stress-test history of an analysis.

``GET /analyses/{id}/scenarios`` and ``GET /analyses/{id}/stress-tests`` only read rows the
existing workflow already stores (``scenarios``, ``stress_comparisons``): no table or
migration is involved and no result is recomputed. Background tasks run inside the
TestClient request cycle, so a run has finished (or paused) when ``POST`` returns; the AI
translator is a fake chat model (no network).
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
from backend.database.models import AuditLog, Scenario, StressComparison
from backend.tests.agents.fakes import FakeChatModel
from backend.tests.integration.conftest import synthetic_company_body

Headers = Callable[[str], dict[str, str]]
SHOCK = {"name": "rev shock", "revenue_change_pct": -10.0}
SCENARIO_KEYS = {
    "id", "name", "type", "origin", "status", "params", "clamped",
    "mapping_notes", "source_text", "created_at", "updated_at",
}  # fmt: skip
STRESS_KEYS = {
    "id", "analysis_id", "scenario_id", "scenario_name", "horizon_months", "breach_policy_id",
    "breached_rules", "rules_evaluated", "result_hash", "created_at",
}  # fmt: skip


@pytest.fixture()
def owner(make_user: Headers) -> dict[str, str]:
    return make_user("owner@example.com")


@pytest.fixture()
def intruder(make_user: Headers) -> dict[str, str]:
    return make_user("intruder@example.com")


@pytest.fixture()
def translator(monkeypatch: pytest.MonkeyPatch) -> FakeChatModel:
    model = FakeChatModel(
        responses={
            "scenario": json.dumps(
                {
                    "candidate": {"name": "AI revenue shock", "revenue_change_pct": -12.0},
                    "mapping_notes": ["mapped the revenue decline"],
                }
            )
        }
    )
    monkeypatch.setattr(analyses_service, "get_chat_model", lambda: model)
    return model


def _company(client: TestClient, headers: dict[str, str]) -> str:
    response = client.post("/api/v1/companies", json=synthetic_company_body(), headers=headers)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _analyse(client: TestClient, headers: dict[str, str], company_id: str, **body: Any) -> str:
    response = client.post(f"/api/v1/companies/{company_id}/analyses", json=body, headers=headers)
    assert response.status_code == 202, response.text
    return str(response.json()["analysis_id"])


def _finished(client: TestClient, headers: dict[str, str], **body: Any) -> str:
    analysis_id = _analyse(client, headers, _company(client, headers), **body)
    status = client.get(f"/api/v1/analyses/{analysis_id}", headers=headers).json()["status"]
    assert status in ("completed", "needs_review"), status
    return analysis_id


def _get(client: TestClient, headers: dict[str, str], path: str) -> Any:
    response = client.get(path, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _add(client: TestClient, headers: dict[str, str], analysis_id: str, **params: Any) -> str:
    response = client.post(
        f"/api/v1/analyses/{analysis_id}/scenarios",
        json={"mode": "params", "params": {**SHOCK, **params}},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return str(response.json()["scenario_id"])


def _stress(
    client: TestClient, headers: dict[str, str], analysis_id: str, scenario_id: str, **extra: Any
) -> dict[str, Any]:
    response = client.post(
        f"/api/v1/analyses/{analysis_id}/stress-tests",
        json={"scenario_id": scenario_id, **extra},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return dict(response.json())


def _paused_text_run(client: TestClient, headers: dict[str, str]) -> tuple[str, str]:
    analysis_id = _analyse(
        client,
        headers,
        _company(client, headers),
        scenario={"mode": "text", "text": "revenue drops about 12%"},
    )
    status = _get(client, headers, f"/api/v1/analyses/{analysis_id}")
    assert status["status"] == "running" and status["pending_scenario_id"]
    return analysis_id, str(status["pending_scenario_id"])


# --- empty history ----------------------------------------------------------------------------


def test_empty_history_for_an_analysis_without_scenarios(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    analysis_id = _finished(api_client, owner)
    for path in ("scenarios", "stress-tests"):
        assert _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/{path}") == {
            "total": 0,
            "items": [],
        }


def test_history_requires_authentication(api_client: TestClient, owner: dict[str, str]) -> None:
    analysis_id = _finished(api_client, owner)
    for path in ("scenarios", "stress-tests"):
        assert api_client.get(f"/api/v1/analyses/{analysis_id}/{path}").status_code == 401
        bad = {"Authorization": "Bearer not.a.token"}
        assert (
            api_client.get(f"/api/v1/analyses/{analysis_id}/{path}", headers=bad).status_code == 401
        )


# --- scenario history -------------------------------------------------------------------------


def test_standalone_params_scenario_is_listed_with_its_parameters(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    analysis_id = _finished(api_client, owner)
    scenario_id = _add(api_client, owner, analysis_id, horizon_months=18)
    listing = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/scenarios")
    assert listing["total"] == 1
    (item,) = listing["items"]
    assert set(item) == SCENARIO_KEYS
    assert item["id"] == scenario_id
    assert (item["type"], item["origin"], item["status"]) == ("form", "standalone", "validated")
    assert item["name"] == "rev shock"
    assert item["params"]["revenue_change_pct"] == -10.0
    assert item["params"]["horizon_months"] == 18
    assert item["clamped"] == [] and item["mapping_notes"] == [] and item["source_text"] is None
    assert item["created_at"].endswith("Z") or "+" in item["created_at"]
    assert item["updated_at"] >= item["created_at"]


def test_run_origin_preset_scenario_is_listed(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    preset_id = _get(api_client, owner, "/api/v1/scenarios/presets")[0]["preset_id"]
    analysis_id = _finished(api_client, owner, scenario={"mode": "preset", "preset_id": preset_id})
    (item,) = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/scenarios")["items"]
    assert (item["type"], item["origin"], item["status"]) == ("preset", "run", "validated")
    assert item["params"]["name"]


def test_run_origin_params_scenario_is_listed_and_can_be_stress_tested(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    analysis_id = _finished(api_client, owner, scenario={"mode": "params", "params": SHOCK})
    (item,) = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/scenarios")["items"]
    assert (item["type"], item["origin"], item["status"]) == ("form", "run", "validated")
    result = _stress(api_client, owner, analysis_id, item["id"])  # the id from history works
    assert result["scenario_id"] == item["id"]


def test_pending_run_scenario_shows_its_parameters_before_confirmation(
    api_client: TestClient, owner: dict[str, str], translator: FakeChatModel
) -> None:
    analysis_id, scenario_id = _paused_text_run(api_client, owner)
    (item,) = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/scenarios")["items"]
    assert item["id"] == scenario_id
    assert (item["type"], item["origin"], item["status"]) == ("ai", "run", "awaiting_confirmation")
    assert item["params"]["revenue_change_pct"] == -12.0
    assert item["mapping_notes"] == ["mapped the revenue decline"]
    assert item["source_text"] == "revenue drops about 12%"
    shown = item["params"]

    confirmed = api_client.post(f"/api/v1/scenarios/{scenario_id}/confirm", headers=owner)
    assert confirmed.status_code == 200
    (after,) = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/scenarios")["items"]
    assert (after["type"], after["status"]) == ("ai", "validated")  # an ai + validated = confirmed
    assert after["params"] == confirmed.json()["validated_params"]
    assert after["params"]["revenue_change_pct"] == shown["revenue_change_pct"]
    assert after["updated_at"] >= item["updated_at"]


def test_cancelled_run_scenario_stays_in_history(
    api_client: TestClient, owner: dict[str, str], translator: FakeChatModel
) -> None:
    analysis_id, scenario_id = _paused_text_run(api_client, owner)
    assert (
        api_client.post(f"/api/v1/scenarios/{scenario_id}/cancel", headers=owner).status_code == 200
    )
    (item,) = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/scenarios")["items"]
    assert (item["id"], item["status"]) == (scenario_id, "cancelled")
    assert item["params"]["revenue_change_pct"] == -12.0  # the translation is kept


def test_cancelling_the_analysis_marks_its_pending_scenario_cancelled(
    api_client: TestClient, owner: dict[str, str], translator: FakeChatModel
) -> None:
    analysis_id, scenario_id = _paused_text_run(api_client, owner)
    assert (
        api_client.post(f"/api/v1/analyses/{analysis_id}/cancel", headers=owner).status_code == 200
    )
    (item,) = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/scenarios")["items"]
    assert (item["id"], item["status"]) == (scenario_id, "cancelled")


def test_standalone_text_scenario_shows_parameters_then_confirmation(
    api_client: TestClient, owner: dict[str, str], translator: FakeChatModel
) -> None:
    analysis_id = _finished(api_client, owner)
    created = api_client.post(
        f"/api/v1/analyses/{analysis_id}/scenarios",
        json={"mode": "text", "text": "revenue falls"},
        headers=owner,
    )
    assert created.status_code == 201
    scenario_id = created.json()["scenario_id"]
    (item,) = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/scenarios")["items"]
    assert (item["origin"], item["status"]) == ("standalone", "awaiting_confirmation")
    assert item["params"] == created.json()["translated_params"]
    assert item["mapping_notes"] == created.json()["mapping_notes"]
    assert (
        api_client.post(f"/api/v1/scenarios/{scenario_id}/confirm", headers=owner).status_code
        == 200
    )
    (after,) = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/scenarios")["items"]
    assert after["status"] == "validated"


def test_run_and_standalone_scenarios_are_listed_together(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    analysis_id = _finished(api_client, owner, scenario={"mode": "params", "params": SHOCK})
    standalone = _add(api_client, owner, analysis_id, name="second")
    items = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/scenarios")["items"]
    assert [(i["origin"], i["id"]) for i in items][0] == ("standalone", standalone)  # newest first
    assert sorted(i["origin"] for i in items) == ["run", "standalone"]


def test_scenarios_are_ordered_newest_first_and_stable(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    analysis_id = _finished(api_client, owner)
    ids = [_add(api_client, owner, analysis_id, name=f"s{i}") for i in range(4)]
    path = f"/api/v1/analyses/{analysis_id}/scenarios"
    first = _get(api_client, owner, path)
    assert [i["id"] for i in first["items"]] == list(reversed(ids))
    assert _get(api_client, owner, path) == first  # repeated reads give the same order
    stamps = [i["created_at"] for i in first["items"]]
    assert stamps == sorted(stamps, reverse=True)


def test_scenario_history_pages_without_gaps_or_repeats(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    analysis_id = _finished(api_client, owner)
    ids = [_add(api_client, owner, analysis_id, name=f"s{i}") for i in range(5)]
    path = f"/api/v1/analyses/{analysis_id}/scenarios"
    pages = [_get(api_client, owner, f"{path}?limit=2&offset={o}") for o in (0, 2, 4)]
    assert all(p["total"] == 5 for p in pages)
    assert [len(p["items"]) for p in pages] == [2, 2, 1]
    assert [i["id"] for p in pages for i in p["items"]] == list(reversed(ids))
    assert _get(api_client, owner, f"{path}?offset=9")["items"] == []


def test_scenario_history_only_contains_this_analysis(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    first = _finished(api_client, owner)
    second = _finished(api_client, owner)
    mine = _add(api_client, owner, first)
    other = _add(api_client, owner, second)
    assert [
        i["id"] for i in _get(api_client, owner, f"/api/v1/analyses/{first}/scenarios")["items"]
    ] == [mine]
    assert [
        i["id"] for i in _get(api_client, owner, f"/api/v1/analyses/{second}/scenarios")["items"]
    ] == [other]


# --- stress-test history ----------------------------------------------------------------------


def test_stress_history_summarises_each_stored_test(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    analysis_id = _finished(api_client, owner)
    scenario_id = _add(api_client, owner, analysis_id, horizon_months=18)
    created = _stress(api_client, owner, analysis_id, scenario_id)
    listing = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/stress-tests")
    assert listing["total"] == 1
    (item,) = listing["items"]
    assert set(item) == STRESS_KEYS  # a summary: no trajectories, KPIs or waterfall
    assert item["id"] == created["id"]
    assert (item["analysis_id"], item["scenario_id"]) == (analysis_id, scenario_id)
    assert item["scenario_name"] == "rev shock"
    assert item["horizon_months"] == created["horizon_months"] == 18
    assert item["breach_policy_id"] is None
    assert item["result_hash"] == created["result_hash"]
    assert item["created_at"] == created["created_at"]
    detail = _get(api_client, owner, f"/api/v1/stress-tests/{item['id']}")
    assert item["rules_evaluated"] == len(detail["breaches"])
    assert item["breached_rules"] == [
        b["rule"] for b in detail["breaches"] if b["status"] == "breached"
    ]


def test_stress_history_reports_the_policy_and_breaches(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    analysis_id = _finished(api_client, owner)
    scenario_id = _add(api_client, owner, analysis_id)
    policy = api_client.post(
        "/api/v1/breach-policies",
        json={"name": "tight", "runway_months": 36, "dscr": 10, "interest_coverage": 10},
        headers=owner,
    )
    assert policy.status_code == 201, policy.text
    _stress(api_client, owner, analysis_id, scenario_id)
    _stress(api_client, owner, analysis_id, scenario_id, breach_policy_id=policy.json()["id"])
    newest, oldest = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/stress-tests")[
        "items"
    ]
    assert newest["breach_policy_id"] == policy.json()["id"] and oldest["breach_policy_id"] is None
    assert len(newest["breached_rules"]) >= len(
        oldest["breached_rules"]
    )  # tight policy breaches more


def test_stress_history_is_newest_first_stable_and_pages(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    analysis_id = _finished(api_client, owner)
    scenario_ids = [_add(api_client, owner, analysis_id, name=f"s{i}") for i in range(3)]
    created = [_stress(api_client, owner, analysis_id, s)["id"] for s in scenario_ids]
    path = f"/api/v1/analyses/{analysis_id}/stress-tests"
    full = _get(api_client, owner, path)
    assert [i["id"] for i in full["items"]] == list(reversed(created))
    assert _get(api_client, owner, path) == full
    paged = [_get(api_client, owner, f"{path}?limit=2&offset={o}") for o in (0, 2)]
    assert [i["id"] for p in paged for i in p["items"]] == list(reversed(created))
    assert all(p["total"] == 3 for p in paged)


def test_stress_history_only_contains_this_analysis(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    first, second = _finished(api_client, owner), _finished(api_client, owner)
    a = _stress(api_client, owner, first, _add(api_client, owner, first))["id"]
    b = _stress(api_client, owner, second, _add(api_client, owner, second))["id"]
    assert [
        i["id"] for i in _get(api_client, owner, f"/api/v1/analyses/{first}/stress-tests")["items"]
    ] == [a]
    assert [
        i["id"] for i in _get(api_client, owner, f"/api/v1/analyses/{second}/stress-tests")["items"]
    ] == [b]


# --- ownership and validation -----------------------------------------------------------------


def test_another_user_cannot_read_scenario_or_stress_history(
    api_client: TestClient,
    owner: dict[str, str],
    intruder: dict[str, str],
    translator: FakeChatModel,
) -> None:
    analysis_id = _finished(api_client, owner)
    scenario_id = _add(api_client, owner, analysis_id)
    _stress(api_client, owner, analysis_id, scenario_id)
    paused_id, _ = _paused_text_run(api_client, owner)
    for target in (analysis_id, paused_id):
        for path in ("scenarios", "stress-tests"):
            response = api_client.get(f"/api/v1/analyses/{target}/{path}", headers=intruder)
            assert response.status_code == 404
            assert response.json()["error"]["code"] == "NOT_FOUND"
            assert scenario_id not in response.text
    # the intruder's own analysis does not leak the owner's rows either
    own = _finished(api_client, intruder)
    for path in ("scenarios", "stress-tests"):
        assert _get(api_client, intruder, f"/api/v1/analyses/{own}/{path}")["total"] == 0


@pytest.mark.parametrize("path", ["scenarios", "stress-tests"])
def test_unknown_and_malformed_analysis_ids_are_not_found(
    api_client: TestClient, owner: dict[str, str], path: str
) -> None:
    for analysis_id in (str(uuid.uuid4()), "not-a-uuid"):
        response = api_client.get(f"/api/v1/analyses/{analysis_id}/{path}", headers=owner)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "NOT_FOUND"


@pytest.mark.parametrize("path", ["scenarios", "stress-tests"])
@pytest.mark.parametrize("query", ["limit=0", "limit=201", "offset=-1", "limit=abc"])
def test_paging_parameters_are_validated(
    api_client: TestClient, owner: dict[str, str], path: str, query: str
) -> None:
    analysis_id = _finished(api_client, owner)
    response = api_client.get(f"/api/v1/analyses/{analysis_id}/{path}?{query}", headers=owner)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_reading_history_changes_nothing(
    api_client: TestClient,
    owner: dict[str, str],
    api_session_factory: sessionmaker[Session],
) -> None:
    analysis_id = _finished(api_client, owner)
    scenario_id = _add(api_client, owner, analysis_id)
    _stress(api_client, owner, analysis_id, scenario_id)

    def snapshot() -> tuple[Any, ...]:
        with api_session_factory() as session:
            scenarios = session.scalars(select(Scenario).order_by(Scenario.id)).all()
            stress = session.scalars(select(StressComparison).order_by(StressComparison.id)).all()
            return (
                [
                    (s.id, s.status, s.updated_at, json.dumps(s.params, sort_keys=True))
                    for s in scenarios
                ],
                [(c.id, c.result_hash) for c in stress],
                session.scalar(select(func.count()).select_from(AuditLog)),
            )

    before = snapshot()
    for _ in range(3):
        for path in ("scenarios", "stress-tests"):
            _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/{path}")
    assert snapshot() == before  # no rows written, no audit entries added


def test_history_endpoints_leave_the_existing_stress_workflow_unchanged(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    analysis_id = _finished(api_client, owner)
    scenario_id = _add(api_client, owner, analysis_id)
    first = _stress(api_client, owner, analysis_id, scenario_id)
    _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/stress-tests")
    again = _stress(api_client, owner, analysis_id, scenario_id)
    assert again["result_hash"] == first["result_hash"]  # same inputs, same result
    assert (
        _get(api_client, owner, f"/api/v1/stress-tests/{first['id']}")["result_hash"]
        == first["result_hash"]
    )
