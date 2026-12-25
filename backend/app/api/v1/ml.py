"""Forecasts, stock-out risk and unusual days. Analysts train, any member may read."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.api.dependencies import DatabaseDep, PrincipalDep, SettingsDep
from app.api.v1.prefix import PREFIX
from app.schemas.errors import error_docs
from app.schemas.ml import (
    AnomalyReport,
    DemandForecast,
    InventoryRiskReport,
    ModelDetail,
    ModelSummary,
    RiskLevel,
    SalesForecast,
    Task,
    TrainRequest,
)
from app.services import ml

router = APIRouter(prefix=f"{PREFIX}/ml", tags=["ml"], responses=error_docs(401, 403, 422))

Horizon = Annotated[int, Query(ge=1, le=28, description="Days ahead")]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=1_000_000)]


@router.post("/models", status_code=201, responses=error_docs(429))
def train_model(
    body: TrainRequest, who: PrincipalDep, database: DatabaseDep, settings: SettingsDep
) -> ModelDetail:
    """Compare the methods on past data, keep the best and save it as a new version."""
    return ModelDetail.model_validate(ml.train(database, settings, who, body.task))


@router.get("/models")
def list_models(
    who: PrincipalDep,
    database: DatabaseDep,
    task: Task | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> list[ModelSummary]:
    models = ml.list_models(database, who, task, limit, offset)
    return [ModelSummary.model_validate(model) for model in models]


@router.get("/models/{model_id}", responses=error_docs(404))
def get_model(model_id: UUID, who: PrincipalDep, database: DatabaseDep) -> ModelDetail:
    return ModelDetail.model_validate(ml.get_model(database, who, model_id))


@router.get("/forecasts/sales", responses=error_docs(404, 409))
def sales_forecast(
    who: PrincipalDep, database: DatabaseDep, horizon: Horizon = 14
) -> SalesForecast:
    """Net revenue per day after the last day of sales."""
    return ml.forecast_sales(database, who, horizon)


@router.get("/forecasts/demand", responses=error_docs(404, 409))
def demand_forecast(
    who: PrincipalDep,
    database: DatabaseDep,
    horizon: Horizon = 14,
    sku: Annotated[str | None, Query(max_length=64)] = None,
    limit: Limit = 20,
    offset: Offset = 0,
) -> DemandForecast:
    """Units per product per day."""
    return ml.forecast_demand(database, who, horizon, sku, limit, offset)


@router.get("/inventory-risk", responses=error_docs(404, 409))
def inventory_risk(
    who: PrincipalDep,
    database: DatabaseDep,
    lead_time_days: Annotated[
        int | None, Query(ge=1, le=90, description="Unset: the supplier's, else 7")
    ] = None,
    level: RiskLevel | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> InventoryRiskReport:
    """Products most likely to run out first, with a suggested order."""
    return ml.inventory_risk(database, who, lead_time_days, level, limit, offset)


@router.get("/anomalies", responses=error_docs(404, 409))
def anomalies(
    who: PrincipalDep,
    database: DatabaseDep,
    days: Annotated[int, Query(ge=1, le=730)] = 90,
    limit: Limit = 50,
) -> AnomalyReport:
    return ml.anomalies(database, who, days, limit)
