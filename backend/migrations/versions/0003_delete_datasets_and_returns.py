"""Datasets can be deleted, and sales can be returns.

Revision ID: 0003
Revises: 0002
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

CHILDREN = ("sales_records", "inventory_snapshots")


def product_key(table: str, ondelete: str | None) -> None:
    name = f"fk_{table}_organization_id_product_id_products"
    op.drop_constraint(name, table, type_="foreignkey")
    op.create_foreign_key(
        name,
        table,
        "products",
        ["organization_id", "product_id"],
        ["organization_id", "id"],
        ondelete=ondelete,
    )


def checks(quantity: str, total: str) -> None:
    for name, condition in (("quantity", quantity), ("total_amount", total)):
        constraint = op.f(f"ck_sales_records_{name}")
        op.drop_constraint(constraint, "sales_records", type_="check")
        op.create_check_constraint(constraint, "sales_records", condition)


def upgrade() -> None:
    # A product that still has sales or stock can no longer be removed, taking them with it
    for table in CHILDREN:
        product_key(table, None)
    # Deleting a dataset removes its rows through the foreign keys, so the application needs no
    # right to delete sales or stock rows directly. Row-Level Security limits it to its tenant
    op.execute("GRANT DELETE ON datasets, products TO nexus_app")
    checks("quantity <> 0", "total_amount * quantity >= 0")


def downgrade() -> None:
    # Fails, rather than destroying data, if returns have been imported
    checks("quantity > 0", "total_amount >= 0")
    op.execute("REVOKE DELETE ON datasets, products FROM nexus_app")
    for table in CHILDREN:
        product_key(table, "CASCADE")
