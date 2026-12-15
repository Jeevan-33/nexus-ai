"""Access tokens, refresh rotation and sessions (ST-03, ST-04, ST-05)."""

from datetime import UTC, datetime, timedelta

import jwt
import pytest
from conftest import TEST_JWT_SECRET
from fastapi.testclient import TestClient
from helpers import AUTH, ORIGIN, Account
from sqlalchemy import Engine, text


def get_me(client: TestClient, token: str):
    return client.get(f"{AUTH}/me", headers={"Authorization": f"Bearer {token}"})


def claims_of(account: Account) -> dict:
    return jwt.decode(account.token, options={"verify_signature": False})


def signed(claims: dict, key: str = TEST_JWT_SECRET) -> str:
    return jwt.encode(claims, key, algorithm="HS256")


def test_the_token_carries_no_personal_data_or_role(admin_a: Account) -> None:
    assert set(claims_of(admin_a)) == {"sub", "sid", "iss", "aud", "iat", "exp"}


def test_a_correctly_signed_copy_is_accepted(admin_a: Account, client: TestClient) -> None:
    assert get_me(client, signed(claims_of(admin_a))).status_code == 200


@pytest.mark.parametrize(
    "change",
    [
        {"exp": datetime.now(UTC) - timedelta(seconds=1)},
        {"aud": "another-api"},
        {"iss": "someone-else"},
        {"sub": "00000000-0000-0000-0000-000000000000"},
        {"sid": "00000000-0000-0000-0000-000000000000"},
        {"sid": "not-a-uuid"},
    ],
)
def test_altered_claims_are_refused(admin_a: Account, client: TestClient, change: dict) -> None:
    response = get_me(client, signed(claims_of(admin_a) | change))

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("claim", ["exp", "iat", "sub", "sid", "iss", "aud"])
def test_every_claim_is_required(admin_a: Account, client: TestClient, claim: str) -> None:
    claims = claims_of(admin_a)
    del claims[claim]

    assert get_me(client, signed(claims)).status_code == 401


def test_forged_tokens_are_refused(admin_a: Account, client: TestClient) -> None:
    claims = claims_of(admin_a)
    header, payload, signature = admin_a.token.split(".")

    for token in (
        signed(claims, key="another-key-" + "z" * 40),
        jwt.encode(claims, None, algorithm="none"),
        f"{header}.{payload}.{signature[::-1]}",
        "not-a-token",
    ):
        assert get_me(client, token).status_code == 401


@pytest.mark.parametrize("header", [None, "Basic abc", "Bearer", "Bearer "])
def test_requests_without_a_token_are_refused(client: TestClient, header: str | None) -> None:
    headers = {"Authorization": header} if header else {}

    assert client.get(f"{AUTH}/me", headers=headers).status_code == 401


def test_a_user_can_list_and_revoke_their_sessions(admin_a: Account) -> None:
    other = Account(**vars(admin_a)).login()
    sessions = admin_a.call("GET", "/auth/sessions").json()
    old = next(s for s in sessions if s["id"] == claims_of(other)["sid"])

    assert admin_a.call("DELETE", f"/auth/sessions/{old['id']}").status_code == 204
    # The token has not expired, but its session is gone
    assert other.call("GET", "/auth/me").status_code == 401


def test_a_user_cannot_revoke_another_users_session(
    admin_a: Account, viewer_a: Account, admin_b: Account
) -> None:
    target = claims_of(viewer_a)["sid"]

    assert admin_a.call("DELETE", f"/auth/sessions/{target}").status_code == 404
    assert admin_b.call("DELETE", f"/auth/sessions/{target}").status_code == 404
    assert viewer_a.call("GET", "/auth/me").status_code == 200


# --- Refresh tokens ---


def cookie_headers(refresh: str, csrf: str, origin: str | None = ORIGIN) -> dict[str, str]:
    headers = {"Cookie": f"nexus_refresh={refresh}; nexus_csrf={csrf}", "X-CSRF-Token": csrf}
    return headers | ({"Origin": origin} if origin else {})


