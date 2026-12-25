"""Writes audit entries and security events inside the caller's transaction."""

from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import AuditLog, SecurityEvent
from app.security.principal import Caller

# The only details each action may record. Never passwords, tokens or email addresses
ALLOWED_DETAILS: dict[str, frozenset[str]] = {
    "organization.registered": frozenset(),
    "organization.updated": frozenset({"fields"}),
    "auth.login": frozenset(),
    "auth.logout": frozenset(),
    "auth.password_changed": frozenset(),
    "session.revoked": frozenset(),
    "member.added": frozenset({"role"}),
    "member.role_changed": frozenset({"old_role", "new_role"}),
    "member.removed": frozenset({"role"}),
    "supplier.created": frozenset(),
    "supplier.updated": frozenset({"fields"}),
    "dataset.imported": frozenset({"kind"}),
    "dataset.rejected": frozenset({"kind"}),
    "dataset.replaced": frozenset({"kind"}),
    "dataset.deleted": frozenset({"kind"}),
    "model.trained": frozenset({"task"}),
    "document.uploaded": frozenset({"min_role"}),
    "document.access_changed": frozenset({"old_role", "new_role"}),
    "document.deleted": frozenset(),
    "report.exported": frozenset({"report", "format"}),
}
# The network address is kept only for account and access changes
ACTIONS_WITH_IP = ("organization.registered", "auth.", "member.", "session.")


def record(
    session: Session,
    action: str,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    session_id: UUID | None,
    caller: Caller,
    target_type: str | None = None,
    target_id: UUID | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    details = details or {}
    if unknown := set(details) - ALLOWED_DETAILS[action]:
        raise ValueError(f"Details not allowed for {action}: {sorted(unknown)}")
    session.add(
        AuditLog(
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            session_id=session_id,
            request_id=caller.request_id,
            source_ip=caller.ip if action.startswith(ACTIONS_WITH_IP) else None,
            action=action,
            target_type=target_type,
            target_id=target_id,
            details=details,
        )
    )


def security_event(
    session: Session,
    event_type: str,
    caller: Caller,
    *,
    user_id: UUID | None = None,
    session_id: UUID | None = None,
) -> None:
    session.add(
        SecurityEvent(
            event_type=event_type,
            user_id=user_id,
            session_id=session_id,
            request_id=caller.request_id,
            source_ip=caller.ip,
        )
    )
