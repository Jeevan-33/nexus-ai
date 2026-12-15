"""Registration, password storage, sign-in and rate limiting (ST-01, ST-02)."""

import pytest
from conftest import MakeClient
from fastapi.testclient import TestClient
from helpers import AUTH, Account, new_email, new_password, sign_up
from sqlalchemy import Engine, text


def registration(**changes: object) -> dict:
    return {
        "organization_name": "Asha Stores",
        "email": new_email(),
        "password": new_password(),
    } | changes


def test_registration_creates_an_admin(client: TestClient) -> None:
    account = sign_up(client, "Asha Stores")

    me = account.call("GET", "/auth/me").json()

    assert me["role"] == "admin"
    assert me["email"] == account.email
    assert me["organization_id"] == account.organization_id


def test_only_an_argon2id_hash_is_stored(admin_a: Account, superuser: Engine) -> None:
    with superuser.connect() as connection:
        stored = connection.scalar(text("SELECT password_hash FROM users"))
        rows = connection.execute(
            text("SELECT u::text FROM users u UNION ALL SELECT a::text FROM audit_logs a")
        ).scalars()

        assert stored.startswith("$argon2id$v=19$m=19456,t=2,p=1$")
        assert all(admin_a.password not in row for row in rows)


def test_same_email_cannot_register_twice(client: TestClient) -> None:
    body = registration()
    assert client.post(f"{AUTH}/register", json=body).status_code == 201

    response = client.post(f"{AUTH}/register", json=body | {"email": body["email"].upper()})

    assert response.status_code == 409


@pytest.mark.parametrize(
    "change",
    [
        {"password": "short"},
        {"password": "a" * 129},
        {"password": "passwordpassword"},
        {"password": "aaaaaaaaaaaaaaaa"},
        {"email": "not-an-email"},
        {"organization_name": "   "},
        {"organization_name": "bad\u0000name"},
        {"role": "viewer"},
        {"organization_id": "00000000-0000-0000-0000-000000000000"},
    ],
)
def test_invalid_registration(client: TestClient, change: dict) -> None:
    response = client.post(f"{AUTH}/register", json=registration(**change))

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_password_containing_the_email_name_is_refused(client: TestClient) -> None:
    body = registration(email="ramesh@example.com", password="Ramesh-2026-shop")

    assert client.post(f"{AUTH}/register", json=body).status_code == 422


def test_login_sets_a_protected_refresh_cookie(admin_a: Account, client: TestClient) -> None:
    response = client.post(
        f"{AUTH}/login", json={"email": admin_a.email.upper(), "password": admin_a.password}
    )

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert set(response.json()) == {"access_token", "token_type", "expires_in"}
    assert response.json()["expires_in"] == 600
    refresh, csrf = response.headers.get_list("set-cookie")
    assert "HttpOnly" in refresh and "SameSite=strict" in refresh
    assert "Path=/api/v1/auth" in refresh
    assert "HttpOnly" not in csrf


def test_cookies_require_https_in_production(make_client: MakeClient) -> None:
    account = sign_up(make_client(environment="development"), "Asha Stores")
    production = make_client()

    response = production.post(
        f"{AUTH}/login", json={"email": account.email, "password": account.password}
    )

    assert all("Secure" in cookie for cookie in response.headers.get_list("set-cookie"))


def failed_login(client: TestClient, email: str):
    return client.post(f"{AUTH}/login", json={"email": email, "password": "wrong-password-1"})


def test_wrong_password_and_unknown_email_look_the_same(
    admin_a: Account, client: TestClient
) -> None:
    wrong = failed_login(client, admin_a.email)
    unknown = failed_login(client, new_email())

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]
    assert not wrong.headers.get_list("set-cookie")


@pytest.mark.parametrize("known", [True, False])
def test_repeated_failures_are_slowed_down(
    admin_a: Account, client: TestClient, known: bool
) -> None:
    email = admin_a.email if known else new_email()

    statuses = [failed_login(client, email).status_code for _ in range(7)]

    assert statuses == [401] * 5 + [429] * 2
    assert int(failed_login(client, email).headers["retry-after"]) > 0


def test_the_limit_also_blocks_the_right_password_from_that_address(
    admin_a: Account, client: TestClient, make_client: MakeClient
) -> None:
    for _ in range(5):
        failed_login(client, admin_a.email)
    body = {"email": admin_a.email, "password": admin_a.password}

    assert client.post(f"{AUTH}/login", json=body).status_code == 429
    # An attacker elsewhere cannot lock the real owner out
    elsewhere = make_client(environment="development", ip="203.0.113.9")
    assert elsewhere.post(f"{AUTH}/login", json=body).status_code == 200


def test_successful_logins_do_not_count(admin_a: Account) -> None:
    for _ in range(8):
        admin_a.login()


def test_a_user_without_a_membership_cannot_sign_in(
    admin_a: Account, viewer_a: Account, client: TestClient
) -> None:
    assert admin_a.call("DELETE", f"/members/{viewer_a.user_id}").status_code == 204

    response = client.post(
        f"{AUTH}/login", json={"email": viewer_a.email, "password": viewer_a.password}
    )

    assert response.status_code == 401


def test_password_change_signs_out_other_devices(admin_a: Account) -> None:
    other = Account(**vars(admin_a)).login()
    replacement = new_password()

    wrong = admin_a.call(
        "POST",
        "/auth/password",
        json={"current_password": "not-the-password", "new_password": replacement},
    )
    done = admin_a.call(
        "POST",
        "/auth/password",
        json={"current_password": admin_a.password, "new_password": replacement},
    )

    assert wrong.status_code == 422
    assert done.status_code == 204
    assert admin_a.call("GET", "/auth/me").status_code == 200
    assert other.call("GET", "/auth/me").status_code == 401
    admin_a.password = replacement
    admin_a.login()


def test_database_outage_gives_503(make_client: MakeClient) -> None:
    client = make_client(db_port=1)

    response = client.post(
        f"{AUTH}/login", json={"email": "a@example.com", "password": "whatever-1234"}
    )

    assert response.status_code == 503
    assert client.get("/health").status_code == 200
    assert client.get("/health/ready").status_code == 503
