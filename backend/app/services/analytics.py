"""Business analytics: SQL aggregates over one organization's imported rows.

Every query filters on organization_id as well as relying on Row-Level Security.
Money is summed by the database as NUMERIC, so totals are exact.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from sqlalchemy import Date, DateTime, Select, and_, case, cast, desc, func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.core.exceptions import InvalidInputError
from app.db.database import Database
from app.models import Dataset, InventorySnapshot, Product, SalesRecord
from app.schemas.analytics import (
    CategoryRevenue,
    InventoryItem,
    InventorySummary,
    ProductRevenue,
    RevenueTrend,
    SalesSummary,
    Status,
    TrendPoint,
)
from app.security.principal import Principal, Role
from app.services.authorization import require

CENT = Decimal("0.01")
ZERO = Decimal(0)
SALES_WINDOW_DAYS = 30
MAX_DAILY_POINTS = 732  # Two years. Longer ranges should use weeks or months
# Imports hold nothing before 2000. Dates far outside also overflow date arithmetic
EARLIEST, LATEST = date(2000, 1, 1), date(2100, 12, 31)


@dataclass(frozen=True)
class DateRange:
    """Both ends are inclusive. An end left empty is not limited."""

    date_from: date | None = None
    date_to: date | None = None

    def __post_init__(self) -> None:
        for name, value in (("from", self.date_from), ("to", self.date_to)):
            if value and not EARLIEST <= value <= LATEST:
                raise InvalidInputError(
                    "That date is out of range.",
                    [{"field": name, "message": "must be between 2000 and 2100"}],
                )
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise InvalidInputError(
                "The start date is after the end date.",
                [{"field": "from", "message": "must not be after 'to'"}],
            )


def _sales_where(organization_id: UUID, period: DateRange) -> list:
    conditions = [SalesRecord.organization_id == organization_id]
    if period.date_from:
        conditions.append(SalesRecord.sold_on >= period.date_from)
    if period.date_to:
        conditions.append(SalesRecord.sold_on <= period.date_to)
    return conditions


def _money(value: Decimal | None) -> Decimal:
    return (value or ZERO).quantize(CENT, ROUND_HALF_UP)


def _percent(part: Decimal, whole: Decimal) -> Decimal:
    return (part * 100 / whole).quantize(Decimal("0.1"), ROUND_HALF_UP) if whole else ZERO


def _revenue(session: Session, organization_id: UUID, period: DateRange) -> Decimal:
    value = session.scalar(
        select(func.coalesce(func.sum(SalesRecord.total_amount), 0)).where(
            *_sales_where(organization_id, period)
        )
    )
    return Decimal(value or 0)


def summary(database: Database, who: Principal, period: DateRange) -> SalesSummary:
    require(database, who, Role.VIEWER)
    with database.tenant(who.organization_id) as session:
        returned = SalesRecord.quantity < 0
        sold = SalesRecord.quantity > 0
        row = session.execute(
            select(
                func.coalesce(func.sum(SalesRecord.total_amount), 0),
                func.coalesce(func.sum(SalesRecord.quantity), 0),
                func.count(),
                func.count(func.distinct(SalesRecord.order_ref)).filter(sold),
                func.count(func.distinct(SalesRecord.product_id)).filter(sold),
                func.min(SalesRecord.sold_on),
                func.max(SalesRecord.sold_on),
                func.coalesce(-func.sum(SalesRecord.total_amount).filter(returned), 0),
                func.coalesce(-func.sum(SalesRecord.quantity).filter(returned), 0),
            ).where(*_sales_where(who.organization_id, period))
        ).one()
        revenue, units, lines, orders, products, first, last, returned_value, units_returned = row
        revenue = Decimal(revenue)

        start, end = period.date_from or first, period.date_to or last
        days = (end - start).days + 1 if start and end else 0
        average = revenue / days if days else ZERO

        previous = change = None
        if period.date_from and period.date_to:
            before_end = period.date_from - timedelta(days=1)
            before = DateRange(before_end - timedelta(days=days - 1), before_end)
            previous = _money(_revenue(session, who.organization_id, before))
            # A percentage of nothing, or of a net loss, would mislead
            change = _percent(revenue - previous, previous) if previous > 0 else None

    return SalesSummary(
        date_from=period.date_from,
        date_to=period.date_to,
        revenue=_money(revenue),
        units=Decimal(units),
        lines=lines,
        orders=orders,
        products_sold=products,
        returned_value=_money(Decimal(returned_value)),
        units_returned=Decimal(units_returned),
        average_daily_revenue=_money(average),
        previous_revenue=previous,
        revenue_change_pct=change,
    )


def _bucket_start(day: date, interval: str) -> date:
    if interval == "week":
        return day - timedelta(days=day.weekday())
    if interval == "month":
        return day.replace(day=1)
    return day


def _next_bucket(day: date, interval: str) -> date:
    if interval == "week":
        return day + timedelta(days=7)
    if interval == "month":
        return (day.replace(day=28) + timedelta(days=4)).replace(day=1)
    return day + timedelta(days=1)


def revenue_trend(
    database: Database, who: Principal, period: DateRange, interval: str
) -> RevenueTrend:
    require(database, who, Role.VIEWER)
    if interval == "day" and period.date_from and period.date_to:
        if (period.date_to - period.date_from).days + 1 > MAX_DAILY_POINTS:
            raise InvalidInputError(
                "Too many days for a daily chart. Use weeks or months.",
                [{"field": "interval", "message": "use 'week' or 'month' for this range"}],
            )
    # date_trunc on a plain timestamp: no time zone can move a sale to another day
    bucket = cast(func.date_trunc(interval, cast(SalesRecord.sold_on, DateTime)), Date)
    with database.tenant(who.organization_id) as session:
        rows = session.execute(
            select(
                bucket.label("period"),
                func.sum(SalesRecord.total_amount),
                func.sum(SalesRecord.quantity),
                func.count(),
            )
            .where(*_sales_where(who.organization_id, period))
            .group_by(bucket)
            .order_by(bucket)
        ).all()

    found = {row[0]: row for row in rows}
    if not found and not (period.date_from and period.date_to):
        return RevenueTrend(interval=interval, points=[])
    start = period.date_from or min(found)
    end = period.date_to or max(found)
    if interval == "day" and (end - start).days + 1 > MAX_DAILY_POINTS:
        raise InvalidInputError(
            "Too many days for a daily chart. Use weeks or months.",
            [{"field": "interval", "message": "use 'week' or 'month' for this range"}],
        )

    # Every period in the range appears, with zero where nothing was sold, so charts have no gaps
    points, current = [], _bucket_start(start, interval)
    while current <= end:
        _, revenue, units, lines = found.get(current, (current, 0, 0, 0))
        points.append(
            TrendPoint(
                period=current, revenue=_money(Decimal(revenue)), units=Decimal(units), lines=lines
            )
        )
        current = _next_bucket(current, interval)
    return RevenueTrend(interval=interval, points=points)


def _grouped_revenue(
    session: Session, organization_id: UUID, period: DateRange, *group: object
) -> Select:
    return (
        select(
            *group,
            func.sum(SalesRecord.total_amount).label("revenue"),
            func.sum(SalesRecord.quantity).label("units"),
        )
        .join(
            Product,
            and_(
                Product.id == SalesRecord.product_id,
                Product.organization_id == SalesRecord.organization_id,
            ),
        )
        .where(*_sales_where(organization_id, period))
        .group_by(*group)
    )


def top_products(
    database: Database, who: Principal, period: DateRange, limit: int, by: str
) -> list[ProductRevenue]:
    require(database, who, Role.VIEWER)
    with database.tenant(who.organization_id) as session:
        total = _revenue(session, who.organization_id, period)
        query = _grouped_revenue(
            session, who.organization_id, period, Product.sku, Product.name, Product.category
        )
        order = desc("units" if by == "units" else "revenue")
        rows = session.execute(query.order_by(order, Product.sku).limit(limit)).all()
    return [
        ProductRevenue(
            sku=sku,
            name=name,
            category=category,
            revenue=_money(Decimal(revenue)),
            units=Decimal(units),
            share_pct=_percent(Decimal(revenue), total),
        )
        for sku, name, category, revenue, units in rows
    ]


def revenue_by_category(
    database: Database, who: Principal, period: DateRange
) -> list[CategoryRevenue]:
    require(database, who, Role.VIEWER)
    with database.tenant(who.organization_id) as session:
        total = _revenue(session, who.organization_id, period)
        query = _grouped_revenue(session, who.organization_id, period, Product.category)
        rows = session.execute(query.order_by(desc("revenue"), Product.category)).all()
    return [
        CategoryRevenue(
            category=category,
            revenue=_money(Decimal(revenue)),
            units=Decimal(units),
            share_pct=_percent(Decimal(revenue), total),
        )
        for category, revenue, units in rows
    ]


def latest_stock(organization_id: UUID, as_of: date | None) -> Select:
    """The newest stock figure for each product, optionally as it stood on a past day."""
    conditions = [InventorySnapshot.organization_id == organization_id]
    if as_of:
        conditions.append(InventorySnapshot.as_of <= as_of)
    latest = (
        select(
            InventorySnapshot.product_id,
            InventorySnapshot.as_of,
            InventorySnapshot.quantity_on_hand,
            InventorySnapshot.unit_cost,
            InventorySnapshot.reorder_level,
        )
        .join(
            Dataset,
            and_(
                Dataset.id == InventorySnapshot.dataset_id,
                Dataset.organization_id == InventorySnapshot.organization_id,
            ),
        )
        .where(*conditions)
        # Newest day first. If two files cover one day, the later upload wins
        .ext(distinct_on(InventorySnapshot.product_id))
        .order_by(
            InventorySnapshot.product_id, InventorySnapshot.as_of.desc(), Dataset.created_at.desc()
        )
        .cte("latest")
    )
    sold = (
        # Returns can outweigh sales in the window. Demand is never below zero
        select(func.greatest(func.coalesce(func.sum(SalesRecord.quantity), 0), 0))
        .where(
            SalesRecord.organization_id == organization_id,
            SalesRecord.product_id == latest.c.product_id,
            SalesRecord.sold_on > latest.c.as_of - SALES_WINDOW_DAYS,
            SalesRecord.sold_on <= latest.c.as_of,
        )
        .correlate(latest)
        .scalar_subquery()
    )
    status = case(
        (latest.c.quantity_on_hand == 0, "out_of_stock"),
        (
            and_(
                latest.c.reorder_level.is_not(None),
                latest.c.quantity_on_hand <= latest.c.reorder_level,
            ),
            "low_stock",
        ),
        else_="in_stock",
    )
    return (
        select(
            Product.sku,
            Product.name,
            Product.category,
            latest.c.as_of,
            latest.c.quantity_on_hand,
            latest.c.reorder_level,
            latest.c.unit_cost,
            (latest.c.quantity_on_hand * latest.c.unit_cost).label("stock_value"),
            status.label("status"),
            sold.label("sold_in_window"),
        )
        .select_from(latest)
        .join(
            Product,
            and_(Product.id == latest.c.product_id, Product.organization_id == organization_id),
        )
    )


def inventory_summary(database: Database, who: Principal, as_of: date | None) -> InventorySummary:
    require(database, who, Role.VIEWER)
    stock = latest_stock(who.organization_id, as_of).subquery()
    with database.tenant(who.organization_id) as session:
        row = session.execute(
            select(
                func.count(),
                func.max(stock.c.as_of),
                func.coalesce(func.sum(stock.c.quantity_on_hand), 0),
                func.coalesce(func.sum(stock.c.stock_value), 0),
                func.count().filter(stock.c.unit_cost.is_(None)),
                func.count().filter(stock.c.status == "out_of_stock"),
                func.count().filter(stock.c.status == "low_stock"),
                func.count().filter(stock.c.status == "in_stock"),
            ).select_from(stock)
        ).one()
    tracked, newest, units, value, no_cost, out, low, ok = row
    return InventorySummary(
        as_of=newest,
        products_tracked=tracked,
        units_on_hand=Decimal(units),
        stock_value=_money(Decimal(value)),
        products_without_cost=no_cost,
        out_of_stock=out,
        low_stock=low,
        in_stock=ok,
    )


def inventory_items(
    database: Database,
    who: Principal,
    as_of: date | None,
    status: Status | None,
    limit: int,
    offset: int,
) -> list[InventoryItem]:
    require(database, who, Role.VIEWER)
    stock = latest_stock(who.organization_id, as_of).subquery()
    rank = case((stock.c.status == "out_of_stock", 0), (stock.c.status == "low_stock", 1), else_=2)
    cover = stock.c.quantity_on_hand * SALES_WINDOW_DAYS / func.nullif(stock.c.sold_in_window, 0)
    query = select(stock, cover.label("cover")).select_from(stock)
    if status:
        query = query.where(stock.c.status == status)
    # Most urgent first: out of stock, then low, then the fewest days of cover
    query = query.order_by(rank, cover.asc().nulls_last(), stock.c.sku).limit(limit).offset(offset)
    with database.tenant(who.organization_id) as session:
        rows = session.execute(query).all()

    items = []
    for row in rows:
        sold = Decimal(row.sold_in_window)
        items.append(
            InventoryItem(
                sku=row.sku,
                name=row.name,
                category=row.category,
                as_of=row.as_of,
                quantity_on_hand=row.quantity_on_hand,
                reorder_level=row.reorder_level,
                unit_cost=row.unit_cost,
                stock_value=_money(row.stock_value) if row.stock_value is not None else None,
                status=row.status,
                average_daily_sales=(sold / SALES_WINDOW_DAYS).quantize(
                    Decimal("0.001"), ROUND_HALF_UP
                ),
                days_of_cover=(
                    Decimal(row.cover).quantize(Decimal("0.1"), ROUND_HALF_UP)
                    if row.cover is not None
                    else None
                ),
            )
        )
    return items
