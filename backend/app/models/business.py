"""Tenant business data. Every table here carries organization_id and is under RLS."""

from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedMixin, IdMixin


class Supplier(IdMixin, CreatedMixin, Base):
    __tablename__ = "suppliers"
    __table_args__ = (
        # Lets child tables reference (organization_id, id), so they cannot cross tenants
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "name"),
        CheckConstraint("default_lead_time_days BETWEEN 0 AND 365", name="lead_time"),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(100))
    default_lead_time_days: Mapped[int]
