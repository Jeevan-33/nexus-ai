"""Managing who belongs to the organization. Admin only."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.db.database import Database
from app.models import Membership, User
from app.security.principal import Principal, Role
from app.services import audit, auth
from app.services.authorization import require


def list_members(database: Database, who: Principal) -> list[tuple[UUID, str, str]]:
    """(user_id, email, role) for each member."""
    require(database, who, Role.ADMIN)
    with database.tenant(who.organization_id) as session:
        rows = session.execute(
            select(User.id, User.email, Membership.role)
            .join(Membership, Membership.user_id == User.id)
            .where(Membership.organization_id == who.organization_id)
            .order_by(User.email)
        )
        return [tuple(row) for row in rows]


def add_member(database: Database, who: Principal, email: str, password: str, role: Role) -> UUID:
    require(database, who, Role.ADMIN)
    return auth.add_member_account(database, who, email, password, role)


def _membership_to_change(
    session: Session, who: Principal, user_id: UUID, *, stays_admin: bool
) -> Membership:
    # Locking the admin rows stops two admins removing each other at the same moment
    admins = session.scalars(
        select(Membership)
        .where(
            Membership.organization_id == who.organization_id,
            Membership.role == Role.ADMIN.stored,
        )
        .with_for_update()
    ).all()
    membership = session.get(Membership, (user_id, who.organization_id))
    if membership is None:
        raise NotFoundError("Member not found.")
    if membership.role == Role.ADMIN.stored and not stays_admin and len(admins) == 1:
        raise ConflictError("The organization must keep at least one admin.")
    return membership


def change_role(database: Database, who: Principal, user_id: UUID, role: Role) -> None:
    require(database, who, Role.ADMIN)
    with database.tenant(who.organization_id) as session:
        membership = _membership_to_change(session, who, user_id, stays_admin=role == Role.ADMIN)
        old_role, membership.role = membership.role, role.stored
        _audit(
            session,
            who,
            "member.role_changed",
            user_id,
            {"old_role": old_role, "new_role": role.stored},
        )


def remove_member(database: Database, who: Principal, user_id: UUID) -> None:
    require(database, who, Role.ADMIN)
    with database.tenant(who.organization_id) as session:
        membership = _membership_to_change(session, who, user_id, stays_admin=False)
        session.delete(membership)
        _audit(session, who, "member.removed", user_id, {"role": membership.role})


def _audit(
    session: Session, who: Principal, action: str, user_id: UUID, details: dict[str, str]
) -> None:
    audit.record(
        session,
        action,
        organization_id=who.organization_id,
        actor_user_id=who.user_id,
        session_id=who.session_id,
        caller=who.caller,
        target_type="user",
        target_id=user_id,
        details=details,
    )
