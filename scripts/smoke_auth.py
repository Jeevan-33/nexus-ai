"""Walk through sign-in, roles and tenant isolation against a running backend.

    python scripts/tasks.py backend      (terminal 1)
    python scripts/tasks.py smoke        (terminal 2)

Each run creates two throwaway organizations with random passwords, which are not printed.
Registration is limited to 10 per 15 minutes from one address, so about 5 runs.
"""

import json
import os
import secrets
import sys
import urllib.error
import urllib.request

BASE = os.environ.get("NEXUS_SMOKE_URL", "http://127.0.0.1:8010")
failures = []


def call(method: str, path: str, body: dict | None = None, token: str = "", headers=None):
    """Return (status, JSON body, response headers)."""
    send = {"Content-Type": "application/json"} | (headers or {})
    if token:
        send["Authorization"] = f"Bearer {token}"
    data = None if body is None else json.dumps(body).encode()
    # BASE is this machine's own server, chosen by the person running the script
    request = urllib.request.Request(  # noqa: S310
        f"{BASE}/api/v1{path}", data=data, headers=send, method=method
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310
            status, raw, received = response.status, response.read(), response.headers
    except urllib.error.HTTPError as error:
        status, raw, received = error.code, error.read(), error.headers
    return status, json.loads(raw) if raw else None, received


def check(what: str, got: int, expected: int) -> None:
    ok = got == expected
    print(f"{'PASS' if ok else 'FAIL'}  {what}: {got}" + ("" if ok else f", expected {expected}"))
    if not ok:
        failures.append(what)


def cookies_from(headers) -> dict[str, str]:
    pairs = (line.split(";")[0].split("=", 1) for line in headers.get_all("Set-Cookie", []))
    return dict(pairs)


def cookie_headers(cookies: dict[str, str]) -> dict[str, str]:
    return {
        "Cookie": "; ".join(f"{name}={value}" for name, value in cookies.items()),
        "X-CSRF-Token": cookies.get("nexus_csrf", ""),
        "Origin": BASE,
    }


def account() -> dict[str, str]:
    return {
        "email": f"smoke-{secrets.token_hex(6)}@example.com",
        "password": f"Pw-{secrets.token_urlsafe(18)}",
    }


def sign_up(name: str) -> tuple[dict, str, dict]:
    who = account()
    status, _, _ = call("POST", "/auth/register", {"organization_name": name, **who})
    check(f"register {name}", status, 201)
    status, body, headers = call("POST", "/auth/login", who)
    check(f"log in to {name}", status, 200)
    if status != 200:
        sys.exit("Cannot continue without signing in.")
    return who, body["access_token"], cookies_from(headers)


def main() -> int:
    admin, token_a, cookies = sign_up("Smoke A")
    _, token_b, _ = sign_up("Smoke B")

    wrong = {**admin, "password": "definitely-not-it-1"}
    check("wrong password", call("POST", "/auth/login", wrong)[0], 401)
    check("no token", call("GET", "/auth/me")[0], 401)
    check("altered token", call("GET", "/auth/me", token=token_a[:-4] + "AAAA")[0], 401)
    check("valid token", call("GET", "/auth/me", token=token_a)[0], 200)

    supplier = {"name": "Smoke Supplier", "default_lead_time_days": 5}
    status, created, _ = call("POST", "/suppliers", supplier, token_a)
    check("admin adds a supplier", status, 201)

    viewer = account()
    check(
        "admin adds a viewer",
        call("POST", "/members", {**viewer, "role": "viewer"}, token_a)[0],
        201,
    )
    viewer_token = call("POST", "/auth/login", viewer)[1]["access_token"]
    check("viewer reads suppliers", call("GET", "/suppliers", token=viewer_token)[0], 200)
    check("viewer cannot add one", call("POST", "/suppliers", supplier, viewer_token)[0], 403)
    check("viewer cannot read audit log", call("GET", "/audit-logs", token=viewer_token)[0], 403)

    status, others, _ = call("GET", "/suppliers", token=token_b)
    check("organization B sees none of A's suppliers", len(others), 0)
    change = {"name": "Taken"}
    check(
        "organization B cannot change A's supplier",
        call("PATCH", f"/suppliers/{created['id']}", change, token_b)[0],
        404,
    )

    status, body, headers = call("POST", "/auth/refresh", headers=cookie_headers(cookies))
    check("refresh", status, 200)
    renewed, new_token = cookies_from(headers), body["access_token"]
    check(
        "old refresh token is refused",
        call("POST", "/auth/refresh", headers=cookie_headers(cookies))[0],
        401,
    )
    check("reuse ended the session", call("GET", "/auth/me", token=new_token)[0], 401)
    check(
        "new refresh token is dead too",
        call("POST", "/auth/refresh", headers=cookie_headers(renewed))[0],
        401,
    )

    _, body, headers = call("POST", "/auth/login", admin)
    cookies, token = cookies_from(headers), body["access_token"]
    check("log out", call("POST", "/auth/logout", headers=cookie_headers(cookies))[0], 204)
    check("token after logout", call("GET", "/auth/me", token=token)[0], 401)

    statuses = [call("POST", "/auth/login", wrong)[0] for _ in range(6)]
    check("repeated wrong passwords are limited", statuses[-1], 429)

    print(f"\n{'All checks passed' if not failures else f'{len(failures)} FAILED'}")
    return 1 if failures else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except urllib.error.URLError:
        sys.exit(f"No server at {BASE}. Start it with: python scripts/tasks.py backend")
