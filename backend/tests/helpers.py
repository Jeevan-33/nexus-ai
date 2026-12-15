"""Accounts made through the real API."""

import secrets
from dataclasses import dataclass

from fastapi.testclient import TestClient

AUTH = "/api/v1/auth"
ORIGIN = "http://localhost"


def new_password() -> str:
    return f"Pw-{secrets.token_urlsafe(18)}"


def new_email() -> str:
    return f"user-{secrets.token_hex(6)}@example.com"


@dataclass
class Account:
    client: TestClient
    email: str
    password: str
    user_id: str
    organization_id: str
    token: str = ""

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}

    def call(self, method: str, path: str, **kwargs):
        return self.client.request(method, f"/api/v1{path}", headers=self.headers, **kwargs)

    def login(self) -> "Account":
        response = self.client.post(
            f"{AUTH}/login", json={"email": self.email, "password": self.password}
        )
        assert response.status_code == 200, response.text
        self.token = response.json()["access_token"]
        return self

    def add(self, role: str) -> "Account":
        """An admin adds a member, who then signs in."""
        email, password = new_email(), new_password()
        response = self.call(
            "POST", "/members", json={"email": email, "password": password, "role": role}
        )
        assert response.status_code == 201, response.text
        member = Account(
            self.client, email, password, response.json()["user_id"], self.organization_id
        )
        return member.login()


def sign_up(client: TestClient, organization: str) -> Account:
    email, password = new_email(), new_password()
    response = client.post(
        f"{AUTH}/register",
        json={"organization_name": organization, "email": email, "password": password},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    return Account(client, email, password, body["user_id"], body["organization_id"]).login()
