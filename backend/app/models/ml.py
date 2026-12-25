"""Trained models. One row per training run: the experiment record and the saved model."""

from datetime import date
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, LargeBinary, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedMixin, IdMixin


class MlModel(IdMixin, CreatedMixin, Base):
    __tablename__ = "ml_models"
    __table_args__ = (
        UniqueConstraint("organization_id", "task", "version"),
        CheckConstraint("task IN ('sales', 'demand', 'anomaly')", name="task"),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    # No foreign key: the record outlives the user
    created_by: Mapped[UUID]
    task: Mapped[str] = mapped_column(String(20))
    version: Mapped[int]
    algorithm: Mapped[str] = mapped_column(String(40))
    data_from: Mapped[date]
    data_to: Mapped[date]
    data_fingerprint: Mapped[str] = mapped_column(String(64))
    # What was compared and how each did
    metrics: Mapped[dict] = mapped_column(JSONB)
    # What prediction needs besides the estimator
    params: Mapped[dict] = mapped_column(JSONB)
    warnings: Mapped[list] = mapped_column(JSONB)
    library_versions: Mapped[dict] = mapped_column(JSONB)
    # Emptied for old versions, whose record is kept
    artifact: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    artifact_sha256: Mapped[str] = mapped_column(String(64))
