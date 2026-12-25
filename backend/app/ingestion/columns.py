"""The columns an upload may have. This list is the only source of column names.

An uploaded header is never used as a name in code, SQL or a message. It is normalized,
looked up here, and either becomes one of these fixed names or is ignored.
"""

import re
from dataclasses import dataclass

MAX_HEADER_LENGTH = 60


@dataclass(frozen=True)
class Column:
    name: str
    aliases: frozenset[str]
    required: bool = False


def column(name: str, *aliases: str, required: bool = False) -> Column:
    return Column(name, frozenset((name, *aliases)), required)


SALES = (
    column(
        "sold_on", "date", "order_date", "sale_date", "sales_date", "invoice_date",
        "transaction_date", required=True,
    ),
    column("sku", "product_code", "item_code", "product_id", "item_sku", "code", required=True),
    column("quantity", "qty", "units", "units_sold", "quantity_sold", required=True),
    column("unit_price", "price", "selling_price", "rate", "price_per_unit", required=True),
    column("total_amount", "total", "amount", "revenue", "line_total", "sales_amount"),
    column("product_name", "name", "product", "item", "item_name", "description"),
    column("category", "product_category", "department"),
    column("order_ref", "order_id", "order_no", "order_number", "invoice_no", "bill_no"),
)  # fmt: skip

INVENTORY = (
    column("as_of", "date", "snapshot_date", "stock_date", "as_of_date", required=True),
    column("sku", "product_code", "item_code", "product_id", "item_sku", "code", required=True),
    column(
        "quantity_on_hand", "stock", "qty_on_hand", "on_hand", "closing_stock",
        "stock_quantity", "quantity", required=True,
    ),
    column("product_name", "name", "product", "item", "item_name", "description"),
    column("category", "product_category", "department"),
    column("unit_cost", "cost", "cost_price", "cost_per_unit"),
    column("reorder_level", "reorder_point", "min_stock", "minimum_stock"),
)  # fmt: skip

KINDS = {"sales": SALES, "inventory": INVENTORY}


def normalize_header(raw: str) -> str:
    """'Unit Price (INR)' -> 'unit_price'. Only lowercase letters, digits and underscores."""
    # A note in brackets, such as a unit, is not part of the name
    text = re.sub(r"\([^)]*\)", " ", raw.strip().lower()[:MAX_HEADER_LENGTH])
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_")


class HeaderProblem(Exception):
    """The header row cannot be used. The message is safe to show: it holds no uploaded text."""


def map_headers(headers: list[str], kind: str) -> dict[int, str]:
    """Position in the file -> fixed column name, for the columns we recognise."""
    wanted = KINDS[kind]
    by_alias = {alias: item for item in wanted for alias in item.aliases}
    found: dict[str, int] = {}
    for position, header in enumerate(headers):
        item = by_alias.get(normalize_header(header))
        if item is None:
            continue  # An unknown column is ignored, never stored
        if item.name in found:
            raise HeaderProblem(f"Two columns both look like '{item.name}'. Keep only one.")
        found[item.name] = position

    if missing := [item.name for item in wanted if item.required and item.name not in found]:
        raise HeaderProblem(
            "Required columns are missing: " + ", ".join(missing) + ". "
            "Accepted names for each are listed in the upload guide."
        )
    return {position: name for name, position in found.items()}
