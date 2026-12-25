"""Load: write validated rows to the database, inside the caller's tenant transaction.

The organization comes from the transaction (Row-Level Security) and from the argument,
never from the file. All writes belong to one transaction, so a rejected file leaves nothing.
"""

from datetime import date
from uuid import UUID

from sqlalchemy import insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models import InventorySnapshot, Product, SalesRecord

BATCH = 5000


class Loader:
    def __init__(self, session: Session, organization_id: UUID, dataset_id: UUID, kind: str):
        self.session = session
        self.organization_id = organization_id
        self.dataset_id = dataset_id
        self.kind = kind
        self.product_ids: dict[str, UUID] = {}
        self.first: date | None = None
        self.last: date | None = None
        self.imported = 0

    def _products(self, records: list[dict]) -> None:
        """Make sure every SKU has a product. An existing product keeps its name and category."""
        new = {r["sku"]: r for r in records if r["sku"] not in self.product_ids}
        if not new:
            return
        values = [
            {
                "organization_id": self.organization_id,
                "sku": sku,
                "name": r["product_name"],
                "category": r["category"],
            }
            for sku, r in new.items()
        ]
        for start in range(0, len(values), BATCH):
            statement = pg_insert(Product).values(values[start : start + BATCH])
            self.session.execute(
                statement.on_conflict_do_nothing(index_elements=["organization_id", "sku"])
            )
        rows = self.session.execute(
            select(Product.sku, Product.id).where(
                Product.organization_id == self.organization_id, Product.sku.in_(list(new))
            )
        )
        self.product_ids |= {sku: product_id for sku, product_id in rows}

    def add(self, records: list[dict]) -> None:
        if not records:
            return
        self._products(records)
        model, day = (
            (SalesRecord, "sold_on") if self.kind == "sales" else (InventorySnapshot, "as_of")
        )
        rows = []
        for r in records:
            row = {k: v for k, v in r.items() if k not in ("sku", "product_name", "category")}
            row |= {
                "organization_id": self.organization_id,
                "dataset_id": self.dataset_id,
                "product_id": self.product_ids[r["sku"]],
            }
            rows.append(row)
        for start in range(0, len(rows), BATCH):
            self.session.execute(insert(model), rows[start : start + BATCH])

        days = [r[day] for r in records]
        self.first = min(days + ([self.first] if self.first else []))
        self.last = max(days + ([self.last] if self.last else []))
        self.imported += len(records)