@pytest.fixture
def cookies(admin_a: Account, client: TestClient) -> tuple[str, str]:
    values = client.cookies["nexus_refresh"], client.cookies["nexus_csrf"]
    # Each test sends cookies explicitly
    client.cookies.clear()
    return values


def post(client: TestClient, path: str, headers: dict[str, str]):
    response = client.post(f"{AUTH}/{path}", headers=headers)
    client.cookies.clear()
    return response


def test_refresh_replaces_both_tokens(client: TestClient, cookies) -> None:
    refresh, csrf = cookies

    response = post(client, "refresh", cookie_headers(refresh, csrf))

    assert response.status_code == 200
    assert response.cookies["nexus_refresh"] != refresh
    assert get_me(client, response.json()["access_token"]).status_code == 200


def test_reusing_a_refresh_token_ends_the_session(
    client: TestClient, cookies, superuser: Engine
) -> None:
    old, csrf = cookies
    renewed = post(client, "refresh", cookie_headers(old, csrf))
    new, token = renewed.cookies["nexus_refresh"], renewed.json()["access_token"]

    assert post(client, "refresh", cookie_headers(old, csrf)).status_code == 401
    # The legitimate copy stops working too: we cannot tell which one was stolen
    assert post(client, "refresh", cookie_headers(new, csrf)).status_code == 401
    assert get_me(client, token).status_code == 401
    with superuser.connect() as connection:
        events = connection.execute(text("SELECT event_type FROM security_events")).scalars()
        assert "auth.refresh_reuse" in set(events)


def test_refresh_token_is_stored_only_as_a_hash(cookies, superuser: Engine) -> None:
    with superuser.connect() as connection:
        rows = connection.execute(text("SELECT token_hash FROM refresh_tokens")).scalars()

        assert cookies[0] not in set(rows)


@pytest.mark.parametrize("path", ["refresh", "logout"])
@pytest.mark.parametrize(
    "tamper",
    [
        lambda headers: headers.pop("X-CSRF-Token"),
        lambda headers: headers.update({"X-CSRF-Token": "wrong"}),
        # Header and cookie agree, but not with the value stored for the session
        lambda headers: headers.update(
            {"X-CSRF-Token": "x", "Cookie": headers["Cookie"].split(";")[0] + "; nexus_csrf=x"}
        ),
        lambda headers: headers.pop("Origin"),
        lambda headers: headers.update({"Origin": "https://evil.example.com"}),
    ],
)
def test_cookie_requests_need_origin_and_csrf(
    client: TestClient, cookies, path: str, tamper
) -> None:
    headers = cookie_headers(*cookies)
    tamper(headers)

    assert post(client, path, headers).status_code == 403
    # Nothing was consumed or revoked by the refused request
    assert post(client, "refresh", cookie_headers(*cookies)).status_code == 200


@pytest.mark.parametrize("refresh", ["", "made-up"])
def test_unknown_refresh_token(client: TestClient, cookies, refresh: str) -> None:
    assert post(client, "refresh", cookie_headers(refresh, cookies[1])).status_code == 401


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE refresh_tokens SET expires_at = now() - interval '1 second'",
        "UPDATE sessions SET absolute_expires_at = now() - interval '1 second'",
        "UPDATE users SET disabled_at = now()",
    ],
)
def test_expired_or_disabled_cannot_refresh(
    client: TestClient, cookies, superuser: Engine, statement: str
) -> None:
    with superuser.begin() as connection:
        connection.execute(text(statement))

    assert post(client, "refresh", cookie_headers(*cookies)).status_code == 401


def test_logout_stops_both_tokens(
    admin_a: Account, client: TestClient, cookies: tuple[str, str]
) -> None:
    assert post(client, "logout", cookie_headers(*cookies)).status_code == 204

    assert post(client, "refresh", cookie_headers(*cookies)).status_code == 401
    assert admin_a.call("GET", "/auth/me").status_code == 401
