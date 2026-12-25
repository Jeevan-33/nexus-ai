"""Documents, passages with vectors, and private conversations, under Row-Level Security.

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import VECTOR
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

ORG = "NULLIF(current_setting('app.current_org_id', true), '')::uuid"
USER = "NULLIF(current_setting('app.current_user_id', true), '')::uuid"
IN_ORG = f"organization_id = {ORG}"
# A conversation is its owner's. A message is visible when its conversation is
POLICIES = {
    "documents": IN_ORG,
    "document_chunks": IN_ORG,
    "conversations": f"{IN_ORG} AND user_id = {USER}",
    "messages": (
        f"{IN_ORG} AND EXISTS (SELECT 1 FROM conversations c WHERE c.id = conversation_id)"  # noqa: S608
    ),
}
GRANTS = {
    "documents": "SELECT, INSERT, DELETE, UPDATE (min_role, embedding_model)",
    "document_chunks": "SELECT, INSERT, UPDATE (embedding, embedding_model)",
    "conversations": "SELECT, INSERT, DELETE, UPDATE (updated_at)",
    "messages": "SELECT, INSERT",
}


def _id_columns() -> list[sa.Column]:
    return [
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
    ]


def _created() -> sa.Column:
    return sa.Column("created_at", sa.DateTime(timezone=True), nullable=False)


def _keys(table: str) -> list:
    return [
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f(f"fk_{table}_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
    ]


def _parent(table: str, column: str, parent: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["organization_id", column],
        [f"{parent}.organization_id", f"{parent}.id"],
        name=op.f(f"fk_{table}_organization_id_{column}_{parent}"),
        ondelete="CASCADE",
    )


def upgrade() -> None:
    # Added by a superuser beforehand (docker/db-init, or scripts/tasks.py db).
    # This line then does nothing, and otherwise fails with a clear message
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "documents",
        *_id_columns(),
        sa.Column("uploaded_by", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("file_format", sa.String(length=10), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("checksum", sa.String(length=64), nullable=False),
        sa.Column("min_role", sa.String(length=10), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=False),
        sa.Column("chunk_count", sa.Integer(), nullable=False),
        sa.Column("embedding_model", sa.String(length=100), nullable=False),
        _created(),
        sa.CheckConstraint(
            "min_role IN ('viewer', 'analyst', 'admin')", name=op.f("ck_documents_min_role")
        ),
        sa.CheckConstraint(
            "file_format IN ('pdf', 'txt', 'md')", name=op.f("ck_documents_file_format")
        ),
        sa.UniqueConstraint("organization_id", "id", name=op.f("uq_documents_organization_id_id")),
        *_keys("documents"),
    )
    op.create_table(
        "document_chunks",
        *_id_columns(),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding", VECTOR(), nullable=False),
        sa.Column("embedding_model", sa.String(length=100), nullable=False),
        _parent("document_chunks", "document_id", "documents"),
        *_keys("document_chunks"),
    )
    op.create_index(
        "ix_document_chunks_organization_id_document_id",
        "document_chunks",
        ["organization_id", "document_id"],
    )
    op.create_table(
        "conversations",
        *_id_columns(),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        _created(),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_conversations_organization_id_id")
        ),
        *_keys("conversations"),
    )
    op.create_index(
        "ix_conversations_organization_id_user_id",
        "conversations",
        ["organization_id", "user_id"],
    )
    op.create_table(
        "messages",
        *_id_columns(),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=10), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=True),
        sa.Column("citations", postgresql.JSONB(), nullable=False),
        sa.Column("document_ids", postgresql.JSONB(), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        _created(),
        sa.CheckConstraint("role IN ('user', 'assistant')", name=op.f("ck_messages_role")),
        _parent("messages", "conversation_id", "conversations"),
        *_keys("messages"),
    )
    op.create_index(
        "ix_messages_conversation_id_created_at", "messages", ["conversation_id", "created_at"]
    )
    for table, condition in POLICIES.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_app_1 ON {table} FOR ALL TO nexus_app "
            f"USING ({condition}) WITH CHECK ({condition})"
        )
        op.execute(f"GRANT {GRANTS[table]} ON {table} TO nexus_app")


def downgrade() -> None:
    for table in ("messages", "conversations", "document_chunks", "documents"):
        op.drop_table(table)
