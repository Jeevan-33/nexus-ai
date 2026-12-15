import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def make_client(environment: str = "production", host: str = "localhost") -> TestClient:
    settings = Settings(_env_file=None, environment=environment)
    return TestClient(create_app(settings), base_url=f"http://{host}")


@pytest.mark.parametrize(("path", "status"), [("/health", "ok"), ("/health/ready", "ready")])
def test_health_endpoints(path: str, status: str) -> None:
    response = make_client().get(path)

    assert response.status_code == 200
    assert response.json() == {"status": status}


def test_unknown_host_is_refused() -> None:
    assert make_client(host="evil.example.com").get("/health").status_code == 400


def test_api_docs_are_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NEXUS_ENVIRONMENT", raising=False)
    client = TestClient(create_app(Settings(_env_file=None)), base_url="http://localhost")

    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_api_docs_are_on_in_development() -> None:
    assert make_client("development").get("/docs").status_code == 200
