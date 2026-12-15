"""Suppliers: viewers read, analysts and admins write."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.db.database import Database
from app.models import Supplier
from app.security.principal import Principal, Role
from app.services import audit
from app.services.authorization import require

DUPLICATE = "A supplier with this name already exists."


def list_suppliers(database: Database, who: Principal, limit: int, offset: int) -> list[Supplier]:
    require(database, who, Role.VIEWER)
    with database.tenant(who.organization_id) as session:
        return list(
            session.scalars(
                select(Supplier)
                # Filtered here as well as by Row-Level Security: two independent locks
                .where(Supplier.organization_id == who.organization_id)
                .order_by(Supplier.name, Supplier.id)
                .limit(limit)
                .offset(offset)
            )
        )


def create(database: Database, who: Principal, name: str, lead_time_days: int) -> Supplier:
    require(database, who, Role.ANALYST)
    try:
        with database.tenant(who.organization_id) as session:
            supplier = Supplier(
                organization_id=who.organization_id,
                name=name,
                default_lead_time_days=lead_time_days,
            )
            session.add(supplier)
            session.flush()
            _audit(session, who, "supplier.created", supplier.id)
    except IntegrityError:
        raise ConflictError(DUPLICATE) from None
    return supplier


def update(database: Database, who: Principal, supplier_id: UUID, changes: dict) -> Supplier:
    require(database, who, Role.ANALYST)
    try:
        with database.tenant(who.organization_id) as session:
            supplier = session.scalar(
                select(Supplier).where(
                    Supplier.id == supplier_id,
                    Supplier.organization_id == who.organization_id,
                )
            )
            if supplier is None:
                raise NotFoundError("Supplier not found.")
            for field, value in changes.items():
                setattr(supplier, field, value)
            _audit(session, who, "supplier.updated", supplier_id, {"fields": sorted(changes)})
    except IntegrityError:
        raise ConflictError(DUPLICATE) from None
    return supplier


def _audit(
    session: Session, who: Principal, action: str, supplier_id: UUID, details: dict | None = None
) -> None:
    audit.record(
        session,
        action,
        organization_id=who.organization_id,
        actor_user_id=who.user_id,
        session_id=who.session_id,
        caller=who.caller,
        target_type="supplier",
        target_id=supplier_id,
        details=details,
    )
