"""Important operations are recorded, without secrets (ST-18, ST-23)."""

from helpers import Account, new_email, new_password
from sqlalchemy import Engine, text

SUPPLIER = {"name": "Kaveri Mills", "default_lead_time_days": 7}


def test_important_operations_are_recorded(admin_a: Account, superuser: Engine) -> None:
    member = admin_a.add("viewer")
    admin_a.call("PATCH", f"/members/{member.user_id}", json={"role": "analyst"})
    admin_a.call("DELETE", f"/members/{member.user_id}")
    supplier = admin_a.call("POST", "/suppliers", json=SUPPLIER).json()
    admin_a.call("PATCH", f"/suppliers/{supplier['id']}", json={"default_lead_time_days": 9})
    admin_a.call("PATCH", "/organization", json={"name": "Asha Retail"})

    entries = admin_a.call("GET", "/audit-logs").json()

    assert [e["action"] for e in reversed(entries)] == [
        "organization.registered",
        "auth.login",
        "member.added",
        "auth.login",
        "member.role_changed",
        "member.removed",
        "supplier.created",
        "supplier.updated",
        "organization.updated",
    ]
    changed = next(e for e in entries if e["action"] == "member.role_changed")
    assert changed["details"] == {"old_role": "viewer", "new_role": "analyst"}
    assert changed["actor_user_id"] == admin_a.user_id
    assert changed["target_id"] == member.user_id
    with superuser.connect() as connection:
        rows = connection.execute(
            text("SELECT action, request_id, source_ip FROM audit_logs")
        ).fetchall()
    assert all(row.request_id for row in rows)
    # The network address is kept for account changes only
    assert all(
        bool(row.source_ip) == row.action.startswith(("auth.", "member.", "organization.reg"))
        for row in rows
    )


def test_nothing_secret_reaches_logs_or_records(
    admin_a: Account, superuser: Engine, log_entries: list[dict]
) -> None:
    password, email = new_password(), new_email()
    body = {"email": email, "password": password, "role": "viewer"}
    admin_a.call("POST", "/members", json=body)
    login = admin_a.client.post("/api/v1/auth/login", json={"email": email, "password": password})
    admin_a.client.post(
        "/api/v1/auth/login", json={"email": email, "password": "wrong-marker-password"}
    )
    secrets = [
        password,
        "wrong-marker-password",
        admin_a.token,
        login.json()["access_token"],
        login.cookies["nexus_refresh"],
        login.cookies["nexus_csrf"],
    ]

    with superuser.connect() as connection:
        records = connection.execute(
            text("SELECT a::text FROM audit_logs a UNION ALL SELECT s::text FROM security_events s")
        ).scalars()
        written = str(log_entries) + " ".join(records)

    assert not [value for value in secrets if value in written]
    assert email not in written
    assert any(e.get("user_id") == admin_a.user_id for e in log_entries)
