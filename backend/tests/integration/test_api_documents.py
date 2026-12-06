"""Upload endpoint: proposes figures, writes nothing, owner and manual company only."""

from __future__ import annotations

from collections.abc import Callable

from fastapi.testclient import TestClient

from backend.tests.integration.conftest import synthetic_company_body

CSV = b"Line item,2025-01,2025-02\nRevenue,100,200\nCash,5,\n"


def _manual(client: TestClient, headers: dict[str, str]) -> str:
    r = client.post(
        "/api/v1/companies",
        json={"name": "Hand Co", "sector": "manufacturing", "data_origin": "manual"},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def test_extract_proposes_values_and_stores_nothing(
    api_client: TestClient, make_user: Callable[[str], dict[str, str]]
) -> None:
    h = make_user("doc@example.com")
    cid = _manual(api_client, h)
    r = api_client.post(
        f"/api/v1/companies/{cid}/documents/extract",
        files={"file": ("f.csv", CSV, "text/csv")},
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert r.json()["values"]["2025-01"] == {"revenue": 100.0, "cash": 5.0}
    assert api_client.get(f"/api/v1/companies/{cid}", headers=h).json()["period_count"] == 0


def test_extract_rejects_bad_file_other_user_and_synthetic(
    api_client: TestClient, make_user: Callable[[str], dict[str, str]]
) -> None:
    h = make_user("doc2@example.com")
    other = make_user("doc3@example.com")
    cid = _manual(api_client, h)
    url = f"/api/v1/companies/{cid}/documents/extract"
    bad = api_client.post(url, files={"file": ("f.pdf", b"%PDF", "application/pdf")}, headers=h)
    assert bad.status_code == 422
    assert api_client.post(url, files={"file": ("f.csv", CSV, "text/csv")}, headers=other).status_code == 404
    assert api_client.post(url, files={"file": ("f.csv", CSV, "text/csv")}).status_code == 401
    syn = api_client.post("/api/v1/companies", json=synthetic_company_body(), headers=h).json()["id"]
    r = api_client.post(
        f"/api/v1/companies/{syn}/documents/extract", files={"file": ("f.csv", CSV, "text/csv")}, headers=h
    )
    assert r.status_code == 422


def test_standalone_extract_needs_login_and_returns_values(
    api_client: TestClient, make_user: Callable[[str], dict[str, str]]
) -> None:
    h = make_user("doc4@example.com")
    assert api_client.post("/api/v1/documents/extract", files={"file": ("f.csv", CSV)}).status_code == 401
    r = api_client.post("/api/v1/documents/extract", files={"file": ("f.csv", CSV)}, headers=h)
    assert r.status_code == 200 and r.json()["months"] == ["2025-01", "2025-02"]
