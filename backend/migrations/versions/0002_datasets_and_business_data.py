"""Products, datasets, sales, inventory and ingestion errors, with Row-Level Security.

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

# The organization of the current transaction. Unset means NULL: no rows match
ORG = "NULLIF(current_setting('app.current_org_id', true), '')::uuid"
TABLES = ("products", "datasets", "sales_records", "inventory_snapshots", "ingestion_errors")
# No DELETE and no TRUNCATE: imported data is only added. UPDATE is limited to the columns
# that change while a file is processed
GRANTS = {
    "products": "SELECT, INSERT",
    "datasets": (
        "SELECT, INSERT, UPDATE (status, rows_total, rows_imported, rows_duplicate, "
        "date_from, date_to, completed_at)"
    ),
    "sales_records": "SELECT, INSERT",
    "inventory_snapshots": "SELECT, INSERT",
    "ingestion_errors": "SELECT, INSERT",
}


def create_tables() -> None:
    op.create_table(
        "datasets",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("uploaded_by", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("file_format", sa.String(length=10), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("checksum", sa.String(length=64), nullable=False),
        sa.Column("rows_total", sa.Integer(), nullable=False),
        sa.Column("rows_imported", sa.Integer(), nullable=False),
        sa.Column("rows_duplicate", sa.Integer(), nullable=False),
        sa.Column("date_from", sa.Date(), nullable=True),
        sa.Column("date_to", sa.Date(), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("file_format IN ('csv', 'xlsx')", name=op.f("ck_datasets_file_format")),
        sa.CheckConstraint("kind IN ('sales', 'inventory')", name=op.f("ck_datasets_kind")),
        sa.CheckConstraint(
            "status IN ('processing', 'completed', 'rejected')", name=op.f("ck_datasets_status")
        ),
        sa.CheckConstraint(
            "rows_total >= 0 AND rows_imported >= 0 AND rows_duplicate >= 0",
            name=op.f("ck_datasets_counts"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_datasets_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_datasets")),
        sa.UniqueConstraint("organization_id", "id", name=op.f("uq_datasets_organization_id_id")),
    )
    op.create_index(
        "uq_datasets_organization_id_checksum_active",
        "datasets",
        ["organization_id", "checksum"],
        unique=True,
        postgresql_where=sa.text("status <> 'rejected'"),
    )
    op.create_table(
        "ingestion_errors",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("row_number", sa.Integer(), nullable=True),
        sa.Column("column_name", sa.String(length=40), nullable=True),
        sa.Column("message", sa.String(length=200), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "dataset_id"],
            ["datasets.organization_id", "datasets.id"],
            name=op.f("fk_ingestion_errors_organization_id_dataset_id_datasets"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_ingestion_errors_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ingestion_errors")),
    )
    op.create_index(
        "ix_ingestion_errors_dataset_id", "ingestion_errors", ["dataset_id"], unique=False
    )
    op.create_table(
        "products",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=True),
        sa.Column("sku", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("category", sa.String(length=100), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name=op.f("fk_products_organization_id_supplier_id_suppliers"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_products_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_products")),
        sa.UniqueConstraint("organization_id", "id", name=op.f("uq_products_organization_id_id")),
        sa.UniqueConstraint("organization_id", "sku", name=op.f("uq_products_organization_id_sku")),
    )
    op.create_table(
        "inventory_snapshots",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("quantity_on_hand", sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column("unit_cost", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("reorder_level", sa.Numeric(precision=12, scale=3), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "quantity_on_hand >= 0", name=op.f("ck_inventory_snapshots_quantity_on_hand")
        ),
        sa.CheckConstraint(
            "reorder_level IS NULL OR reorder_level >= 0",
            name=op.f("ck_inventory_snapshots_reorder_level"),
        ),
        sa.CheckConstraint(
            "unit_cost IS NULL OR unit_cost >= 0", name=op.f("ck_inventory_snapshots_unit_cost")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "dataset_id"],
            ["datasets.organization_id", "datasets.id"],
            name=op.f("fk_inventory_snapshots_organization_id_dataset_id_datasets"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "product_id"],
            ["products.organization_id", "products.id"],
            name=op.f("fk_inventory_snapshots_organization_id_product_id_products"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_inventory_snapshots_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inventory_snapshots")),
        sa.UniqueConstraint(
            "dataset_id",
            "product_id",
            "as_of",
            name=op.f("uq_inventory_snapshots_dataset_id_product_id_as_of"),
        ),
    )
    op.create_index(
        "ix_inventory_snapshots_organization_id_product_id_as_of",
        "inventory_snapshots",
        ["organization_id", "product_id", "as_of"],
        unique=False,
    )
    op.create_table(
        "sales_records",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("sold_on", sa.Date(), nullable=False),
        sa.Column("quantity", sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column("unit_price", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("total_amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("order_ref", sa.String(length=64), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_sales_records_quantity")),
        sa.CheckConstraint("total_amount >= 0", name=op.f("ck_sales_records_total_amount")),
        sa.CheckConstraint("unit_price >= 0", name=op.f("ck_sales_records_unit_price")),
        sa.ForeignKeyConstraint(
            ["organization_id", "dataset_id"],
            ["datasets.organization_id", "datasets.id"],
            name=op.f("fk_sales_records_organization_id_dataset_id_datasets"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "product_id"],
            ["products.organization_id", "products.id"],
            name=op.f("fk_sales_records_organization_id_product_id_products"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_sales_records_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sales_records")),
    )
    op.create_index("ix_sales_records_dataset_id", "sales_records", ["dataset_id"], unique=False)
    op.create_index(
        "ix_sales_records_organization_id_product_id_sold_on",
        "sales_records",
        ["organization_id", "product_id", "sold_on"],
        unique=False,
    )
    op.create_index(
        "ix_sales_records_organization_id_sold_on",
        "sales_records",
        ["organization_id", "sold_on"],
        unique=False,
    )


def drop_tables() -> None:
    op.drop_index("ix_sales_records_organization_id_sold_on", table_name="sales_records")
    op.drop_index("ix_sales_records_organization_id_product_id_sold_on", table_name="sales_records")
    op.drop_index("ix_sales_records_dataset_id", table_name="sales_records")
    op.drop_table("sales_records")
    op.drop_index(
        "ix_inventory_snapshots_organization_id_product_id_as_of", table_name="inventory_snapshots"
    )
    op.drop_table("inventory_snapshots")
    op.drop_table("products")
    op.drop_index("ix_ingestion_errors_dataset_id", table_name="ingestion_errors")
    op.drop_table("ingestion_errors")
    op.drop_index(
        "uq_datasets_organization_id_checksum_active",
        table_name="datasets",
        postgresql_where=sa.text("status <> 'rejected'"),
    )
    op.drop_table("datasets")


def add_row_level_security() -> None:
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_app_1 ON {table} FOR ALL TO nexus_app "
            f"USING (organization_id = {ORG}) WITH CHECK (organization_id = {ORG})"
        )


def add_grants() -> None:
    for table, rights in GRANTS.items():
        op.execute(f"GRANT {rights} ON {table} TO nexus_app")


def upgrade() -> None:
    create_tables()
    add_row_level_security()
    add_grants()


def downgrade() -> None:
    # Dropping a table also drops its policies and grants
    drop_tables()
