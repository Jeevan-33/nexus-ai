"""Error handling, size limits and logging."""

import logging

import pytest
from conftest import MakeClient
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core.logging import JsonFormatter

URL = "/api/v1/auth/register"


def add_failing_routes(client: TestClient) -> None:
    class Out(BaseModel):
        count: int

    @client.app.get("/boom/{item}")
    def boom(item: str) -> None:
        raise RuntimeError("secret-marker")

    @client.app.get("/bad-response")
    def bad_response() -> Out:
        return {"count": "secret-marker"}


@pytest.mark.parametrize("path", ["/boom/secret-item", "/bad-response"])
def test_unexpected_error_reveals_nothing(client: TestClient, log_entries, path: str) -> None:
    add_failing_routes(client)

    response = client.get(path, headers={"Origin": "http://localhost:5173"})

    assert response.status_code == 500
    error = response.json()["error"]
    assert error["code"] == "internal_error"
    assert error["request_id"] == response.headers["x-request-id"]
    assert "secret" not in response.text
    # The browser can only read the error if CORS headers are on it too
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "secret" not in str(log_entries)
    failure = next(e for e in log_entries if e["message"] == "unhandled_error")
    assert failure["request_id"] == error["request_id"]
    assert failure["traceback"]


def test_one_log_line_per_request_without_input(client: TestClient, log_entries) -> None:
    client.get(
        "/api/v1/auth/me?value=marker-123",
        headers={"Authorization": "Bearer marker-token"},
    )

    [entry] = [e for e in log_entries if e["message"] == "request"]
    assert entry["method"] == "GET"
    assert entry["route"] == "/api/v1/auth/me"
    assert entry["status"] == 401
    assert entry["duration_ms"] >= 0
    assert "marker" not in str(log_entries)


def test_log_shows_route_pattern_not_the_path(client: TestClient, log_entries) -> None:
    add_failing_routes(client)

    client.get("/boom/secret-item")
    client.get("/no/such/secret-path")

    routes = [e["route"] for e in log_entries if e["message"] == "request"]
    assert routes == ["/boom/{item}", "unmatched"]


def test_server_messages_are_not_written_twice(make_client: MakeClient) -> None:
    server = logging.getLogger("uvicorn")
    server.addHandler(logging.StreamHandler())  # what uvicorn does before loading the app

    make_client()
    make_client()

    assert [type(h.formatter) for h in server.handlers] == [JsonFormatter]


def test_request_id_from_the_caller_is_ignored(client: TestClient) -> None:
    first = client.get("/health", headers={"X-Request-ID": "forged"})
    second = client.get("/health")

    assert first.headers["x-request-id"] != "forged"
    assert first.headers["x-request-id"] != second.headers["x-request-id"]


@pytest.mark.parametrize("declared", [True, False])
def test_oversized_body(make_client: MakeClient, declared: bool) -> None:
    client = make_client(environment="development", max_request_bytes=100)
    body = b'{"sku": "' + b"x" * 200 + b'"}'
    # A generator is sent chunked, without a Content-Length header
    content = body if declared else (body[i : i + 50] for i in range(0, len(body), 50))

    response = client.post(URL, content=content, headers={"Content-Type": "application/json"})

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


@pytest.mark.parametrize(
    ("content", "content_type"),
    [
        (b"{not json", "application/json"),
        (b"[1, 2]", "application/json"),
        (b"", "application/json"),
        (b"email=a&password=b", "application/x-www-form-urlencoded"),
        (b"\xff\xfe", "application/json"),
    ],
)
def test_unreadable_body(client: TestClient, content: bytes, content_type: str) -> None:
    response = client.post(URL, content=content, headers={"Content-Type": content_type})

    assert response.status_code in (400, 422)
    assert set(response.json()) == {"error"}


def test_rejected_values_are_not_echoed_and_the_list_is_capped(client: TestClient) -> None:
    body = {"email": "marker-8841", "password": "marker-77"} | {f"x{n}": n for n in range(100)}

    response = client.post(URL, json=body)

    assert len(response.json()["error"]["details"]) == 20
    assert "marker-" not in response.text


@pytest.mark.parametrize(
    ("method", "path", "allowed"), [("GET", URL, "POST"), ("POST", "/health", "GET")]
)
def test_wrong_method(client: TestClient, method: str, path: str, allowed: str) -> None:
    response = client.request(method, path)

    assert response.status_code == 405
    assert response.headers["allow"] == allowed


@pytest.mark.parametrize("path", ["/nope", "/api/v2/auth/me", "/auth/me"])
def test_unknown_path(client: TestClient, path: str) -> None:
    response = client.get(path)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
