"""Analytics and chart data. Any signed-in member may read it."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import DatabaseDep, PrincipalDep
from app.api.v1.prefix import PREFIX
from app.schemas.analytics import (
    CategoryRevenue,
    Interval,
    InventoryItem,
    InventorySummary,
    ProductRevenue,
    RevenueTrend,
    SalesSummary,
    Status,
)
from app.schemas.errors import error_docs
from app.services import analytics
from app.services.analytics import DateRange

router = APIRouter(
    prefix=f"{PREFIX}/analytics", tags=["analytics"], responses=error_docs(401, 403, 422)
)

# Query parameters are named from and to, which are also the words people use
From = Annotated[date | None, Query(alias="from", description="First day, inclusive")]
To = Annotated[date | None, Query(alias="to", description="Last day, inclusive")]
AsOf = Annotated[date | None, Query(description="Stock as it stood on this day")]


@router.get("/summary")
def sales_summary(
    who: PrincipalDep, database: DatabaseDep, start: From = None, end: To = None
) -> SalesSummary:
    return analytics.summary(database, who, DateRange(start, end))


@router.get("/revenue-trend")
def revenue_trend(
    who: PrincipalDep,
    database: DatabaseDep,
    start: From = None,
    end: To = None,
    interval: Interval = "day",
) -> RevenueTrend:
    """Revenue per day, week or month. Periods with no sales appear as zero."""
    return analytics.revenue_trend(database, who, DateRange(start, end), interval)


@router.get("/top-products")
def top_products(
    who: PrincipalDep,
    database: DatabaseDep,
    start: From = None,
    end: To = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
    by: Annotated[str, Query(pattern="^(revenue|units)$")] = "revenue",
) -> list[ProductRevenue]:
    return analytics.top_products(database, who, DateRange(start, end), limit, by)


@router.get("/revenue-by-category")
def revenue_by_category(
    who: PrincipalDep, database: DatabaseDep, start: From = None, end: To = None
) -> list[CategoryRevenue]:
    return analytics.revenue_by_category(database, who, DateRange(start, end))


@router.get("/inventory/summary")
def inventory_summary(
    who: PrincipalDep, database: DatabaseDep, as_of: AsOf = None
) -> InventorySummary:
    return analytics.inventory_summary(database, who, as_of)


@router.get("/inventory/items")
def inventory_items(
    who: PrincipalDep,
    database: DatabaseDep,
    as_of: AsOf = None,
    status: Status | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> list[InventoryItem]:
    """Stock for each product, most urgent first, with days of cover from recent sales."""
    return analytics.inventory_items(database, who, as_of, status, limit, offset)
