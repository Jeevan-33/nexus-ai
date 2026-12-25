"""Shapes of the machine learning APIs. Predictions are estimates, so they are plain numbers."""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.schemas.common import RequestModel

Task = Literal["sales", "demand", "anomaly"]
RiskLevel = Literal["high", "medium", "low"]


class TrainRequest(RequestModel):
    task: Task


class ModelSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    task: Task
    version: int
    algorithm: str
    created_at: datetime
    data_from: date
    data_to: date
    warnings: list[str]


class ModelDetail(ModelSummary):
    """The whole experiment: every method compared, its scores and the periods used."""

    metrics: dict
    library_versions: dict[str, str]


class UsedModel(BaseModel):
    """Which model gave an answer, and how far to trust it."""

    version: int
    algorithm: str
    trained_at: datetime
    data_to: date
    # True: sales were added or removed since training. Training again is advised
    data_changed: bool
    warnings: list[str]


class ForecastModel(UsedModel):
    # Errors on the newest days, which the model had not seen when it was chosen
    test: dict
    baseline: str
    baseline_test: dict


class ForecastPoint(BaseModel):
    date: date
    value: float


class SalesForecast(BaseModel):
    model: ForecastModel
    currency: str = "INR"
    history_to: date
    typical_daily_error: float | None
    total: float
    points: list[ForecastPoint]
    warnings: list[str]


class ProductForecast(BaseModel):
    sku: str
    typical_daily_error: float | None
    total_units: float
    points: list[ForecastPoint]


class DemandForecast(BaseModel):
    model: ForecastModel
    history_to: date
    products_available: int
    products: list[ProductForecast]
    warnings: list[str]


class InventoryRisk(BaseModel):
    sku: str
    name: str
    level: RiskLevel
    quantity_on_hand: float
    stock_as_of: date
    lead_time_days: int
    demand_over_lead_time: float
    safety_stock: float
    stockout_probability: float
    days_until_stockout: int | None
    suggested_order: int


class InventoryRiskReport(BaseModel):
    model: ForecastModel
    history_to: date
    # Share of backtest cases where forecast plus safety stock covered one week of demand
    measured_coverage: float | None
    products_assessed: int
    not_assessed: list[str]
    items: list[InventoryRisk]
    warnings: list[str]


class Anomaly(BaseModel):
    date: date
    series: Literal["revenue", "units"]
    sku: str | None
    direction: Literal["high", "low"]
    actual: float
    expected: float
    score: float


class AnomalyReport(BaseModel):
    model: UsedModel
    date_from: date
    date_to: date
    total_found: int
    items: list[Anomaly]
