"""The website's manual-data workflow: enter monthly periods, analyse, stress, read history.

The periods are written out by hand in the shape the entry form sends, not taken from the
synthetic generator.
"""

from __future__ import annotations

from calendar import monthrange
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.tests.integration.conftest import synthetic_company_body

Headers = Callable[[str], dict[str, str]]

SCENARIO = {"name": "Sales fall", "revenue_change_pct": -15.0, "horizon_months": 12}


def _periods(count: int, **overrides: Any) -> list[dict[str, Any]]:
    periods = []
    for i in range(count):
        year, month = 2025 + (i // 12), i % 12 + 1
        revenue = 1000.0 + 10 * i
        values: dict[str, Any] = {
            "period_start": f"{year}-{month:02d}-01",
            "period_end": f"{year}-{month:02d}-{monthrange(year, month)[1]}",
            "frequency": "monthly",
            "source": "manual",
            "revenue": revenue,
            "cogs": round(revenue * 0.6, 2),
            "opex": 200.0,
            "interest_expense": 10.0,
            "net_income": round(revenue * 0.4 - 220, 2),
            "ebit": round(revenue * 0.4 - 200, 2),
            "cash": 500.0 + 5 * i,
            "receivables": 300.0,
            "inventory": 250.0,
            "payables": 180.0,
            "current_assets": 1100.0,
            "current_liabilities": 600.0,
            "total_assets": 3000.0,
            "total_liabilities": 1400.0,
            "equity": 1600.0,
            "total_debt": 700.0,
        }
        values.update(overrides)
        periods.append(values)
    return periods


def _company(client: TestClient, headers: dict[str, str], **overrides: Any) -> Any:
    body = {"name": "Hand Entered", "sector": "manufacturing", "currency": "INR",
            "data_origin": "manual", **overrides}
    return client.post("/api/v1/companies", json=body, headers=headers)


def _company_with(client: TestClient, headers: dict[str, str], periods: Any) -> str:
    company_id = str(_company(client, headers).json()["id"])
    added = client.post(
        f"/api/v1/companies/{company_id}/financials",
        json={"periods": periods, "currency": "INR", "unit": "units"},
        headers=headers,
    )
    assert added.status_code == 201, added.text
    return company_id


def _analyse(client: TestClient, headers: dict[str, str], company_id: str, **body: Any) -> Any:
    started = client.post(f"/api/v1/companies/{company_id}/analyses", json=body, headers=headers)
    assert started.status_code == 202, started.text
    return client.get(f"/api/v1/analyses/{started.json()['analysis_id']}", headers=headers).json()


def _stress(client: TestClient, headers: dict[str, str], analysis_id: str) -> Any:
    scenario = client.post(
        f"/api/v1/analyses/{analysis_id}/scenarios",
        json={"mode": "params", "params": SCENARIO},
        headers=headers,
    )
    assert scenario.status_code == 201, scenario.text
    return client.post(
        f"/api/v1/analyses/{analysis_id}/stress-tests",
        json={"scenario_id": scenario.json()["scenario_id"]},
        headers=headers,
    )


def test_manual_data_runs_analysis_scenario_stress_and_history(
    api_client: TestClient, make_user: Headers
) -> None:
    headers = make_user("a@example.com")
    company_id = _company_with(api_client, headers, _periods(14))

    analysis = _analyse(api_client, headers, company_id)
    assert analysis["status"] == "completed", analysis
    assert 0 <= analysis["composite_score"] <= 100
    risks = api_client.get(f"/api/v1/analyses/{analysis['id']}/risks", headers=headers)
    assert risks.status_code == 200 and risks.json()["dimensions"]

    stress = _stress(api_client, headers, analysis["id"])
    assert stress.status_code == 200, stress.text

    with_preset = _analyse(
        api_client, headers, company_id, scenario={"mode": "preset", "preset_id": "rate_shock"}
    )
    assert with_preset["status"] in ("completed", "needs_review"), with_preset
    history = api_client.get(f"/api/v1/companies/{company_id}/analyses", headers=headers).json()
    assert history["total"] == 2


def test_another_user_cannot_see_or_analyse_a_manual_company(
    api_client: TestClient, make_user: Headers
) -> None:
    owner = make_user("a@example.com")
    company_id = _company_with(api_client, owner, _periods(12))
    other = make_user("b@example.com")
    url = f"/api/v1/companies/{company_id}"
    assert api_client.get(url, headers=other).status_code == 404
    assert api_client.post(f"{url}/analyses", json={}, headers=other).status_code == 404
    assert api_client.post(
        f"{url}/financials", json={"periods": _periods(1)}, headers=other
    ).status_code == 404
    assert api_client.post(f"{url}/financials", json={"periods": _periods(1)}).status_code == 401


@pytest.mark.parametrize(
    "change",
    [
        {"period_end": None},
        {"period_start": "not-a-date"},
        {"revenue": "a lot"},
        {"revenue": -1.0},
        {"source": "synthetic"},
        {"unexpected_field": 1},
    ],
)
def test_invalid_or_incomplete_periods_are_rejected_without_writes(
    api_client: TestClient, make_user: Headers, change: dict[str, Any]
) -> None:
    headers = make_user("a@example.com")
    company_id = str(_company(api_client, headers).json()["id"])
    response = api_client.post(
        f"/api/v1/companies/{company_id}/financials",
        json={"periods": _periods(1, **change)},
        headers=headers,
    )
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    detail = api_client.get(f"/api/v1/companies/{company_id}", headers=headers).json()
    assert detail["period_count"] == 0


@pytest.mark.parametrize("change", [{"sector": "banking"}, {"currency": "GBP"}])
def test_a_company_the_data_contract_cannot_load_is_not_created(
    api_client: TestClient, make_user: Headers, change: dict[str, str]
) -> None:
    headers = make_user("a@example.com")
    response = _company(api_client, headers, **change)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert api_client.get("/api/v1/companies", headers=headers).json()["total"] == 0


@pytest.mark.parametrize("change", [{"sector": "banking"}, {"currency": "GBP"}])
def test_an_empty_company_cannot_be_updated_into_an_unloadable_one(
    api_client: TestClient, make_user: Headers, change: dict[str, str]
) -> None:
    headers = make_user("a@example.com")
    company_id = str(_company(api_client, headers).json()["id"])
    url = f"/api/v1/companies/{company_id}"
    response = api_client.put(url, json=change, headers=headers)
    assert response.status_code == 422, response.text
    assert api_client.get(url, headers=headers).json()["sector"] == "manufacturing"
    assert api_client.put(url, json={"sector": "retail"}, headers=headers).status_code == 200


# --- data the risk engine accepts but the digital twin cannot use ---------------------------


@pytest.mark.parametrize(
    ("periods", "reason"),
    [
        (_periods(3), "at least 12 monthly periods"),
        (_periods(12, opex=None), "opex"),
        (_periods(12, total_debt=None), "total_debt"),
    ],
    ids=["short-history", "no-opex", "no-total-debt"],
)
def test_data_too_thin_for_the_twin_is_explained_and_keeps_the_risk_profile(
    api_client: TestClient, make_user: Headers, periods: list[dict[str, Any]], reason: str
) -> None:
    headers = make_user("a@example.com")
    company_id = _company_with(api_client, headers, periods)

    analysis = _analyse(
        api_client, headers, company_id, scenario={"mode": "preset", "preset_id": "rate_shock"}
    )
    assert analysis["status"] in ("completed", "needs_review"), analysis
    assert analysis["composite_score"] is not None
    trace = api_client.get(f"/api/v1/analyses/{analysis['id']}/trace", headers=headers)
    assert "stress skipped" in trace.text and reason in trace.text

    stress = _stress(api_client, headers, analysis["id"])
    assert stress.status_code == 422, stress.text
    assert reason in stress.json()["error"]["message"]


def test_annual_synthetic_company_with_a_preset_keeps_its_risk_profile(
    api_client: TestClient, make_user: Headers
) -> None:
    headers = make_user("a@example.com")
    body = synthetic_company_body(
        generator_config={"seed": 5, "periods": 5, "frequency": "annual"}
    )
    company_id = api_client.post("/api/v1/companies", json=body, headers=headers).json()["id"]
    analysis = _analyse(
        api_client, headers, company_id, scenario={"mode": "preset", "preset_id": "rate_shock"}
    )
    assert analysis["status"] in ("completed", "needs_review"), analysis
    assert analysis["composite_score"] is not None
