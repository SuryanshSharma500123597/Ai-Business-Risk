"""M8 P1 step 7: ``GET /analyses/{id}/explanations`` (stored at run end, read-only)."""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from backend.agents import graph as graph_module
from backend.app.services import analyses as analyses_service
from backend.app.services import explanations as explanations_service
from backend.app.services.analyses import AnalysisRunner
from backend.app.services.explanations import DERIVED_ON_READ_CAVEAT, DETAIL_MISSING_CAVEAT
from backend.database.models import Analysis, Explanation, RiskAssessment
from backend.tests.agents.fakes import FakeChatModel
from backend.tests.integration.conftest import synthetic_company_body

Headers = Callable[[str], dict[str, str]]
LAYERS = ["deterministic", "shap", "counterfactual", "narrative"]
SCENARIO = json.dumps(
    {
        "candidate": {"name": "ai shock", "revenue_change_pct": -12.0},
        "mapping_notes": ["mapped the revenue decline"],
    }
)


@pytest.fixture()
def owner(make_user: Headers) -> dict[str, str]:
    return make_user("owner@example.com")


def _analyse(client: TestClient, headers: dict[str, str], **body: Any) -> str:
    company = client.post("/api/v1/companies", json=synthetic_company_body(), headers=headers)
    assert company.status_code == 201, company.text
    accepted = client.post(
        f"/api/v1/companies/{company.json()['id']}/analyses", json=body, headers=headers
    )
    assert accepted.status_code == 202, accepted.text
    return str(accepted.json()["analysis_id"])


