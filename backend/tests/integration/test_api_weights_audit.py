"""Phase E3: aggregation weights (validation, versioning, use in analyses) and audit."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from backend.database.models import User
from backend.tests.integration.conftest import synthetic_company_body

Headers = Callable[[str], dict[str, str]]

EQUAL = {
    d: 1.0 / 7.0
    for d in (
        "financial_strength",
        "liquidity",
        "market",
        "credit",
        "operational",
        "concentration",
        "macro",
    )
}


def _skewed() -> dict[str, float]:
    weights = {d: 0.05 for d in EQUAL}
    weights["liquidity"] = 0.70
    return weights


def _create(client: TestClient, headers: dict[str, str], weights: dict[str, float]) -> Any:
    body = {"name": "custom", "weights": weights}
    return client.post("/api/v1/weights", json=body, headers=headers)


@pytest.mark.parametrize(
    "weights",
    [
        {**EQUAL, "liquidity": 0.5},  # sum != 1
        {k: v for k, v in EQUAL.items() if k != "macro"},  # 6 dimensions
        {**EQUAL, "extra": 0.0},  # unknown dimension
        {**{d: 0.0 for d in EQUAL}, "market": 1.5, "credit": -0.5},  # outside 0..1
    ],
)
def test_invalid_weights_are_rejected(
    api_client: TestClient, make_user: Headers, weights: dict[str, float]
) -> None:
    response = _create(api_client, make_user("a@example.com"), weights)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_weights_create_list_and_version(api_client: TestClient, make_user: Headers) -> None:
    owner = make_user("a@example.com")
    created = _create(api_client, owner, EQUAL)
    assert created.status_code == 201
    weights_id = created.json()["id"]
    versioned = api_client.put(
        f"/api/v1/weights/{weights_id}",
        json={"name": "custom v2", "weights": _skewed()},
        headers=owner,
    )
    assert versioned.status_code == 201
    assert versioned.json()["id"] != weights_id
    listed = api_client.get("/api/v1/weights", headers=owner).json()
    assert listed["total"] == 2  # the old version is kept for past analyses
    other = make_user("b@example.com")
    assert api_client.get("/api/v1/weights", headers=other).json()["total"] == 0
    hidden = api_client.put(
        f"/api/v1/weights/{weights_id}", json={"name": "x", "weights": EQUAL}, headers=other
    )
    assert hidden.status_code == 404


def test_custom_weights_change_the_composite(api_client: TestClient, make_user: Headers) -> None:
    owner = make_user("a@example.com")
    company = api_client.post(
        "/api/v1/companies", json=synthetic_company_body(), headers=owner
    ).json()
    weights_id = _create(api_client, owner, _skewed()).json()["id"]

    def composite(**body: Any) -> dict[str, Any]:
        accepted = api_client.post(
            f"/api/v1/companies/{company['id']}/analyses", json=body, headers=owner
        ).json()
        risks = api_client.get(f"/api/v1/analyses/{accepted['analysis_id']}/risks", headers=owner)
        assert risks.status_code == 200, risks.text
        return dict(risks.json()["composite"])

    default = composite()
    custom = composite(weights_id=weights_id)
    assert custom["weights_version"] == f"weights:{weights_id}"
    assert default["weights_version"] == "1.2.0"
    assert custom["weights_used"]["liquidity"] > default["weights_used"]["liquidity"]
    assert custom["score"] != default["score"]


def test_another_users_weights_cannot_be_used(api_client: TestClient, make_user: Headers) -> None:
    owner = make_user("a@example.com")
    weights_id = _create(api_client, owner, EQUAL).json()["id"]
    other = make_user("b@example.com")
    company = api_client.post(
        "/api/v1/companies", json=synthetic_company_body(), headers=other
    ).json()
    response = api_client.post(
        f"/api/v1/companies/{company['id']}/analyses",
        json={"weights_id": weights_id},
        headers=other,
    )
    assert response.status_code == 404


def test_audit_is_scoped_for_analysts_and_complete_for_admins(
    api_client: TestClient, make_user: Headers, api_session_factory: sessionmaker[Session]
) -> None:
    alice = make_user("alice@example.com")
    bob = make_user("bob@example.com")
    alice_weights = _create(api_client, alice, EQUAL).json()["id"]
    _create(api_client, bob, EQUAL)
    alice_audit = api_client.get("/api/v1/audit", headers=alice).json()
    assert alice_audit["total"] == 2  # her registration and her weights
    assert [i["action"] for i in alice_audit["items"]] == ["weights.create", "user.register"]
    assert alice_audit["items"][0]["object_id"] == alice_weights
    assert all("password" not in str(i["payload"]) for i in alice_audit["items"])
    filtered = api_client.get(
        f"/api/v1/audit?object_type=weights&object_id={alice_weights}", headers=bob
    ).json()
    assert filtered["total"] == 0  # bob cannot read alice's entries
    with api_session_factory() as session:
        user = session.scalars(select(User).where(User.email == "bob@example.com")).one()
        user.role = "admin"
        session.commit()
    admin_view = api_client.get("/api/v1/audit?object_type=weights", headers=bob).json()
    assert admin_view["total"] == 2
