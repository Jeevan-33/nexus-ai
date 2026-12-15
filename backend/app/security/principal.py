"""Who is making a request, and what their role allows."""

from dataclasses import dataclass
from enum import IntEnum
from uuid import UUID


class Role(IntEnum):
    """A higher role can do everything a lower one can."""

    VIEWER = 1
    ANALYST = 2
    ADMIN = 3

    @property
    def stored(self) -> str:
        return self.name.lower()

    @classmethod
    def from_stored(cls, value: str) -> "Role":
        return cls[value.upper()]


@dataclass(frozen=True)
class Caller:
    """Where a request came from, for audit records."""

    request_id: UUID | None = None
    ip: str | None = None
    user_agent: str | None = None


@dataclass(frozen=True)
class Principal:
    """The signed-in user. Built by the server from the session, never from input."""

    user_id: UUID
    organization_id: UUID
    session_id: UUID
    role: Role
    email: str
    caller: Caller
