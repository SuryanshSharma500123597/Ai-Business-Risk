"""Phase E: the OpenAPI document matches what the API actually does."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

EXPECTED_OPERATIONS = {
    ("post", "/api/v1/auth/register"),
    ("post", "/api/v1/auth/login"),
    ("get", "/api/v1/auth/me"),
    ("get", "/api/v1/health"),
    ("post", "/api/v1/companies"),
    ("get", "/api/v1/companies"),
    ("get", "/api/v1/companies/{company_id}"),
    ("put", "/api/v1/companies/{company_id}"),
    ("delete", "/api/v1/companies/{company_id}"),
    ("post", "/api/v1/companies/{company_id}/financials"),
    ("post", "/api/v1/companies/{company_id}/documents/extract"),
    ("post", "/api/v1/documents/extract"),
    ("post", "/api/v1/companies/{company_id}/analyses"),
    ("get", "/api/v1/companies/{company_id}/analyses"),
    ("get", "/api/v1/analyses/{analysis_id}"),
    ("get", "/api/v1/analyses/{analysis_id}/risks"),
    ("get", "/api/v1/analyses/{analysis_id}/anomalies"),
    ("get", "/api/v1/analyses/{analysis_id}/bankruptcy-models"),
    ("get", "/api/v1/analyses/{analysis_id}/mitigations"),
    ("get", "/api/v1/analyses/{analysis_id}/report"),
    ("get", "/api/v1/analyses/{analysis_id}/trace"),
    ("get", "/api/v1/analyses/{analysis_id}/progress"),
    ("get", "/api/v1/analyses/{analysis_id}/events"),
    ("get", "/api/v1/analyses/{analysis_id}/explanations"),
    ("get", "/api/v1/analyses/{analysis_id}/findings"),
    ("post", "/api/v1/analyses/{analysis_id}/ai-explanation"),
    ("get", "/api/v1/analyses/{analysis_id}/counterfactuals"),
    ("post", "/api/v1/analyses/{analysis_id}/counterfactuals"),
    ("post", "/api/v1/analyses/{analysis_id}/minimum-intervention"),
    ("post", "/api/v1/analyses/{analysis_id}/cancel"),
    ("post", "/api/v1/analyses/{analysis_id}/scenarios"),
    ("get", "/api/v1/analyses/{analysis_id}/scenarios"),
    ("post", "/api/v1/analyses/{analysis_id}/stress-tests"),
    ("get", "/api/v1/analyses/{analysis_id}/stress-tests"),
    ("get", "/api/v1/stress-tests/{stress_test_id}"),
    ("get", "/api/v1/scenarios/presets"),
    ("post", "/api/v1/scenarios/{scenario_id}/confirm"),
    ("post", "/api/v1/scenarios/{scenario_id}/cancel"),
    ("get", "/api/v1/weights"),
    ("post", "/api/v1/weights"),
    ("put", "/api/v1/weights/{weights_id}"),
    ("get", "/api/v1/audit"),
    ("get", "/api/v1/breach-policies"),
    ("post", "/api/v1/breach-policies"),
    ("get", "/api/v1/breach-policies/{policy_id}"),
    ("put", "/api/v1/breach-policies/{policy_id}"),
    ("delete", "/api/v1/breach-policies/{policy_id}"),
}
PUBLIC = {
    ("post", "/api/v1/auth/register"),
    ("post", "/api/v1/auth/login"),
    ("get", "/api/v1/health"),
}


def _spec(client: TestClient) -> dict[str, Any]:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    return dict(response.json())


def test_operations_are_exactly_the_implemented_ones(api_client: TestClient) -> None:
    paths = _spec(api_client)["paths"]
    operations = {(method, path) for path, ops in paths.items() for method in ops}
    assert operations == EXPECTED_OPERATIONS


def test_protected_operations_declare_bearer_auth(api_client: TestClient) -> None:
    paths = _spec(api_client)["paths"]
    for path, ops in paths.items():
        for method, op in ops.items():
            secured = bool(op.get("security"))
            assert secured == ((method, path) not in PUBLIC), (method, path)


def test_error_responses_document_the_envelope(api_client: TestClient) -> None:
    spec = _spec(api_client)
    assert "HTTPValidationError" not in spec["components"]["schemas"]
    envelope = spec["components"]["schemas"]["ErrorResponse"]
    assert envelope["required"] == ["error"]
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            for status, response in op["responses"].items():
                if status.startswith(("4", "5")):
                    ref = response["content"]["application/json"]["schema"]["$ref"]
                    assert ref.endswith("/ErrorResponse"), (method, path, status)


def test_every_operation_is_tagged_and_documented(api_client: TestClient) -> None:
    for path, ops in _spec(api_client)["paths"].items():
        for method, op in ops.items():
            if path == "/api/v1/health":
                continue
            assert op.get("tags"), (method, path)
            assert op.get("summary"), (method, path)
