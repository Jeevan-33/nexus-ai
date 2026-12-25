"""Uploaded documents, their passages and vectors, and each user's conversations."""

from datetime import datetime
from uuid import UUID

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedMixin, IdMixin, now


def _organization() -> Mapped[UUID]:
    return mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))


class Document(IdMixin, CreatedMixin, Base):
    """The file itself is not kept, only its text in passages."""

    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("min_role IN ('viewer', 'analyst', 'admin')", name="min_role"),
        CheckConstraint("file_format IN ('pdf', 'txt', 'md')", name="file_format"),
    )

    organization_id: Mapped[UUID] = _organization()
    # No foreign key: the record outlives the user
    uploaded_by: Mapped[UUID]
    title: Mapped[str] = mapped_column(String(200))
    file_name: Mapped[str] = mapped_column(String(255))
    file_format: Mapped[str] = mapped_column(String(10))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    checksum: Mapped[str] = mapped_column(String(64))
    # The lowest role that may see, search and be quoted this document
    min_role: Mapped[str] = mapped_column(String(10))
    page_count: Mapped[int]
    chunk_count: Mapped[int]
    embedding_model: Mapped[str] = mapped_column(String(100))
    # Holds text that reads like orders to an AI. A warning for people, not a block
    flagged: Mapped[bool] = mapped_column(default=False, server_default=false())


class DocumentChunk(IdMixin, Base):
    __tablename__ = "document_chunks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["documents.organization_id", "documents.id"],
            ondelete="CASCADE",
        ),
        Index("ix_document_chunks_organization_id_document_id", "organization_id", "document_id"),
    )

    organization_id: Mapped[UUID] = _organization()
    document_id: Mapped[UUID]
    position: Mapped[int]
    page_number: Mapped[int | None]
    content: Mapped[str] = mapped_column(Text)
    # No fixed size: it depends on the configured model, which is recorded beside it
    embedding: Mapped[list[float]] = mapped_column(VECTOR(), deferred=True)
    embedding_model: Mapped[str] = mapped_column(String(100))


class Conversation(IdMixin, CreatedMixin, Base):
    """Private to the person who started it."""

    __tablename__ = "conversations"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        Index("ix_conversations_organization_id_user_id", "organization_id", "user_id"),
    )

    organization_id: Mapped[UUID] = _organization()
    user_id: Mapped[UUID]
    title: Mapped[str] = mapped_column(String(200))
    updated_at: Mapped[datetime] = mapped_column(default=now)


class Message(IdMixin, CreatedMixin, Base):
    __tablename__ = "messages"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "conversation_id"],
            ["conversations.organization_id", "conversations.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("role IN ('user', 'assistant')", name="role"),
        Index("ix_messages_conversation_id_created_at", "conversation_id", "created_at"),
    )

    organization_id: Mapped[UUID] = _organization()
    conversation_id: Mapped[UUID]
    role: Mapped[str] = mapped_column(String(10))
    content: Mapped[str] = mapped_column(Text)
    status: Mapped[str | None] = mapped_column(String(20))
    citations: Mapped[list] = mapped_column(JSONB, default=list)
    # Every document whose text could have shaped this message
    document_ids: Mapped[list] = mapped_column(JSONB, default=list)
    model: Mapped[str | None] = mapped_column(String(100))
    latency_ms: Mapped[int | None]
