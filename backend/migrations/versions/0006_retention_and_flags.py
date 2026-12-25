"""Conversations expire after 90 days, and documents can be flagged.

Revision ID: 0006
Revises: 0005

Cleaning up crosses organizations and users, which the application role cannot do. Rather
than give it that power, one function without parameters does the deleting. It is owned by
the migrator, whose only policy on conversations covers expired ones, so whoever calls it
can remove nothing else. Messages go with their conversation.
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

EXPIRED = "updated_at < now() - interval '90 days'"
PURGE = f"""
CREATE FUNCTION purge_expired_conversations() RETURNS integer
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
    WITH gone AS (DELETE FROM public.conversations WHERE {EXPIRED} RETURNING 1)
    SELECT count(*)::integer FROM gone
$$
"""  # noqa: S608 - fixed text, no input


def upgrade() -> None:
    op.add_column(
        "documents",
        sa.Column("flagged", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    for command in ("SELECT", "DELETE"):
        op.execute(
            f"CREATE POLICY conversations_expired_{command.lower()} ON conversations "
            f"FOR {command} TO nexus_migrator USING ({EXPIRED})"
        )
    op.execute(PURGE)
    op.execute("REVOKE ALL ON FUNCTION purge_expired_conversations() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION purge_expired_conversations() TO nexus_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION purge_expired_conversations()")
    for command in ("select", "delete"):
        op.execute(f"DROP POLICY conversations_expired_{command} ON conversations")
    op.drop_column("documents", "flagged")