def _get(client: TestClient, headers: dict[str, str], path: str) -> Any:
    response = client.get(path, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _explanations(client: TestClient, headers: dict[str, str], analysis_id: str) -> Any:
    return _get(client, headers, f"/api/v1/analyses/{analysis_id}/explanations")


def _layer(body: Any, name: str) -> dict[str, Any]:
    return dict(next(item for item in body["layers"] if item["layer"] == name))


def _stored(factory: sessionmaker[Session], analysis_id: str) -> dict[str, Explanation]:
    with factory() as session:
        rows = session.scalars(
            select(Explanation).where(Explanation.analysis_id == uuid.UUID(analysis_id))
        ).all()
        session.expunge_all()
        return {row.layer: row for row in rows}


def _count(factory: sessionmaker[Session]) -> int:
    with factory() as session:
        return int(session.scalar(select(func.count()).select_from(Explanation)) or 0)


# --- stored at run end; served unchanged ----------------------------------------------------


def test_layers_are_stored_at_run_end_and_served_in_frozen_order(
    api_client: TestClient, owner: dict[str, str], api_session_factory: sessionmaker[Session]
) -> None:
    analysis_id = _analyse(api_client, owner, include_ml=True)
    stored = _stored(api_session_factory, analysis_id)
    assert set(stored) == {"deterministic", "shap"}  # deferred layers are never stored
    body = _explanations(api_client, owner, analysis_id)
    assert [item["layer"] for item in body["layers"]] == LAYERS
    for item in body["layers"]:
        assert set(item) == {"layer", "payload", "caveats"}
    for name in ("deterministic", "shap"):
        layer = _layer(body, name)
        assert layer["payload"] == stored[name].payload
        assert layer["caveats"] == stored[name].caveats
        assert layer["payload"]["status"] == "available"
        assert DERIVED_ON_READ_CAVEAT not in layer["caveats"]
    for name in ("counterfactual", "narrative"):
        assert _layer(body, name)["payload"]["status"] == "unavailable"


def test_deterministic_layer_agrees_with_risks(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    analysis_id = _analyse(api_client, owner)
    risks = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/risks")
    payload = _layer(_explanations(api_client, owner, analysis_id), "deterministic")["payload"]
    assert payload["composite"]["score"] == risks["composite"]["score"]
    assert payload["composite"]["severity"] == risks["composite"]["severity"]
    assert payload["weights_version"] == risks["composite"]["weights_version"]
    assert payload["metric_detail_available"] is risks["detail_available"] is True
    assert abs(payload["additivity"]["residual"]) < 1e-9
    for dim in payload["dimensions"]:
        expected = risks["dimensions"][dim["dimension"]]
        assert dim["score"] == expected["score"]
        assert dim["contribution"] == risks["composite"]["contributions"][dim["dimension"]]
        by_id = {m["formula_id"]: m for m in expected["metrics"]}
        for metric in dim["metrics"]:
            if metric["score"] is None:
                continue
            assert metric["score"] == by_id[metric["formula_id"]]["score"]
            assert metric["value"] == by_id[metric["formula_id"]]["value"]
            assert metric["band_source"] == by_id[metric["formula_id"]]["band_source"]


def test_shap_layer_agrees_with_anomalies(api_client: TestClient, owner: dict[str, str]) -> None:
    analysis_id = _analyse(api_client, owner, include_ml=True)
    anomalies = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}/anomalies")["items"]
    payload = _layer(_explanations(api_client, owner, analysis_id), "shap")["payload"]
    assert anomalies and payload["anomaly_count"] == len(anomalies)
    by_period = {a["period"]: a for a in anomalies}
    for anomaly in payload["anomalies"]:
        expected = by_period[anomaly["period"]]
        assert anomaly["score"] == expected["score"]
        assert [(d["feature"], d["attribution"]) for d in anomaly["drivers"]] == [
            (d["feature"], d["value"]) for d in expected["top_drivers"]
        ]


def test_without_ml_the_shap_layer_says_why(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    analysis_id = _analyse(api_client, owner)
    shap = _layer(_explanations(api_client, owner, analysis_id), "shap")
    assert shap["payload"]["status"] == "unavailable"
    assert "include_ml=false" in shap["payload"]["reason"]


def test_repeated_reads_are_identical_and_write_nothing(
    api_client: TestClient, owner: dict[str, str], api_session_factory: sessionmaker[Session]
) -> None:
    analysis_id = _analyse(api_client, owner, include_ml=True)
    before = _count(api_session_factory)
    first = _explanations(api_client, owner, analysis_id)
    second = _explanations(api_client, owner, analysis_id)
    assert first == second
    assert _count(api_session_factory) == before == 2


def test_text_scenario_explanations_are_stored_after_confirmation(
    api_client: TestClient,
    owner: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    api_session_factory: sessionmaker[Session],
) -> None:
    model = FakeChatModel({"scenario": SCENARIO})
    monkeypatch.setattr(analyses_service, "get_chat_model", lambda: model)
    analysis_id = _analyse(api_client, owner, scenario={"mode": "text", "text": "revenue falls"})
    status = _get(api_client, owner, f"/api/v1/analyses/{analysis_id}")
    paused = api_client.get(f"/api/v1/analyses/{analysis_id}/explanations", headers=owner)
    assert paused.status_code == 409  # not finished: awaiting confirmation
    assert paused.json()["error"]["details"] == {"status": "running"}
    assert _stored(api_session_factory, analysis_id) == {}
    confirm = api_client.post(
        f"/api/v1/scenarios/{status['pending_scenario_id']}/confirm", headers=owner
    )
    assert confirm.status_code == 200, confirm.text
    assert set(_stored(api_session_factory, analysis_id)) == {"deterministic", "shap"}
    assert _layer(_explanations(api_client, owner, analysis_id), "deterministic")["payload"][
        "status"
    ] == "available"


# --- missing data, legacy analyses, write failures --------------------------------------


def test_missing_risk_detail_is_stated_not_invented(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(analyses_service, "_build_risk_rows", lambda *args: None)
    analysis_id = _analyse(api_client, owner)
    layer = _layer(_explanations(api_client, owner, analysis_id), "deterministic")
    assert layer["payload"]["metric_detail_available"] is False
    assert DETAIL_MISSING_CAVEAT in layer["caveats"]
    assert all(
        m["value"] is None and m["band_source"] is None
        for d in layer["payload"]["dimensions"]
        for m in d["metrics"]
    )
    assert abs(layer["payload"]["additivity"]["residual"]) < 1e-9  # scores stay complete


def test_analyses_finished_before_step_7_are_derived_on_read_without_writing(
    api_client: TestClient, owner: dict[str, str], api_session_factory: sessionmaker[Session]
) -> None:
    analysis_id = _analyse(api_client, owner, include_ml=True)
    stored_body = _explanations(api_client, owner, analysis_id)
    with api_session_factory() as session:  # as if it finished before explanations existed
        for row in session.scalars(select(Explanation)):
            session.delete(row)
        session.commit()
    derived = _explanations(api_client, owner, analysis_id)
    assert _count(api_session_factory) == 0  # GET never writes
    for name in ("deterministic", "shap"):
        layer = _layer(derived, name)
        assert layer["payload"] == _layer(stored_body, name)["payload"]
        assert layer["caveats"][-1] == DERIVED_ON_READ_CAVEAT


def test_a_failed_explanation_build_never_affects_the_run(
    api_client: TestClient,
    owner: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    api_session_factory: sessionmaker[Session],
) -> None:
    def broken(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("builder bug")

    monkeypatch.setattr(explanations_service, "build_layers", broken)
    analysis_id = _analyse(api_client, owner)
    assert _get(api_client, owner, f"/api/v1/analyses/{analysis_id}")["status"] == "completed"
    assert _stored(api_session_factory, analysis_id) == {}
    with api_session_factory() as session:  # risk detail was still written
        count = session.scalar(
            select(func.count())
            .select_from(RiskAssessment)
            .where(RiskAssessment.analysis_id == uuid.UUID(analysis_id))
        )
    assert count and count > 0


def test_needs_review_analyses_are_explained(
    api_client: TestClient, owner: dict[str, str], api_session_factory: sessionmaker[Session]
) -> None:
    analysis_id = _analyse(api_client, owner)
    with api_session_factory() as session:
        analysis = session.get(Analysis, uuid.UUID(analysis_id))
        assert analysis is not None
        analysis.status = "needs_review"
        session.commit()
    body = _explanations(api_client, owner, analysis_id)
    assert _layer(body, "deterministic")["payload"]["status"] == "available"


# --- state and access guards ------------------------------------------------------------


def test_unfinished_and_failed_analyses_are_409(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def crashing_ml_node() -> Any:
        def ml_anomaly(state: Any) -> Any:
            raise RuntimeError("boom")

        return ml_anomaly

    with monkeypatch.context() as patch:
        patch.setattr(graph_module, "make_ml_anomaly_node", crashing_ml_node)
        failed_id = _analyse(api_client, owner)
    with monkeypatch.context() as patch:
        patch.setattr(AnalysisRunner, "start", lambda *args, **kwargs: None)
        pending_id = _analyse(api_client, owner)
    for analysis_id, status in ((failed_id, "failed"), (pending_id, "pending")):
        response = api_client.get(f"/api/v1/analyses/{analysis_id}/explanations", headers=owner)
        assert response.status_code == 409
        error = response.json()["error"]
        assert (error["code"], error["details"]) == ("RUN_STATE_INVALID", {"status": status})


def test_explanations_are_owner_only(
    api_client: TestClient, owner: dict[str, str], make_user: Headers
) -> None:
    analysis_id = _analyse(api_client, owner)
    path = f"/api/v1/analyses/{analysis_id}/explanations"
    intruder = make_user("intruder@example.com")
    foreign = api_client.get(path, headers=intruder)
    assert foreign.status_code == 404
    assert foreign.json()["error"]["code"] == "NOT_FOUND"
    assert api_client.get(path).status_code == 401
    for bad in ("not-a-uuid", str(uuid.uuid4())):
        response = api_client.get(f"/api/v1/analyses/{bad}/explanations", headers=owner)
        assert response.status_code == 404


def test_company_deletion_removes_explanations(
    api_client: TestClient, owner: dict[str, str], api_session_factory: sessionmaker[Session]
) -> None:
    analysis_id = _analyse(api_client, owner, include_ml=True)
    assert _count(api_session_factory) == 2
    with api_session_factory() as session:
        analysis = session.get(Analysis, uuid.UUID(analysis_id))
        assert analysis is not None
        company_id = analysis.company_id
    assert api_client.delete(f"/api/v1/companies/{company_id}", headers=owner).status_code == 204
    assert _count(api_session_factory) == 0
