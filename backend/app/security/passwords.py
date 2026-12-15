"""Password hashing with Argon2id. Plaintext passwords are never stored or logged."""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

# OWASP minimum: 19 MiB, 2 passes, 1 lane. Kept low enough for several logins at once
# inside a small container. Raise after measuring; old hashes are upgraded at login
_hasher = PasswordHasher(memory_cost=19_456, time_cost=2, parallelism=1)

# Verified when the email is unknown, so that both failures take the same time
_DUMMY_HASH = _hasher.hash("no account has this password")

# A short list, not a full breached-password check
_COMMON = frozenset(
    {
        "123456789012",
        "1234567890123",
        "password1234",
        "password12345",
        "passwordpassword",
        "qwertyuiop123",
        "qwerty123456",
        "iloveyou1234",
        "adminadminadmin",
        "welcome12345",
        "changeme1234",
        "letmein123456",
    }
)


def problem_with(password: str, email: str) -> str | None:
    """Why a new password is unacceptable, or None. Length is checked by the schema."""
    lowered = password.lower()
    name = email.split("@")[0].lower()
    if lowered in _COMMON or len(set(password)) < 5:
        return "This password is too common or too repetitive."
    if len(name) >= 4 and name in lowered:
        return "The password must not contain your email name."
    return None


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        matched = _hasher.verify(password_hash or _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return matched and password_hash is not None


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)
