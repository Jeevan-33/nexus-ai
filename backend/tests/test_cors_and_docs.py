"""Which browsers may call the API, and what the API documentation says."""

import pytest
from conftest import MakeClient
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings

URL = "/api/v1/auth/login"
VITE = "http://127.0.0.1:5173"


def preflight(client: TestClient, origin: str, method: str = "POST"):
    headers = {
        "Origin": origin,
        "Access-Control-Request-Method": method,
        "Access-Control-Request-Headers": "content-type",
    }
    return client.options(URL, headers=headers)


def test_local_frontend_is_allowed(client: TestClient) -> None:
    response = preflight(client, VITE)

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == VITE
    assert "access-control-allow-credentials" not in response.headers


@pytest.mark.parametrize("origin", ["https://evil.example.com", "http://127.0.0.1:3000", "null"])
def test_other_origins_are_refused(client: TestClient, origin: str) -> None:
    response = preflight(client, origin)

    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_production_allows_no_origin_by_default(make_client: MakeClient) -> None:
    response = make_client().get("/health", headers={"Origin": VITE})

    assert "access-control-allow-origin" not in response.headers


@pytest.mark.parametrize("origin", ["*", "localhost:5173", "http://localhost:5173/"])
def test_vague_origins_are_rejected_at_startup(origin: str) -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            cors_origins=[origin],
            jwt_secret="k" * 32,
            db_app_password="x",
            db_auth_password="x",
        )


def test_swagger_page(client: TestClient) -> None:
    response = client.get("/docs")

    assert response.status_code == 200
    assert "swagger-ui" in response.text


def test_schema_describes_the_api(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()

    assert {path for path in schema["paths"]} == {
        "/health",
        "/health/ready",
        *(f"/api/v1/auth/{name}" for name in ("register", "login", "refresh", "logout", "me")),
        "/api/v1/auth/sessions",
        "/api/v1/auth/sessions/{session_id}",
        "/api/v1/auth/password",
        "/api/v1/organization",
        "/api/v1/audit-logs",
        "/api/v1/members",
        "/api/v1/members/{user_id}",
        "/api/v1/suppliers",
        "/api/v1/suppliers/{supplier_id}",
        "/api/v1/datasets",
        "/api/v1/datasets/{dataset_id}",
        "/api/v1/datasets/{dataset_id}/errors",
        *(
            f"/api/v1/analytics/{name}"
            for name in (
                "summary",
                "revenue-trend",
                "top-products",
                "revenue-by-category",
                "inventory/summary",
                "inventory/items",
            )
        ),
        "/api/v1/reports/export",
        "/api/v1/documents",
        "/api/v1/documents/{document_id}",
        "/api/v1/documents/{document_id}/reindex",
        *(
            f"/api/v1/assistant/{name}"
            for name in (
                "status",
                "warm-up",
                "questions",
                "conversations",
                "conversations/{conversation_id}",
            )
        ),
        *(
            f"/api/v1/ml/{name}"
            for name in (
                "models",
                "models/{model_id}",
                "forecasts/sales",
                "forecasts/demand",
                "inventory-risk",
                "anomalies",
            )
        ),
    }
    invalid = schema["paths"][URL]["post"]["responses"]["422"]
    assert invalid["content"]["application/json"]["schema"]["$ref"].endswith("/ErrorResponse")
    # FastAPI's own error shape is never returned, so it must not be documented
    assert "HTTPValidationError" not in str(schema)


def test_api_docs_are_off_by_default(make_client: MakeClient) -> None:
    client = make_client()

    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


@pytest.mark.parametrize("secret", [None, "too-short"])
def test_a_missing_or_weak_signing_secret_stops_startup(
    monkeypatch: pytest.MonkeyPatch, secret: str | None
) -> None:
    monkeypatch.delenv("NEXUS_JWT_SECRET", raising=False)
    values = {"db_app_password": "x", "db_auth_password": "x"}

    with pytest.raises(ValidationError, match="jwt_secret"):
        Settings(_env_file=None, **values, **({"jwt_secret": secret} if secret else {}))
