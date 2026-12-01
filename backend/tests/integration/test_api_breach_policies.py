"""M8 P1 step 3: breach-policy CRUD (user-owned, versioned, soft-deleted)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from backend.database.models import AuditLog
from backend.database.models import BreachPolicy as BreachPolicyRow
from backend.simulation.stress import (
    DSCR_BREACH,
    INTEREST_COVERAGE_BREACH,
    RUNWAY_BREACH_MONTHS,
)

Headers = Callable[[str], dict[str, str]]
URL = "/api/v1/breach-policies"


@pytest.fixture()
def owner(make_user: Headers) -> dict[str, str]:
    return make_user("owner@example.com")


def _create(client: TestClient, headers: dict[str, str], **body: Any) -> Any:
    return client.post(URL, json={"name": "Strict", **body}, headers=headers)


def _error(response: Any) -> dict[str, Any]:
    return dict(response.json()["error"])


# --- create / read --------------------------------------------------------------------------


def test_create_fills_frozen_defaults_in_resolved(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    response = _create(api_client, owner, dscr=1.5)
    assert response.status_code == 201, response.text
    body = response.json()
    assert (body["dscr"], body["runway_months"], body["interest_coverage"]) == (1.5, None, None)
    assert body["resolved"] == {
        "runway_months": RUNWAY_BREACH_MONTHS,
        "dscr": 1.5,
        "interest_coverage": INTEREST_COVERAGE_BREACH,
    }
    assert body["previous_id"] is None and body["is_latest"] is True
    fetched = api_client.get(f"{URL}/{body['id']}", headers=owner).json()
    assert fetched == body


@pytest.mark.parametrize(
    "body",
    [
        {},  # no threshold at all
        {"runway_months": -1},
        {"runway_months": 36.5},
        {"dscr": 10.01},
        {"interest_coverage": -0.1},
        {"dscr": True},  # booleans are not numbers
        {"dscr": "1.5x"},
        {"dscr": 1.2, "cash_buffer": 5},  # not configurable
        {"dscr": 1.2, "name": "   "},
        {"dscr": 1.2, "name": "x" * 121},
    ],
)
def test_invalid_policies_are_rejected(
    api_client: TestClient, owner: dict[str, str], body: dict[str, Any]
) -> None:
    payload = {"name": "Strict", **body}
    response = api_client.post(URL, json=payload, headers=owner)
    assert response.status_code == 422, response.text
    assert _error(response)["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize("value", [float("inf"), float("nan")])
def test_non_finite_thresholds_are_rejected(
    api_client: TestClient, owner: dict[str, str], value: float
) -> None:
    raw = '{"name": "x", "dscr": %s}' % ("Infinity" if value == float("inf") else "NaN")
    response = api_client.post(
        URL, content=raw, headers={**owner, "Content-Type": "application/json"}
    )
    assert response.status_code == 422


def test_bounds_are_inclusive(api_client: TestClient, owner: dict[str, str]) -> None:
    edge = _create(api_client, owner, runway_months=0, dscr=10, interest_coverage=0)
    assert edge.status_code == 201
    assert _create(api_client, owner, runway_months=36).status_code == 201


# --- versioning ---------------------------------------------------------------------------------


def test_put_creates_a_new_version_and_keeps_the_old_one(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    first = _create(api_client, owner, dscr=1.5).json()
    second = api_client.put(
        f"{URL}/{first['id']}", json={"name": "Stricter", "dscr": 2.0}, headers=owner
    )
    assert second.status_code == 201, second.text
    v2 = second.json()
    assert v2["id"] != first["id"] and v2["previous_id"] == first["id"]
    assert v2["is_latest"] is True and v2["dscr"] == 2.0
    old = api_client.get(f"{URL}/{first['id']}", headers=owner).json()
    assert old["is_latest"] is False and old["dscr"] == 1.5  # history readable, unchanged
    listed = api_client.get(URL, headers=owner).json()
    assert listed["total"] == 1 and [p["id"] for p in listed["items"]] == [v2["id"]]


def test_only_the_latest_version_can_be_versioned_or_deleted(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    first = _create(api_client, owner, dscr=1.5).json()
    api_client.put(f"{URL}/{first['id']}", json={"name": "v2", "dscr": 2.0}, headers=owner)
    stale_put = api_client.put(
        f"{URL}/{first['id']}", json={"name": "branch", "dscr": 3.0}, headers=owner
    )
    assert stale_put.status_code == 409
    assert _error(stale_put)["code"] == "RUN_STATE_INVALID"
    assert api_client.delete(f"{URL}/{first['id']}", headers=owner).status_code == 409


# --- delete -------------------------------------------------------------------------------------


def test_delete_is_soft_and_removes_the_whole_policy(
    api_client: TestClient, owner: dict[str, str], api_session_factory: sessionmaker[Session]
) -> None:
    first = _create(api_client, owner, dscr=1.5).json()
    v2 = api_client.put(
        f"{URL}/{first['id']}", json={"name": "v2", "dscr": 2.0}, headers=owner
    ).json()
    assert api_client.delete(f"{URL}/{v2['id']}", headers=owner).status_code == 204
    assert api_client.get(URL, headers=owner).json() == {"total": 0, "items": []}
    assert api_client.get(f"{URL}/{v2['id']}", headers=owner).status_code == 404
    # the older version does not come back as "latest"
    old = api_client.get(f"{URL}/{first['id']}", headers=owner).json()
    assert old["is_latest"] is False
    assert api_client.delete(f"{URL}/{v2['id']}", headers=owner).status_code == 404
    with api_session_factory() as session:
        rows = session.scalars(select(BreachPolicyRow)).all()
        assert len(rows) == 2  # nothing hard-deleted
        assert {r.dscr for r in rows} == {1.5, 2.0}  # stored values never rewritten


# --- ownership, pagination, audit ---------------------------------------------------------------


def test_other_users_cannot_see_or_change_a_policy(
    api_client: TestClient, owner: dict[str, str], make_user: Headers
) -> None:
    policy = _create(api_client, owner, dscr=1.5).json()
    intruder = make_user("intruder@example.com")
    assert api_client.get(URL, headers=intruder).json()["total"] == 0
    assert api_client.get(f"{URL}/{policy['id']}", headers=intruder).status_code == 404
    body = {"name": "x", "dscr": 3.0}
    assert api_client.put(f"{URL}/{policy['id']}", json=body, headers=intruder).status_code == 404
    assert api_client.delete(f"{URL}/{policy['id']}", headers=intruder).status_code == 404
    assert api_client.get(f"{URL}/{policy['id']}", headers=owner).json()["dscr"] == 1.5
    assert api_client.get(f"{URL}/not-a-uuid", headers=owner).status_code == 404


def test_list_is_paginated(api_client: TestClient, owner: dict[str, str]) -> None:
    for i in range(3):
        assert _create(api_client, owner, name=f"p{i}", dscr=1.0 + i).status_code == 201
    page = api_client.get(f"{URL}?limit=2&offset=0", headers=owner).json()
    rest = api_client.get(f"{URL}?limit=2&offset=2", headers=owner).json()
    assert page["total"] == rest["total"] == 3
    assert len(page["items"]) == 2 and len(rest["items"]) == 1


def test_every_mutation_is_audited(
    api_client: TestClient, owner: dict[str, str], api_session_factory: sessionmaker[Session]
) -> None:
    first = _create(api_client, owner, dscr=1.5).json()
    v2 = api_client.put(
        f"{URL}/{first['id']}", json={"name": "v2", "dscr": 2.0}, headers=owner
    ).json()
    api_client.delete(f"{URL}/{v2['id']}", headers=owner)
    assert _create(api_client, owner).status_code == 422  # rejected: no audit row
    with api_session_factory() as session:
        rows = session.scalars(
            select(AuditLog).where(AuditLog.object_type == "breach_policy").order_by(AuditLog.id)
        ).all()
        assert [(r.action, r.object_id) for r in rows] == [
            ("breach_policy.create", first["id"]),
            ("breach_policy.version", v2["id"]),
            ("breach_policy.delete", v2["id"]),
        ]
        assert rows[1].payload == {"previous_id": first["id"], "name": "v2"}
        total = session.scalar(select(func.count()).select_from(BreachPolicyRow))
        assert total == 2


def test_engine_defaults_match_the_frozen_policy() -> None:
    # simulation.md §5 defaults that a null threshold falls back to.
    assert (RUNWAY_BREACH_MONTHS, DSCR_BREACH, INTEREST_COVERAGE_BREACH) == (6.0, 1.2, 1.5)
