"""Phase E1: error envelope, company list envelope and financial-data ingestion."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.data_engine.contracts import SyntheticCompanyConfig
from backend.data_engine.ingest.synthetic import generate_company
from backend.tests.integration.conftest import synthetic_company_body

Headers = Callable[[str], dict[str, str]]


def _manual_periods(count: int, *, seed: int = 7) -> list[dict[str, Any]]:
    periods = generate_company(SyntheticCompanyConfig(seed=seed, periods=12)).periods[:count]
    return [dict(p.model_dump(mode="json"), source="manual") for p in periods]


def _envelope(response: Any) -> dict[str, Any]:
    body = response.json()
    assert set(body) == {"error"}, body
    assert set(body["error"]) == {"code", "message", "details"}
    return body["error"]


# --- error envelope everywhere ----------------------------------------------------------


def test_missing_token_uses_envelope_and_keeps_www_authenticate(api_client: TestClient) -> None:
    response = api_client.get("/api/v1/companies")
    assert response.status_code == 401
    assert _envelope(response)["code"] == "UNAUTHORIZED"
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_unknown_company_is_not_found_envelope(api_client: TestClient, make_user: Headers) -> None:
    headers = make_user("a@example.com")
    response = api_client.get(
        "/api/v1/companies/00000000-0000-4000-8000-000000000000", headers=headers
    )
    assert response.status_code == 404
    assert _envelope(response)["code"] == "NOT_FOUND"


def test_unknown_route_is_not_found_envelope(api_client: TestClient) -> None:
    response = api_client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    assert _envelope(response)["code"] == "NOT_FOUND"


def test_request_validation_uses_envelope_and_never_echoes_input(api_client: TestClient) -> None:
    secret = "short-pw-NOT-TO-BE-ECHOED"
    response = api_client.post(
        "/api/v1/auth/register", json={"email": "not-an-email", "password": secret, "x": 1}
    )
    assert response.status_code == 422
    error = _envelope(response)
    assert error["code"] == "VALIDATION_ERROR"
    assert error["details"]["errors"]
    assert secret not in response.text
    assert all("input" not in e for e in error["details"]["errors"])


def test_invalid_pagination_is_validation_error(
    api_client: TestClient, make_user: Headers
) -> None:
    headers = make_user("a@example.com")
    response = api_client.get("/api/v1/companies?limit=500", headers=headers)
    assert response.status_code == 422
    assert _envelope(response)["code"] == "VALIDATION_ERROR"


# --- list envelope + pagination ----------------------------------------------------------


def test_company_list_is_paginated_envelope(api_client: TestClient, make_user: Headers) -> None:
    headers = make_user("a@example.com")
    ids = []
    for i in range(3):
        created = api_client.post(
            "/api/v1/companies", json={"name": f"Co {i}", "sector": "retail"}, headers=headers
        )
        assert created.status_code == 201
        ids.append(created.json()["id"])
    page = api_client.get("/api/v1/companies?limit=2&offset=0", headers=headers).json()
    rest = api_client.get("/api/v1/companies?limit=2&offset=2", headers=headers).json()
    assert page["total"] == rest["total"] == 3
    assert len(page["items"]) == 2 and len(rest["items"]) == 1
    assert sorted(c["id"] for c in page["items"] + rest["items"]) == sorted(ids)
    other = make_user("b@example.com")
    assert api_client.get("/api/v1/companies", headers=other).json() == {"total": 0, "items": []}


# --- synthetic ingestion -------------------------------------------------------------------


def test_synthetic_company_gets_generated_financials(
    api_client: TestClient, make_user: Headers
) -> None:
    headers = make_user("a@example.com")
    response = api_client.post("/api/v1/companies", json=synthetic_company_body(), headers=headers)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["period_count"] == 24
    assert body["coverage_report"]["required_pct"] == 100.0
    assert body["generator_config"]["seed"] == 1001
    again = api_client.get(f"/api/v1/companies/{body['id']}", headers=headers).json()
    assert again["period_count"] == 24
    assert again["coverage_report"] == body["coverage_report"]


def test_synthetic_generation_is_deterministic(api_client: TestClient, make_user: Headers) -> None:
    headers = make_user("a@example.com")
    first = api_client.post("/api/v1/companies", json=synthetic_company_body(), headers=headers)
    second = api_client.post("/api/v1/companies", json=synthetic_company_body(), headers=headers)
    assert first.json()["coverage_report"] == second.json()["coverage_report"]


def test_invalid_generator_config_is_rejected(api_client: TestClient, make_user: Headers) -> None:
    headers = make_user("a@example.com")
    bad = synthetic_company_body(generator_config={"seed": 1, "periods": 5})
    response = api_client.post("/api/v1/companies", json=bad, headers=headers)
    assert response.status_code == 422
    assert _envelope(response)["code"] == "VALIDATION_ERROR"
    assert api_client.get("/api/v1/companies", headers=headers).json()["total"] == 0


def test_generator_sector_must_match_company(api_client: TestClient, make_user: Headers) -> None:
    headers = make_user("a@example.com")
    bad = synthetic_company_body(generator_config={"seed": 1, "sector": "retail"})
    response = api_client.post("/api/v1/companies", json=bad, headers=headers)
    assert response.status_code == 422
    assert "match" in _envelope(response)["message"]


def test_generator_config_requires_synthetic_origin(
    api_client: TestClient, make_user: Headers
) -> None:
    headers = make_user("a@example.com")
    bad = synthetic_company_body(data_origin="manual")
    response = api_client.post("/api/v1/companies", json=bad, headers=headers)
    assert response.status_code == 422


def test_data_fields_are_frozen_once_periods_exist(
    api_client: TestClient, make_user: Headers
) -> None:
    headers = make_user("a@example.com")
    company = api_client.post(
        "/api/v1/companies", json=synthetic_company_body(), headers=headers
    ).json()
    url = f"/api/v1/companies/{company['id']}"
    blocked = api_client.put(url, json={"sector": "retail"}, headers=headers)
    assert blocked.status_code == 422
    renamed = api_client.put(url, json={"name": "Renamed"}, headers=headers)
    assert renamed.status_code == 200 and renamed.json()["name"] == "Renamed"


# --- manual ingestion ------------------------------------------------------------------------


def _manual_company(api_client: TestClient, headers: dict[str, str]) -> str:
    response = api_client.post(
        "/api/v1/companies",
        json={"name": "Hand Co", "sector": "manufacturing", "data_origin": "manual"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    assert response.json()["period_count"] == 0
    assert response.json()["coverage_report"] is None
    return str(response.json()["id"])


def test_manual_periods_are_validated_and_stored(
    api_client: TestClient, make_user: Headers
) -> None:
    headers = make_user("a@example.com")
    company_id = _manual_company(api_client, headers)
    url = f"/api/v1/companies/{company_id}/financials"
    first = api_client.post(url, json={"periods": _manual_periods(6)}, headers=headers)
    assert first.status_code == 201, first.text
    assert first.json()["periods_added"] == 6 and first.json()["period_count"] == 6
    assert first.json()["coverage_report"]["required_pct"] == 100.0
    more = _manual_periods(9)[6:]
    second = api_client.post(url, json={"periods": more}, headers=headers)
    assert second.status_code == 201
    assert second.json()["period_count"] == 9


def test_duplicate_manual_period_is_rejected_without_writes(
    api_client: TestClient, make_user: Headers
) -> None:
    headers = make_user("a@example.com")
    company_id = _manual_company(api_client, headers)
    url = f"/api/v1/companies/{company_id}/financials"
    first = api_client.post(url, json={"periods": _manual_periods(3)}, headers=headers)
    assert first.status_code == 201
    clash = api_client.post(url, json={"periods": _manual_periods(4)}, headers=headers)
    assert clash.status_code == 422
    assert _envelope(clash)["code"] == "VALIDATION_ERROR"
    detail = api_client.get(f"/api/v1/companies/{company_id}", headers=headers).json()
    assert detail["period_count"] == 3


def test_low_coverage_manual_periods_are_rejected(
    api_client: TestClient, make_user: Headers
) -> None:
    headers = make_user("a@example.com")
    company_id = _manual_company(api_client, headers)
    periods = _manual_periods(2)
    for p in periods:
        for concept in ("revenue", "cogs", "cash", "current_assets", "current_liabilities"):
            p[concept] = None
    response = api_client.post(
        f"/api/v1/companies/{company_id}/financials", json={"periods": periods}, headers=headers
    )
    assert response.status_code == 409
    error = _envelope(response)
    assert error["code"] == "DATA_COVERAGE_LOW"
    assert "revenue" in error["details"]["missing"]
    detail = api_client.get(f"/api/v1/companies/{company_id}", headers=headers).json()
    assert detail["period_count"] == 0


def test_manual_periods_rejected_for_synthetic_company(
    api_client: TestClient, make_user: Headers
) -> None:
    headers = make_user("a@example.com")
    company = api_client.post(
        "/api/v1/companies", json=synthetic_company_body(), headers=headers
    ).json()
    response = api_client.post(
        f"/api/v1/companies/{company['id']}/financials",
        json={"periods": _manual_periods(1)},
        headers=headers,
    )
    assert response.status_code == 422


def test_financials_of_another_users_company_is_not_found(
    api_client: TestClient, make_user: Headers
) -> None:
    owner = make_user("a@example.com")
    company_id = _manual_company(api_client, owner)
    intruder = make_user("b@example.com")
    response = api_client.post(
        f"/api/v1/companies/{company_id}/financials",
        json={"periods": _manual_periods(1)},
        headers=intruder,
    )
    assert response.status_code == 404


def test_timestamps_are_iso_utc_and_stable_across_reads(
    api_client: TestClient, make_user: Headers
) -> None:
    """api.md §1: ISO-8601 UTC. SQLite returns naive values; they must not lose the offset."""
    headers = make_user("a@example.com")
    created = api_client.post(
        "/api/v1/companies", json={"name": "T", "sector": "retail"}, headers=headers
    ).json()
    fetched = api_client.get(f"/api/v1/companies/{created['id']}", headers=headers).json()
    listed = api_client.get("/api/v1/companies", headers=headers).json()["items"][0]
    assert created["created_at"] == fetched["created_at"] == listed["created_at"]
    assert created["updated_at"] == fetched["updated_at"]
    assert created["created_at"].endswith("+00:00")


# --- manual input rules ----------------------------------------------------------------------


def _post_periods(
    api_client: TestClient, headers: dict[str, str], company_id: str, **body: Any
) -> Any:
    return api_client.post(
        f"/api/v1/companies/{company_id}/financials", json=body, headers=headers
    )


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"revenue": -1.0}, "NEGATIVE_VALUE"),
        ({"period_start": "2999-01-01", "period_end": "2999-01-31"}, "PERIOD_IN_FUTURE"),
        ({"source": "synthetic"}, "SOURCE_RESERVED"),
        ({"period_start": "2022-06-01"}, "PERIOD_DURATION"),
    ],
)
def test_invalid_manual_input_is_rejected_without_writes(
    api_client: TestClient, make_user: Headers, change: dict[str, Any], code: str
) -> None:
    headers = make_user("a@example.com")
    company_id = _manual_company(api_client, headers)
    periods = _manual_periods(2)
    periods[1].update(change)
    response = _post_periods(api_client, headers, company_id, periods=periods)
    assert response.status_code == 422, response.text
    error = _envelope(response)
    assert error["code"] == "VALIDATION_ERROR"
    assert code in {item["code"] for item in error["details"]["errors"]}
    detail = api_client.get(f"/api/v1/companies/{company_id}", headers=headers).json()
    assert detail["period_count"] == 0


def test_overlap_with_stored_period_is_rejected(
    api_client: TestClient, make_user: Headers
) -> None:
    headers = make_user("a@example.com")
    company_id = _manual_company(api_client, headers)
    first = _manual_periods(1)
    assert _post_periods(api_client, headers, company_id, periods=first).status_code == 201
    shifted = dict(first[0], period_start="2023-01-15", period_end="2023-02-14")
    response = _post_periods(api_client, headers, company_id, periods=[shifted])
    assert response.status_code == 422
    assert "PERIOD_OVERLAP" in {e["code"] for e in _envelope(response)["details"]["errors"]}


def test_unconfirmed_currency_and_unit_are_disclosed(
    api_client: TestClient, make_user: Headers
) -> None:
    headers = make_user("a@example.com")
    company_id = _manual_company(api_client, headers)
    response = _post_periods(api_client, headers, company_id, periods=_manual_periods(9))
    assert response.status_code == 201
    warnings = response.json()["coverage_report"]["warnings"]
    assert any(w.startswith("CURRENCY_UNCONFIRMED") for w in warnings)
    assert any(w.startswith("UNIT_UNCONFIRMED") for w in warnings)


def test_confirmed_currency_and_unit_add_no_warning(
    api_client: TestClient, make_user: Headers
) -> None:
    headers = make_user("a@example.com")
    company_id = _manual_company(api_client, headers)
    response = _post_periods(
        api_client, headers, company_id, periods=_manual_periods(9), currency="INR", unit="units"
    )
    assert response.status_code == 201, response.text
    assert not any("UNCONFIRMED" in w for w in response.json()["coverage_report"]["warnings"])


@pytest.mark.parametrize("extra", [{"currency": "USD"}, {"unit": "thousands"}])
def test_other_currency_or_unit_is_rejected_not_converted(
    api_client: TestClient, make_user: Headers, extra: dict[str, str]
) -> None:
    headers = make_user("a@example.com")
    company_id = _manual_company(api_client, headers)
    response = _post_periods(
        api_client, headers, company_id, periods=_manual_periods(2), **extra
    )
    assert response.status_code == 422
    assert _envelope(response)["code"] == "VALIDATION_ERROR"


def test_suspicious_values_are_stored_as_supplied_and_stay_disclosed(
    api_client: TestClient, make_user: Headers
) -> None:
    headers = make_user("a@example.com")
    company_id = _manual_company(api_client, headers)
    periods = _manual_periods(3)
    periods[2]["interest_expense"] = -123.0
    response = _post_periods(api_client, headers, company_id, periods=periods)
    assert response.status_code == 201, response.text
    detail = api_client.get(f"/api/v1/companies/{company_id}", headers=headers).json()
    assert detail["period_count"] == 3
    assert any(
        w.startswith("NEGATIVE_VALUE_REVIEW") for w in detail["coverage_report"]["warnings"]
    )
