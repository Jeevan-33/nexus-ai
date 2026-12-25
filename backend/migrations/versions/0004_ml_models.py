"""Trained models and their evaluation, under Row-Level Security.

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

ORG = "NULLIF(current_setting('app.current_org_id', true), '')::uuid"


def upgrade() -> None:
    json = postgresql.JSONB()
    op.create_table(
        "ml_models",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("task", sa.String(length=20), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("algorithm", sa.String(length=40), nullable=False),
        sa.Column("data_from", sa.Date(), nullable=False),
        sa.Column("data_to", sa.Date(), nullable=False),
        sa.Column("data_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("metrics", json, nullable=False),
        sa.Column("params", json, nullable=False),
        sa.Column("warnings", json, nullable=False),
        sa.Column("library_versions", json, nullable=False),
        sa.Column("artifact", sa.LargeBinary(), nullable=True),
        sa.Column("artifact_sha256", sa.String(length=64), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "task IN ('sales', 'demand', 'anomaly')", name=op.f("ck_ml_models_task")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_ml_models_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ml_models")),
        sa.UniqueConstraint(
            "organization_id",
            "task",
            "version",
            name=op.f("uq_ml_models_organization_id_task_version"),
        ),
    )
    op.execute("ALTER TABLE ml_models ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE ml_models FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY ml_models_app_1 ON ml_models FOR ALL TO nexus_app "
        f"USING (organization_id = {ORG}) WITH CHECK (organization_id = {ORG})"
    )
    # A record is never changed or removed. Only an old saved model can be emptied
    op.execute("GRANT SELECT, INSERT, UPDATE (artifact) ON ml_models TO nexus_app")


def downgrade() -> None:
    op.drop_table("ml_models")
