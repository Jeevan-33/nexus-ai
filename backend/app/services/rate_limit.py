"""Slows down password guessing. Limits expire by themselves: nobody is locked out for good.

Each attempt is written and committed before it is checked, so a burst of parallel
requests cannot all slip under the limit.
"""

from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from sqlalchemy import delete, func, select, update

from app.core.exceptions import RateLimitedError
from app.db.database import Database
from app.models import LoginAttempt
from app.models.base import now
from app.security.principal import Caller
from app.security.tokens import fingerprint
from app.services.audit import security_event

WINDOW = timedelta(minutes=15)


@dataclass(frozen=True)
class Limits:
    per_account_and_ip: int
    per_account: int
    per_ip: int


LIMITS = {
    "login": Limits(per_account_and_ip=5, per_account=50, per_ip=20),
    "password": Limits(per_account_and_ip=5, per_account=10, per_ip=20),
    "register": Limits(per_account_and_ip=5, per_account=10, per_ip=10),
}


def reserve(database: Database, kind: str, account: str, caller: Caller) -> UUID:
    """Count this attempt as failed until succeeded() says otherwise."""
    key = fingerprint(account)
    limits = LIMITS[kind]
    since = now() - WINDOW
    with database.auth() as session:
        session.execute(delete(LoginAttempt).where(LoginAttempt.occurred_at < since))
        attempt = LoginAttempt(kind=kind, key_hash=key, source_ip=caller.ip)
        session.add(attempt)

    recent = (
        LoginAttempt.kind == kind,
        LoginAttempt.occurred_at >= since,
        LoginAttempt.succeeded.is_(False),
    )
    same_key = LoginAttempt.key_hash == key
    same_ip = LoginAttempt.source_ip == caller.ip
    with database.auth() as session:
        both, account_total, ip_total = session.execute(
            select(
                func.count().filter(same_key, same_ip),
                func.count().filter(same_key),
                func.count().filter(same_ip),
            )
            .select_from(LoginAttempt)
            .where(*recent)
        ).one()
        blocked = (
            both > limits.per_account_and_ip
            or account_total > limits.per_account
            or ip_total > limits.per_ip
        )
        if blocked:
            # A refused attempt does not extend the waiting time
            session.execute(delete(LoginAttempt).where(LoginAttempt.id == attempt.id))
            security_event(session, "auth.rate_limited", caller)
    if blocked:
        raise RateLimitedError("Too many attempts. Try again later.", int(WINDOW.total_seconds()))
    return attempt.id


def succeeded(database: Database, attempt_id: UUID) -> None:
    with database.auth() as session:
        session.execute(
            update(LoginAttempt).where(LoginAttempt.id == attempt_id).values(succeeded=True)
        )
