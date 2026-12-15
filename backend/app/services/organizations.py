"""The organization's own settings and its audit log."""

from sqlalchemy import select

from app.core.exceptions import NotFoundError
from app.db.database import Database
from app.models import AuditLog, Organization
from app.security.principal import Principal, Role
from app.services import audit
from app.services.authorization import require


def get(database: Database, who: Principal) -> Organization:
    require(database, who, Role.VIEWER)
    with database.tenant(who.organization_id) as session:
        organization = session.get(Organization, who.organization_id)
        if organization is None:
            raise NotFoundError("Organization not found.")
        return organization


def rename(database: Database, who: Principal, name: str) -> Organization:
    require(database, who, Role.ADMIN)
    with database.tenant(who.organization_id) as session:
        organization = session.get(Organization, who.organization_id)
        organization.name = name
        audit.record(
            session,
            "organization.updated",
            organization_id=who.organization_id,
            actor_user_id=who.user_id,
            session_id=who.session_id,
            caller=who.caller,
            target_type="organization",
            target_id=who.organization_id,
            details={"fields": ["name"]},
        )
    return organization


def audit_log(database: Database, who: Principal, limit: int, offset: int) -> list[AuditLog]:
    require(database, who, Role.ADMIN)
    with database.tenant(who.organization_id) as session:
        return list(
            session.scalars(
                select(AuditLog)
                .where(AuditLog.organization_id == who.organization_id)
                .order_by(AuditLog.occurred_at.desc(), AuditLog.id)
                .limit(limit)
                .offset(offset)
            )
        )
