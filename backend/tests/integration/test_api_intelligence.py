"""Specialist findings and the grounded explanation over the real API, offline.

Companies are entered the manual way (as the website does); every LLM is a local fake.
"""

from __future__ import annotations

import copy
import json
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from backend.agents.llm import ProviderUnavailable
from backend.app.services.intelligence import LEGACY_NOTE, OPEX_NOTE
from backend.database.models import AgentRun
from backend.tests.integration.conftest import synthetic_company_body
from backend.tests.integration.test_api_manual_workflow import _analyse, _company_with, _periods

AGENTS = ["financial", "market", "operational", "macro"]


@pytest.fixture()
def owner(make_user: Any) -> dict[str, str]:
    headers: dict[str, str] = make_user("intel@example.com")
    return headers


def _analysis(client: TestClient, owner: dict[str, str]) -> str:
    company_id = _company_with(client, owner, _periods(14))
    body = _analyse(client, owner, company_id)
    return str(body.get("id") or body["analysis_id"])


def _findings(client: TestClient, owner: dict[str, str], analysis_id: str) -> dict[str, Any]:
    response = client.get(f"/api/v1/analyses/{analysis_id}/findings", headers=owner)
    assert response.status_code == 200, response.text
    return {item["agent"]: item for item in response.json()["items"]}


class _Model:
    def __init__(self, reply: Any) -> None:
        self.reply = reply
        self.prompts: list[tuple[str, str]] = []

    def complete(self, *, system: str, user: str) -> str:
        self.prompts.append((system, user))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply(json.loads(user)) if callable(self.reply) else str(self.reply)


def _explain(
    client: TestClient,
    owner: dict[str, str],
    analysis_id: str,
    monkeypatch: pytest.MonkeyPatch,
    model: _Model | None,
) -> dict[str, Any]:
    monkeypatch.setattr("backend.app.api.analyses.get_chat_model", lambda: model)
    response = client.post(f"/api/v1/analyses/{analysis_id}/ai-explanation", headers=owner)
    assert response.status_code == 200, response.text
    return response.json()


def _reply(**overrides: str) -> Any:
    """A reply covering every item it is sent; ``overrides`` replace those fields in all of them."""

    def build(facts: dict[str, Any]) -> str:
        fields = {"implication": "Cash could become tight.", "investigate": "Check collections."}
        return json.dumps(
            {
                "items": [
                    {"id": item["id"], **fields, **overrides}
                    for item in facts["indicators_scoring_50_or_more"]
                ]
            }
        )

    return build


