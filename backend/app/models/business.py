"""Tenant business data. Every table here carries organization_id and is under RLS."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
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


class Product(IdMixin, CreatedMixin, Base):
    """Created from uploads. The SKU is how an upload row finds its product."""

    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "sku"),
        ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            ondelete="RESTRICT",
        ),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    supplier_id: Mapped[UUID | None]
    sku: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(100))


class Dataset(IdMixin, CreatedMixin, Base):
    """One uploaded file: what it was, how it went, and the counts. The file itself is not kept."""

    __tablename__ = "datasets"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("kind IN ('sales', 'inventory')", name="kind"),
        CheckConstraint("file_format IN ('csv', 'xlsx')", name="file_format"),
        CheckConstraint("status IN ('processing', 'completed', 'rejected')", name="status"),
        CheckConstraint(
            "rows_total >= 0 AND rows_imported >= 0 AND rows_duplicate >= 0", name="counts"
        ),
        # The same bytes cannot be imported twice. A rejected file may be sent again
        Index(
            "uq_datasets_organization_id_checksum_active",
            "organization_id",
            "checksum",
            unique=True,
            postgresql_where=text("status <> 'rejected'"),
        ),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    # No foreign key: the record outlives the user
    uploaded_by: Mapped[UUID]
    kind: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))
    # For display only. It is never used as a path or in a query
    file_name: Mapped[str] = mapped_column(String(255))
    file_format: Mapped[str] = mapped_column(String(10))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    checksum: Mapped[str] = mapped_column(String(64))
    rows_total: Mapped[int] = mapped_column(default=0)
    rows_imported: Mapped[int] = mapped_column(default=0)
    rows_duplicate: Mapped[int] = mapped_column(default=0)
    date_from: Mapped[date | None]
    date_to: Mapped[date | None]
    completed_at: Mapped[datetime | None]


def tenant_foreign_keys(*targets: str) -> tuple[ForeignKeyConstraint, ...]:
    """Composite keys: the target row must belong to the same organization.

    Rows go with their dataset. A product that still has rows cannot be deleted.
    """
    return tuple(
        ForeignKeyConstraint(
            ["organization_id", f"{target}_id"],
            [f"{target}s.organization_id", f"{target}s.id"],
            ondelete="CASCADE" if target == "dataset" else None,
        )
        for target in targets
    )


class SalesRecord(IdMixin, Base):
    __tablename__ = "sales_records"
    __table_args__ = (
        *tenant_foreign_keys("dataset", "product"),
        CheckConstraint("quantity <> 0", name="quantity"),  # Negative: a return
        CheckConstraint("unit_price >= 0", name="unit_price"),
        CheckConstraint("total_amount * quantity >= 0", name="total_amount"),
        Index("ix_sales_records_organization_id_sold_on", "organization_id", "sold_on"),
        Index(
            "ix_sales_records_organization_id_product_id_sold_on",
            "organization_id",
            "product_id",
            "sold_on",
        ),
        Index("ix_sales_records_dataset_id", "dataset_id"),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    dataset_id: Mapped[UUID]
    product_id: Mapped[UUID]
    sold_on: Mapped[date]
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    order_ref: Mapped[str | None] = mapped_column(String(64))


class InventorySnapshot(IdMixin, Base):
    """Stock on hand for one product on one day."""

    __tablename__ = "inventory_snapshots"
    __table_args__ = (
        *tenant_foreign_keys("dataset", "product"),
        UniqueConstraint("dataset_id", "product_id", "as_of"),
        CheckConstraint("quantity_on_hand >= 0", name="quantity_on_hand"),
        CheckConstraint("unit_cost IS NULL OR unit_cost >= 0", name="unit_cost"),
        CheckConstraint("reorder_level IS NULL OR reorder_level >= 0", name="reorder_level"),
        Index(
            "ix_inventory_snapshots_organization_id_product_id_as_of",
            "organization_id",
            "product_id",
            "as_of",
        ),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    dataset_id: Mapped[UUID]
    product_id: Mapped[UUID]
    as_of: Mapped[date]
    quantity_on_hand: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    reorder_level: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))


class IngestionError(IdMixin, Base):
    """What was wrong with a rejected file. Never the cell's value, which may be private."""

    __tablename__ = "ingestion_errors"
    __table_args__ = (
        *tenant_foreign_keys("dataset"),
        Index("ix_ingestion_errors_dataset_id", "dataset_id"),
    )

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    dataset_id: Mapped[UUID]
    # Empty when the problem is with the whole file
    row_number: Mapped[int | None]
    column_name: Mapped[str | None] = mapped_column(String(40))
    message: Mapped[str] = mapped_column(String(200))
