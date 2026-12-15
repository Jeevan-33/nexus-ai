"""Append-only records. No foreign keys, so they survive what they describe."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Index, String
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdMixin, now


class AuditLog(IdMixin, Base):
    """What was done inside one organization."""

    __tablename__ = "audit_logs"
    __table_args__ = (Index(None, "organization_id", "occurred_at"),)

    occurred_at: Mapped[datetime] = mapped_column(default=now)
    organization_id: Mapped[UUID]
    actor_type: Mapped[str] = mapped_column(String(20), default="user")
    actor_user_id: Mapped[UUID | None]
    session_id: Mapped[UUID | None]
    request_id: Mapped[UUID | None]
    source_ip: Mapped[str | None] = mapped_column(INET)
    action: Mapped[str] = mapped_column(String(50))
    outcome: Mapped[str] = mapped_column(String(20), default="success")
    target_type: Mapped[str | None] = mapped_column(String(30))
    target_id: Mapped[UUID | None]
    # "metadata" is a reserved name in SQLAlchemy, hence the different attribute name
    details: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, default=dict)


class SecurityEvent(IdMixin, Base):
    """Failures and refusals. Not visible to any organization."""

    __tablename__ = "security_events"

    occurred_at: Mapped[datetime] = mapped_column(default=now, index=True)
    event_type: Mapped[str] = mapped_column(String(50))
    user_id: Mapped[UUID | None]
    session_id: Mapped[UUID | None]
    request_id: Mapped[UUID | None]
    source_ip: Mapped[str | None] = mapped_column(INET)
    details: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, default=dict)
