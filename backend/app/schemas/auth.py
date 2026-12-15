from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.schemas.common import Email, GivenPassword, Name, NewPassword, RequestModel


class RegisterRequest(RequestModel):
    organization_name: Name
    email: Email
    password: NewPassword


class LoginRequest(RequestModel):
    email: Email
    password: GivenPassword


class PasswordChangeRequest(RequestModel):
    current_password: GivenPassword
    new_password: NewPassword


class Registered(BaseModel):
    user_id: UUID
    organization_id: UUID
    role: str


class AccessToken(BaseModel):
    """The refresh token is not here: it travels in a cookie that scripts cannot read."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105
    expires_in: int


class CurrentUser(BaseModel):
    user_id: UUID
    email: str
    organization_id: UUID
    role: str


class SessionInfo(BaseModel):
    id: UUID
    created_at: datetime
    user_agent: str | None
    current: bool
