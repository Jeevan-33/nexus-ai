"""Shapes of the analytics and chart APIs.

Money and quantities are Decimal, which JSON carries as strings such as "1234.50", so no
figure is ever rounded by floating point. A chart converts to a number only to draw.
"""

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

Status = Literal["out_of_stock", "low_stock", "in_stock"]
Interval = Literal["day", "week", "month"]


class SalesSummary(BaseModel):
    currency: str = "INR"
    date_from: date | None
    date_to: date | None
    revenue: Decimal
    units: Decimal
    lines: int
    orders: int
    products_sold: int
    # Revenue and units above are already net of these
    returned_value: Decimal
    units_returned: Decimal
    average_daily_revenue: Decimal
    # Only when both ends of the range are given: the same number of days just before it
    previous_revenue: Decimal | None
    revenue_change_pct: Decimal | None


class TrendPoint(BaseModel):
    period: date  # First day of the day, week (Monday) or month
    revenue: Decimal
    units: Decimal
    lines: int


class RevenueTrend(BaseModel):
    interval: Interval
    points: list[TrendPoint]


class ProductRevenue(BaseModel):
    sku: str
    name: str
    category: str
    revenue: Decimal
    units: Decimal
    share_pct: Decimal


class CategoryRevenue(BaseModel):
    category: str
    revenue: Decimal
    units: Decimal
    share_pct: Decimal


class InventorySummary(BaseModel):
    as_of: date | None
    products_tracked: int
    units_on_hand: Decimal
    stock_value: Decimal
    products_without_cost: int
    out_of_stock: int
    low_stock: int
    in_stock: int


class InventoryItem(BaseModel):
    sku: str
    name: str
    category: str
    as_of: date
    quantity_on_hand: Decimal
    reorder_level: Decimal | None
    unit_cost: Decimal | None
    stock_value: Decimal | None
    status: Status
    average_daily_sales: Decimal
    days_of_cover: Decimal | None
