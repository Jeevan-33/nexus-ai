"""Organizations, users, memberships and login sessions."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedMixin, IdMixin, now


class Organization(IdMixin, CreatedMixin, Base):
    """A tenant. Only the India settings are accepted until more are built."""

    __tablename__ = "organizations"
    __table_args__ = (
        CheckConstraint("country = 'IN'", name="country"),
        CheckConstraint("currency = 'INR'", name="currency"),
        CheckConstraint("timezone = 'Asia/Kolkata'", name="timezone"),
        CheckConstraint("locale = 'en-IN'", name="locale"),
        CheckConstraint("date_format = 'DD/MM/YYYY'", name="date_format"),
    )

    name: Mapped[str] = mapped_column(String(100))
    country: Mapped[str] = mapped_column(String(2), default="IN")
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    timezone: Mapped[str] = mapped_column(String(50), default="Asia/Kolkata")
    locale: Mapped[str] = mapped_column(String(10), default="en-IN")
    date_format: Mapped[str] = mapped_column(String(10), default="DD/MM/YYYY")


class User(IdMixin, CreatedMixin, Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("email = lower(email)", name="email_lowercase"),)

    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    disabled_at: Mapped[datetime | None]


class Membership(CreatedMixin, Base):
    """Which users belong to which organization, and with what role."""

    __tablename__ = "memberships"
    __table_args__ = (CheckConstraint("role IN ('admin', 'analyst', 'viewer')", name="role"),)

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    role: Mapped[str] = mapped_column(String(20))


class UserSession(IdMixin, CreatedMixin, Base):
    """One signed-in device. Revoking it stops its access and refresh tokens."""

    __tablename__ = "sessions"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    active_organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    csrf_token_hash: Mapped[str] = mapped_column(String(64))
    absolute_expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    created_ip: Mapped[str | None] = mapped_column(INET)
    user_agent: Mapped[str | None] = mapped_column(String(200))


class RefreshToken(IdMixin, CreatedMixin, Base):
    __tablename__ = "refresh_tokens"

    session_id: Mapped[UUID] = mapped_column(
        ForeignKey("sessions.id", ondelete="CASCADE"), index=True
    )
    # Only a SHA-256 hash is stored, so a copy of the database cannot be used to sign in
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]


class LoginAttempt(IdMixin, Base):
    """Recent attempts, for slowing down password guessing."""

    __tablename__ = "login_attempts"
    __table_args__ = (
        Index(None, "kind", "key_hash", "occurred_at"),
        Index(None, "kind", "source_ip", "occurred_at"),
    )

    kind: Mapped[str] = mapped_column(String(20))
    key_hash: Mapped[str] = mapped_column(String(64))
    source_ip: Mapped[str | None] = mapped_column(INET)
    succeeded: Mapped[bool] = mapped_column(default=False)
    occurred_at: Mapped[datetime] = mapped_column(default=now)