def test_manual_company_gets_findings_for_all_four_specialists(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    analysis_id = _analysis(api_client, owner)
    items = _findings(api_client, owner, analysis_id)
    assert list(items) == AGENTS
    risks = api_client.get(f"/api/v1/analyses/{analysis_id}/risks", headers=owner).json()
    stored = {
        m["formula_id"]: m["value"]
        for dim in risks["dimensions"].values()
        for m in dim["metrics"]
    }
    financial = items["financial"]
    assert financial["data_status"] == "analysed" and financial["evidence"]
    for item in financial["evidence"]:
        assert item["value"] == stored[item["metric_id"]]  # the engine's value, not a new one
        assert item["name"] and item["dimension"] in financial["dimensions"]
    assert financial["ai_commentary"] is None
    assert "turned off" in financial["ai_commentary_note"]
    # a hand-entered company has no exposures, supplier shares or macro series
    assert items["macro"]["data_status"] == "unavailable"
    assert [e["basis"] for e in items["macro"]["evidence"]] == ["assumption"]
    reasons = {u["metric_id"]: u["reason"] for u in items["market"]["unavailable"]}
    # no market indicator can be scored for this company; what was left out is still listed
    assert reasons["fx_exposure_score"] == "no foreign-currency exposure was entered"
    assert reasons["commodity_exposure_score"]
    assert {u["metric_id"] for u in items["operational"]["unavailable"]} >= {
        "supplier_concentration",
        "single_source_flags",
    }


def test_findings_belong_to_their_owner(
    api_client: TestClient, owner: dict[str, str], make_user: Any
) -> None:
    analysis_id = _analysis(api_client, owner)
    other = make_user("intel-other@example.com")
    for method, path in (("get", "findings"), ("post", "ai-explanation")):
        response = getattr(api_client, method)(
            f"/api/v1/analyses/{analysis_id}/{path}", headers=other
        )
        assert response.status_code == 404


def test_explanation_without_a_provider_is_deterministic(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    analysis_id = _analysis(api_client, owner)
    body = _explain(api_client, owner, analysis_id, monkeypatch, None)
    assert body["source"] == "deterministic"
    assert body["fallback_reason"] == "no AI provider is configured"
    keys = [s["key"] for s in body["sections"]]
    assert keys == ["overall", "weaknesses", "reasons", "implications", "investigate"]
    assert body["facts"][0].startswith("Composite risk score: ")
    assert "not financial advice" in body["disclaimer"]
    # new runs read flows over twelve months, so there is no period-length warning
    assert not any(fact.startswith("Read with care: ") for fact in body["facts"])


def test_grounded_ai_text_is_used_and_the_score_is_not_changed(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    analysis_id = _analysis(api_client, owner)
    url = f"/api/v1/analyses/{analysis_id}/risks"
    before = api_client.get(url, headers=owner).json()

    model = _Model(_reply())
    body = _explain(api_client, owner, analysis_id, monkeypatch, model)
    assert body["source"] == "ai" and body["fallback_reason"] is None
    sections = {s["key"]: s["body"] for s in body["sections"]}
    # figures are written by the application, the interpretation per item by the model
    assert f"{before['composite']['score']:.1f}" in sections["overall"]
    assert "Cash could become tight." in sections["implications"]
    assert "Check collections." in sections["investigate"]
    assert "application text" not in sections["implications"]
    assert "(assumption)" in sections["implications"]
    assert api_client.get(url, headers=owner).json() == before
    system, user = model.prompts[0]
    assert "Do not write any number" in system
    # structured findings only: no company name, no credential
    assert "composite_risk_score" in user and "Hand" not in user and "intel@" not in user


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        (_reply(implication="Revenue will fall by 37 percent."), "passed the checks"),
        (_reply(investigate="Losses may reach 1,250,000."), "passed the checks"),
        ("not json at all", "expected format"),
        ('{"items": "none"}', "expected format"),
        ('{"overall": "Fine."}', "expected format"),
        ('{"items": [{"id": "I99", "implication": "x", "investigate": "y"}]}', "passed"),
        (ProviderUnavailable("HTTP 503 secret-detail"), "did not respond"),
    ],
)
def test_unusable_ai_replies_fall_back_to_deterministic_text(
    api_client: TestClient,
    owner: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    reply: Any,
    reason: str,
) -> None:
    analysis_id = _analysis(api_client, owner)
    body = _explain(api_client, owner, analysis_id, monkeypatch, _Model(reply))
    assert body["source"] == "deterministic" and reason in body["fallback_reason"]
    text = json.dumps(body)
    assert "37 percent" not in text and "secret-detail" not in text
    assert body["sections"][0]["body"].startswith("The composite risk score is ")


def test_evidence_carries_ids_definitions_and_basis(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    analysis_id = _analysis(api_client, owner)
    model = _Model(_reply())
    body = _explain(api_client, owner, analysis_id, monkeypatch, model)
    sent = json.loads(model.prompts[0][1])
    items = sent["indicators_scoring_50_or_more"]
    assert [item["id"] for item in items] == [f"I{n}" for n in range(1, len(items) + 1)]
    for item in items:
        assert item["dimension"] and item["definition"] and item["scoring_direction"]
        assert item["basis"].startswith(
            ("observed in company data", "assumption, not company data", "partly assumed")
        )
    by_name = {item["indicator"].split(" = ")[0].split(" (risk")[0]: item for item in items}
    assert by_name["GDP Sensitivity"]["basis"].startswith("assumption, not company data")
    assert " = " not in by_name["GDP Sensitivity"]["indicator"]  # no assumed value as a fact

    # the macro score of a hand-entered company rests on an assumption, and the user is told
    note = (
        "Macroeconomic Exposure: this score rests entirely on assumptions or default values, "
        "not on company data."
    )
    assert note in sent["scores_resting_on_assumptions"]
    assert note in body["facts"]
    fallback = _explain(api_client, owner, analysis_id, monkeypatch, None)
    assert note in fallback["sections"][0]["body"]
    assert "GDP Sensitivity" not in fallback["sections"][1]["body"]  # not listed as a weakness


def test_opex_rigidity_is_disclosed_as_a_fixed_assumption(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    analysis_id = _analysis(api_client, owner)
    opex = next(
        e
        for e in _findings(api_client, owner, analysis_id)["operational"]["evidence"]
        if e["metric_id"] == "opex_rigidity"
    )
    assert opex["basis"] == "assumption" and "0.50" in opex["basis_note"]
    model = _Model(_reply())
    body = _explain(api_client, owner, analysis_id, monkeypatch, model)
    assert OPEX_NOTE in json.loads(model.prompts[0][1])["scores_resting_on_assumptions"]
    assert OPEX_NOTE in body["facts"]
    fallback = _explain(api_client, owner, analysis_id, monkeypatch, None)
    assert OPEX_NOTE in fallback["sections"][0]["body"]


def test_an_older_analysis_says_its_provenance_was_not_recorded(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch,
    api_session_factory: sessionmaker[Session],
) -> None:
    analysis_id = _analysis(api_client, owner)
    # rewrite the stored run as one from before specialist evidence was recorded
    with api_session_factory() as session:
        run = session.scalars(
            select(AgentRun).where(AgentRun.analysis_id == UUID(analysis_id))
        ).one()
        state = copy.deepcopy(run.final_state)
        assert state is not None
        for finding in state["findings"].values():
            finding.update(tool_calls_summary="", drivers=[], narrative="Earlier summary.")
        run.final_state = state
        session.commit()

    assert {f["data_status"] for f in _findings(api_client, owner, analysis_id).values()} == {
        "not_recorded"
    }
    model = _Model(_reply())
    body = _explain(api_client, owner, analysis_id, monkeypatch, model)
    sent = json.loads(model.prompts[0][1])
    assert sent["indicators_scoring_50_or_more"]
    for item in sent["indicators_scoring_50_or_more"]:
        assert item["basis"].startswith("unknown: provenance was not recorded")
        assert "[provenance not recorded]" in item["indicator"]
    assert LEGACY_NOTE in sent["scores_resting_on_assumptions"]
    assert LEGACY_NOTE in body["facts"]
    assert "observed in company data" not in model.prompts[0][1]
    fallback = _explain(api_client, owner, analysis_id, monkeypatch, None)
    assert LEGACY_NOTE in fallback["sections"][0]["body"]
    assert "[provenance not recorded]" in fallback["sections"][1]["body"]


def test_new_runs_are_not_marked_as_unannualised(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    analysis_id = _analysis(api_client, owner)  # monthly data
    items = _explain(api_client, owner, analysis_id, monkeypatch, _Model(_reply()))["items"]
    assert items and not any(item["reading_note"] for item in items)


def test_an_older_run_keeps_its_period_notes_and_stored_scores(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch,
    api_session_factory: sessionmaker[Session],
) -> None:
    analysis_id = _analysis(api_client, owner)  # monthly data
    url = f"/api/v1/analyses/{analysis_id}/risks"
    # a run stored before registry 2.0.0 has no coverage record in its composite
    with api_session_factory() as session:
        run = session.scalars(
            select(AgentRun).where(AgentRun.analysis_id == UUID(analysis_id))
        ).one()
        state = copy.deepcopy(run.final_state)
        assert state is not None
        del state["composite"]["coverage"]
        run.final_state = state
        session.commit()
    before = api_client.get(url, headers=owner).json()
    assert before["coverage"] is None

    model = _Model(_reply())
    items = _explain(api_client, owner, analysis_id, monkeypatch, model)["items"]
    noted = {item["name"] for item in items if item["reading_note"]}
    assert noted == {"Days Payables Outstanding (DPO)"}  # the one flow ratio listed here
    assert all(
        item["reading_note"].startswith("Not annualised: computed from one month")
        for item in items
        if item["reading_note"]
    )
    assert "Not annualised: computed" not in model.prompts[0][1]  # the request is unchanged
    assert api_client.get(url, headers=owner).json() == before  # nothing was recalculated


def test_anomalies_are_explained_only_when_detection_ran(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    company_id = api_client.post(
        "/api/v1/companies", json=synthetic_company_body(), headers=owner
    ).json()["id"]
    response = api_client.post(
        f"/api/v1/companies/{company_id}/analyses", json={"include_ml": True}, headers=owner
    )
    analysis_id = response.json()["analysis_id"]
    model = _Model(_reply())
    body = _explain(api_client, owner, analysis_id, monkeypatch, model)
    assert "unusual_periods_experimental_detector" in model.prompts[0][1]
    assert any(s["key"] == "anomalies" for s in body["sections"])


# --- what-if comparisons and minimum intervention ------------------------------------------------


def test_what_if_runs_on_manual_data_and_stores_nothing(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    analysis_id = _analysis(api_client, owner)
    base = f"/api/v1/analyses/{analysis_id}"
    risks = api_client.get(f"{base}/risks", headers=owner).json()

    options = api_client.get(f"{base}/counterfactuals", headers=owner)
    assert options.status_code == 200, options.text
    assert [lever["field"] for lever in options.json()["levers"]] == [
        "revenue_change_pct",
        "cogs_change_pct",
        "opex_change_pct",
        "ar_days_change",
    ]
    compared = api_client.post(
        f"{base}/counterfactuals", json={"changes": {"opex_change_pct": -6}}, headers=owner
    )
    assert compared.status_code == 200, compared.text
    body = compared.json()
    assert body["indicators"] and body["warnings"] and body["label"].startswith("Simulated")

    found = api_client.post(
        f"{base}/minimum-intervention",
        json={"goal": {"type": "target", "metric": "final_cash", "value": 1e15}},
        headers=owner,
    )
    assert found.status_code == 200, found.text
    assert found.json()["status"] == "not_feasible"

    # the baseline is untouched and no scenario or stress test was created
    assert api_client.get(f"{base}/risks", headers=owner).json() == risks
    assert api_client.get(f"{base}/scenarios", headers=owner).json()["total"] == 0
    assert api_client.get(f"{base}/counterfactuals", headers=owner).json() == options.json()


@pytest.mark.parametrize(
    ("path", "payload"),
    [
        ("counterfactuals", {"changes": {"opex_change_pct": -50}}),
        ("counterfactuals", {"changes": {"capex_change_pct": -5}}),
        ("counterfactuals", {"changes": {"opex_change_pct": -3}, "horizon_months": 60}),
        ("minimum-intervention", {"goal": {"type": "target", "metric": "final_cash"}}),
        ("minimum-intervention", {"goal": {"type": "clear_breaches"}, "levers": ["capex"]}),
    ],
)
def test_what_if_requests_outside_the_rules_are_422(
    api_client: TestClient, owner: dict[str, str], path: str, payload: dict[str, Any]
) -> None:
    analysis_id = _analysis(api_client, owner)
    response = api_client.post(
        f"/api/v1/analyses/{analysis_id}/{path}", json=payload, headers=owner
    )
    assert response.status_code == 422, response.text


def test_what_if_explains_thin_data_and_changed_data(
    api_client: TestClient, owner: dict[str, str], make_user: Any
) -> None:
    thin = _company_with(api_client, owner, _periods(3))
    analysis = _analyse(api_client, owner, thin)
    analysis_id = analysis.get("id") or analysis["analysis_id"]
    url = f"/api/v1/analyses/{analysis_id}/counterfactuals"
    refused = api_client.get(url, headers=owner)
    assert refused.status_code == 422 and "12" in refused.json()["error"]["message"]
    assert api_client.get(url, headers=make_user("intel-x@example.com")).status_code == 404

    company_id = _company_with(api_client, owner, _periods(14))
    analysis = _analyse(api_client, owner, company_id)
    analysis_id = analysis.get("id") or analysis["analysis_id"]
    added = api_client.post(
        f"/api/v1/companies/{company_id}/financials",
        json={"periods": _periods(15)[14:], "currency": "INR", "unit": "units"},
        headers=owner,
    )
    assert added.status_code == 201, added.text
    stale = api_client.get(f"/api/v1/analyses/{analysis_id}/counterfactuals", headers=owner)
    assert stale.status_code == 409 and "changed" in stale.json()["error"]["message"]


def test_an_incomplete_score_says_it_is_not_evidence_of_lower_risk(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    analysis_id = _analysis(api_client, owner)  # no exposures or supplier shares entered
    body = _explain(api_client, owner, analysis_id, monkeypatch, None)
    note = next(fact for fact in body["facts"] if fact.startswith("Incomplete score: "))
    assert "not evidence of lower risk" in note
    assert note in body["sections"][0]["body"]


def test_a_partial_score_gets_a_range_and_no_category_when_it_spans_several(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    analysis_id = _analysis(api_client, owner)  # no exposures, supplier or customer shares
    status = api_client.get(f"/api/v1/analyses/{analysis_id}", headers=owner).json()
    risks = api_client.get(f"/api/v1/analyses/{analysis_id}/risks", headers=owner).json()
    span = status["possible_range"]
    assert span == risks["composite"]["possible_range"] and span["indicators_left_out"] > 0
    assert span["low"] <= status["composite_score"] <= span["high"]
    assert not span["category_determined"] and status["severity"] is None
    assert risks["composite"]["severity"] == ""
    for dimension in risks["dimensions"].values():
        if not dimension["possible_range"]["category_determined"]:
            assert dimension["severity"] == ""
    body = _explain(api_client, owner, analysis_id, monkeypatch, None)
    assert body["facts"][0].startswith(
        f"Composite risk score: {status['composite_score']:.1f} out of 100 "
        "(category not determined: possible range "
    )


def test_bankruptcy_models_are_a_separate_output_that_changes_nothing(
    api_client: TestClient, owner: dict[str, str], make_user: Any
) -> None:
    analysis_id = _analysis(api_client, owner)  # 14 manual months, no cash-flow figures
    url = f"/api/v1/analyses/{analysis_id}/bankruptcy-models"
    before = api_client.get(f"/api/v1/analyses/{analysis_id}", headers=owner).json()
    response = api_client.get(url, headers=owner)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["experimental"] and body["status"] == "insufficient_inputs"
    assert {"ocf", "capex", "lt_debt"} <= set(body["missing_inputs"]) and body["models"] == []
    assert api_client.get(f"/api/v1/analyses/{analysis_id}", headers=owner).json() == before
    assert api_client.get(url, headers=make_user("other-bm@example.com")).status_code == 404
    assert api_client.get(url).status_code == 401


def test_anomaly_detection_and_bankruptcy_models_both_run_for_one_analysis(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    company_id = api_client.post(
        "/api/v1/companies", json=synthetic_company_body(), headers=owner
    ).json()["id"]
    analysis = _analyse(api_client, owner, company_id, include_ml=True)
    base = f"/api/v1/analyses/{analysis['id']}"
    assert analysis["status"] == "completed"
    anomalies = api_client.get(f"{base}/anomalies", headers=owner)
    assert anomalies.status_code == 200, anomalies.text
    assert "isolation" in anomalies.text.lower()
    body = api_client.get(f"{base}/bankruptcy-models", headers=owner).json()
    assert body["status"] in ("scored", "unavailable") and len(body["models"]) == 4
    assert any("synthetic" in warning for warning in body["warnings"])
