"""Access tokens (signed JWTs) and refresh tokens (random strings).

The JWT says who and which session, nothing else. Role and organization are read from
the database on every request, so a change or a logout takes effect immediately.
"""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt

from app.core.exceptions import AuthenticationError

ALGORITHM = "HS256"
ISSUER = "nexus-ai"
AUDIENCE = "nexus-ai-api"
REQUIRED = ["exp", "iat", "sub", "sid", "iss", "aud"]

NOT_AUTHENTICATED = "Sign in to continue."


def create_access_token(user_id: UUID, session_id: UUID, secret: str, minutes: int) -> str:
    issued = datetime.now(UTC)
    claims = {
        "sub": str(user_id),
        "sid": str(session_id),
        "iss": ISSUER,
        "aud": AUDIENCE,
        "iat": issued,
        "exp": issued + timedelta(minutes=minutes),
    }
    return jwt.encode(claims, secret, algorithm=ALGORITHM)


def read_access_token(token: str, secret: str) -> tuple[UUID, UUID]:
    """Return (user_id, session_id), or refuse. The reason is never told to the caller."""
    try:
        claims = jwt.decode(
            token,
            secret,
            # Fixed here, never taken from the token's own header
            algorithms=[ALGORITHM],
            audience=AUDIENCE,
            issuer=ISSUER,
            options={"require": REQUIRED},
        )
        return UUID(claims["sub"]), UUID(claims["sid"])
    except (jwt.InvalidTokenError, ValueError, TypeError, AttributeError):
        raise AuthenticationError(NOT_AUTHENTICATED) from None


def new_secret_token() -> str:
    return secrets.token_urlsafe(32)


def fingerprint(value: str) -> str:
    """SHA-256. Right for long random tokens, never for passwords."""
    return hashlib.sha256(value.encode()).hexdigest()
