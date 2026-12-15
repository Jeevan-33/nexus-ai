import pytest
from conftest import MakeClient

from app.api.dependencies import get_readiness_checks


@pytest.mark.parametrize(("path", "status"), [("/health", "ok"), ("/health/ready", "ready")])
def test_health_endpoints(make_client: MakeClient, path: str, status: str) -> None:
    response = make_client().get(path)

    assert response.status_code == 200
    assert response.json() == {"status": status}


def broken() -> bool:
    raise ConnectionError("password=hunter2")


@pytest.mark.parametrize("check", [lambda: False, broken])
def test_not_ready_reveals_nothing(make_client: MakeClient, log_entries, check) -> None:
    client = make_client()
    client.app.dependency_overrides[get_readiness_checks] = lambda: {"database": check}

    response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "service_unavailable"
    assert "database" not in response.text
    assert any(entry.get("failed_checks") == ["database"] for entry in log_entries)
    assert "hunter2" not in str(log_entries)


def test_unknown_host_is_refused(make_client: MakeClient) -> None:
    assert make_client(host="evil.example.com").get("/health").status_code == 400
