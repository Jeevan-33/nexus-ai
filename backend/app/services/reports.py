"""Exportable reports as CSV or Excel, built from the same queries as the dashboard.

Text that came from an upload (names, SKUs) is neutralized first. A cell that starts with
= + - @ is run as a formula by spreadsheet programs, which would let an uploaded file attack
whoever opens the export (threat T-06).
"""

import csv
import io
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.core.exceptions import InvalidInputError
from app.db.database import Database
from app.security.principal import Principal, Role
from app.services import analytics, audit
from app.services.analytics import DateRange
from app.services.authorization import require

MAX_EXPORT_ROWS = 100_000
FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")

REPORTS = ("sales_by_day", "sales_by_product", "sales_by_category", "inventory_status", "full")
FORMATS = ("csv", "xlsx")


@dataclass
class Table:
    title: str
    columns: list[str]
    rows: list[list]


def safe_cell(value: object) -> object:
    """Numbers and dates pass through. Text that could be read as a formula gets a ' in front."""
    if isinstance(value, str) and value.startswith(FORMULA_STARTS):
        return "'" + value
    return value


def _tables(database: Database, who: Principal, report: str, period: DateRange) -> list[Table]:
    out: list[Table] = []
    if report in ("sales_by_day", "full"):
        # Days with no sales are left out of an export: it lists what happened
        trend = analytics.revenue_trend(database, who, period, "day").points
        out.append(
            Table(
                "Sales by day",
                ["Date", "Revenue (INR)", "Units", "Sales lines"],
                [[p.period, p.revenue, p.units, p.lines] for p in trend if p.lines],
            )
        )
    if report in ("sales_by_product", "full"):
        # One more than the limit, so that too many rows is noticed rather than cut off
        products = analytics.top_products(database, who, period, MAX_EXPORT_ROWS + 1, "revenue")
        out.append(
            Table(
                "Sales by product",
                ["SKU", "Product", "Category", "Revenue (INR)", "Units", "Share of revenue (%)"],
                [[p.sku, p.name, p.category, p.revenue, p.units, p.share_pct] for p in products],
            )
        )
    if report in ("sales_by_category", "full"):
        categories = analytics.revenue_by_category(database, who, period)
        out.append(
            Table(
                "Sales by category",
                ["Category", "Revenue (INR)", "Units", "Share of revenue (%)"],
                [[c.category, c.revenue, c.units, c.share_pct] for c in categories],
            )
        )
    if report in ("inventory_status", "full"):
        # Stock as it stood at the end of the chosen period
        items = _all_inventory(database, who, period.date_to)
        out.append(
            Table(
                "Inventory status",
                [
                    "SKU",
                    "Product",
                    "Category",
                    "As of",
                    "On hand",
                    "Reorder level",
                    "Unit cost (INR)",
                    "Stock value (INR)",
                    "Status",
                    "Average daily sales (30 days)",
                    "Days of cover",
                ],
                [
                    [
                        i.sku,
                        i.name,
                        i.category,
                        i.as_of,
                        i.quantity_on_hand,
                        i.reorder_level,
                        i.unit_cost,
                        i.stock_value,
                        i.status,
                        i.average_daily_sales,
                        i.days_of_cover,
                    ]
                    for i in items
                ],
            )  # fmt: skip
        )
    return out


def _all_inventory(database: Database, who: Principal, as_of: date | None) -> list:
    items, offset = [], 0
    while True:
        page = analytics.inventory_items(database, who, as_of, None, 100, offset)
        items += page
        if len(page) < 100:
            return items
        offset += 100
        if len(items) >= MAX_EXPORT_ROWS:
            raise InvalidInputError("Too many rows to export.")


def _cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(safe_cell(value))


def _csv(table: Table) -> Iterator[bytes]:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    for row in [table.columns, *table.rows]:
        writer.writerow([_cell_text(value) for value in row])
        yield buffer.getvalue().encode("utf-8")
        buffer.seek(0)
        buffer.truncate()


def _xlsx(tables: list[Table]) -> bytes:
    from openpyxl import Workbook

    book = Workbook(write_only=True)
    for table in tables:
        sheet = book.create_sheet(table.title[:31])
        sheet.append(table.columns)
        for row in table.rows:
            # Numbers stay numbers, so the sheet can be summed. Text is neutralized
            sheet.append([safe_cell(value) for value in row])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


@dataclass
class Export:
    filename: str
    media_type: str
    body: Iterator[bytes] | bytes


def export(
    database: Database, who: Principal, report: str, file_format: str, period: DateRange
) -> Export:
    require(database, who, Role.ANALYST)
    if report == "full" and file_format != "xlsx":
        raise InvalidInputError(
            "The full report has several tables. Choose Excel, or pick one table for CSV.",
            [{"field": "format", "message": "use xlsx for the full report"}],
        )
    tables = _tables(database, who, report, period)
    if any(len(t.rows) > MAX_EXPORT_ROWS for t in tables):
        raise InvalidInputError("Too many rows to export. Narrow the date range.")

    with database.tenant(who.organization_id) as session:
        audit.record(
            session,
            "report.exported",
            organization_id=who.organization_id,
            actor_user_id=who.user_id,
            session_id=who.session_id,
            caller=who.caller,
            target_type="report",
            details={"report": report, "format": file_format},
        )

    stamp = f"{period.date_from or 'start'}_{period.date_to or 'latest'}"
    name = f"nexus-{report.replace('_', '-')}-{stamp}.{file_format}"
    if file_format == "csv":
        return Export(name, "text/csv; charset=utf-8", _csv(tables[0]))
    xlsx_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Export(name, xlsx_type, _xlsx(tables))
