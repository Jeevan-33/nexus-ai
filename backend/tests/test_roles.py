"""Every protected endpoint, called by every role (ST-07)."""

import pytest
from fastapi.testclient import TestClient
from helpers import Account, new_email, new_password
from sqlalchemy import Engine, text

# Anything else under /api/v1 must refuse a request without a token
PUBLIC = {
    ("post", "/api/v1/auth/register"),
    ("post", "/api/v1/auth/login"),
    # These two are authorized by the refresh cookie and CSRF token instead
    ("post", "/api/v1/auth/refresh"),
    ("post", "/api/v1/auth/logout"),
}
MISSING = "00000000-0000-0000-0000-000000000000"


def test_every_other_endpoint_needs_a_token(client: TestClient) -> None:
    checked = 0
    for path, operations in client.get("/openapi.json").json()["paths"].items():
        for method in operations:
            if path.startswith("/api/") and (method, path) not in PUBLIC:
                url = path.replace("{user_id}", MISSING)
                url = url.replace("{session_id}", MISSING).replace("{supplier_id}", MISSING)
                assert client.request(method, url).status_code == 401, (method, path)
                checked += 1
    assert checked >= 13


def matrix(member: str) -> list[tuple[str, str, dict | None, str]]:
    """(method, path, body, minimum role)."""
    supplier = {"name": "Kaveri Mills", "default_lead_time_days": 7}
    person = {"email": new_email(), "password": new_password(), "role": "viewer"}
    return [
        ("GET", "/organization", None, "viewer"),
        ("GET", "/suppliers", None, "viewer"),
        ("GET", "/auth/me", None, "viewer"),
        ("POST", "/suppliers", supplier, "analyst"),
        ("PATCH", f"/suppliers/{MISSING}", {"name": "x"}, "analyst"),
        ("PATCH", "/organization", {"name": "New name"}, "admin"),
        ("GET", "/audit-logs", None, "admin"),
        ("GET", "/members", None, "admin"),
        ("POST", "/members", person, "admin"),
        ("PATCH", f"/members/{member}", {"role": "viewer"}, "admin"),
        ("DELETE", f"/members/{member}", None, "admin"),
    ]


LEVEL = {"viewer": 1, "analyst": 2, "admin": 3}


@pytest.mark.parametrize("role", ["viewer", "analyst", "admin"])
def test_permission_matrix(admin_a: Account, role: str, superuser: Engine) -> None:
    spare = admin_a.add("viewer")
    caller = admin_a if role == "admin" else admin_a.add(role)

    for method, path, body, needed in matrix(spare.user_id):
        status = caller.call(method, path, json=body).status_code

        if LEVEL[role] >= LEVEL[needed]:
            assert status not in (401, 403), (role, method, path, status)
        else:
            assert status == 403, (role, method, path, status)

    if role != "admin":
        with superuser.connect() as connection:
            events = connection.execute(text("SELECT event_type FROM security_events")).scalars()
            assert "auth.access_denied" in list(events)


def test_a_role_change_applies_to_the_next_request(admin_a: Account) -> None:
    member = admin_a.add("analyst")
    body = {"name": "Kaveri Mills", "default_lead_time_days": 7}

    admin_a.call("PATCH", f"/members/{member.user_id}", json={"role": "viewer"})

    # Same token as before
    assert member.call("POST", "/suppliers", json=body).status_code == 403


def test_a_removed_member_loses_access_at_once(admin_a: Account, viewer_a: Account) -> None:
    admin_a.call("DELETE", f"/members/{viewer_a.user_id}")

    assert viewer_a.call("GET", "/suppliers").status_code == 401


@pytest.mark.parametrize(("method", "body"), [("DELETE", None), ("PATCH", {"role": "viewer"})])
def test_the_last_admin_cannot_be_removed_or_demoted(
    admin_a: Account, method: str, body: dict | None
) -> None:
    response = admin_a.call(method, f"/members/{admin_a.user_id}", json=body)

    assert response.status_code == 409


@pytest.mark.parametrize("role", ["owner", "ADMIN", ""])
def test_unknown_roles_are_refused(admin_a: Account, role: str) -> None:
    body = {"email": new_email(), "password": new_password(), "role": role}

    assert admin_a.call("POST", "/members", json=body).status_code == 422
