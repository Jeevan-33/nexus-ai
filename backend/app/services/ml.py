"""Training models on one organization's sales, and answering from the saved ones.

Analysts and admins train, everyone can read. Nothing is predicted without a trained model,
and every answer says which model gave it.
"""

from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

import numpy as np
import pandas as pd
from sqlalchemy import case, func, select, text, update
from sqlalchemy.orm import Session, undefer

from app.core.config import Settings
from app.core.exceptions import (
    ConflictError,
    InsufficientDataError,
    NotFoundError,
    RateLimitedError,
)
from app.db.database import Database
from app.ml import anomaly, data, forecasting, persistence, risk
from app.models import MlModel, Product, SalesRecord, Supplier
from app.models.base import now
from app.security.principal import Principal, Role
from app.services import analytics, audit
from app.services.authorization import require

MAX_PRODUCTS = 500  # Training runs inside the request, so its size is bounded
MIN_PRODUCT_DAYS = 28
KEPT_ARTIFACTS = 5  # Per task. Older runs keep their record but not the saved model
DEFAULT_LEAD_TIME_DAYS = 7
MAX_LEAD_TIME_DAYS = 90
STALE_STOCK_DAYS = 7
SKU_PREFIX = "sku:"
NOT_TRAINED = "No model has been trained for this yet. An analyst or admin can train one."
BUSY = "Another model is being trained. Try again shortly."


@dataclass
class Sales:
    revenue: pd.DataFrame
    units: pd.DataFrame
    warnings: list[str]

    def panel(self, task: str) -> pd.DataFrame:
        if task == "sales":
            return self.revenue
        if task == "demand":
            return self.units
        return pd.concat([self.revenue, self.units.add_prefix(SKU_PREFIX)], axis=1)


def _load_sales(session: Session, organization_id: UUID) -> Sales:
    sold = func.sum(case((SalesRecord.quantity > 0, SalesRecord.quantity), else_=0))
    rows = session.execute(
        select(SalesRecord.sold_on, Product.sku, sold, func.sum(SalesRecord.total_amount))
        .join(Product, Product.id == SalesRecord.product_id)
        .where(
            SalesRecord.organization_id == organization_id,
            Product.organization_id == organization_id,
        )
        .group_by(SalesRecord.sold_on, Product.sku)
        .order_by(SalesRecord.sold_on, Product.sku)
    ).all()
    frame = pd.DataFrame(rows, columns=data.COLUMNS)
    frame = frame.astype({"units": float, "revenue": float})
    return Sales(*data.panels(frame))


# ---- training -------------------------------------------------------------------------------


def _eligible(units: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Products with enough history, the biggest sellers first if there are too many."""
    enough = units.loc[:, units.count() >= MIN_PRODUCT_DAYS]
    warnings = []
    if short := units.shape[1] - enough.shape[1]:
        warnings.append(
            f"{short} products have under {MIN_PRODUCT_DAYS} days of history and are not forecast."
        )
    if enough.shape[1] > MAX_PRODUCTS:
        top = enough.sum().sort_values(ascending=False, kind="stable").head(MAX_PRODUCTS).index
        enough = enough[sorted(top)]
        warnings.append(f"Only the {MAX_PRODUCTS} products that sell most are forecast.")
    if enough.empty:
        raise forecasting.InsufficientData(
            f"No product has {MIN_PRODUCT_DAYS} days of sales history yet."
        )
    return enough, warnings


def _fit(task: str, sales: Sales) -> tuple[str, dict, dict, dict, list[str]]:
    """(algorithm, artifact payload, params, metrics, warnings)."""
    panel = sales.panel(task)
    warnings = list(sales.warnings)
    if task == "anomaly":
        if panel.shape[1] > MAX_PRODUCTS + 1:
            top = sales.units.sum().sort_values(ascending=False, kind="stable")
            kept = [data.REVENUE, *(SKU_PREFIX + sku for sku in top.head(MAX_PRODUCTS).index)]
            panel = panel[kept]
            warnings.append(f"Only the {MAX_PRODUCTS} products that sell most are examined.")
        detector, candidates = anomaly.train(panel)
        payload = {
            "method": detector.method,
            "stats": {name: list(pair) for name, pair in detector.stats.items()},
            "estimator": detector.estimator,
        }
        metrics = {
            "candidates": candidates,
            "evaluation": "Spikes and drops planted in a copy of the data. "
            "Precision is a lower bound.",
        }
        return detector.method, payload, {}, metrics, warnings

    if task == "demand":
        panel, excluded = _eligible(panel)
        warnings += excluded
    result = forecasting.train(panel)
    model = result.forecaster
    payload = {"name": model.name, "estimator": model.estimator, "scales": model.scales}
    params = {"series": [str(c) for c in panel.columns], "sigma": result.sigma}
    metrics = {
        "candidates": result.candidates,
        "chosen": result.chosen,
        "best_baseline": result.best_baseline,
        "periods": result.periods,
        "coverage_7_days": result.coverage_7_days,
    }
    return model.name, payload, params, metrics, warnings + result.warnings


def train(database: Database, settings: Settings, who: Principal, task: str) -> MlModel:
    require(database, who, Role.ANALYST)
    with database.tenant(who.organization_id) as session:
        recent = session.scalar(
            select(func.count())
            .select_from(MlModel)
            .where(
                MlModel.organization_id == who.organization_id,
                MlModel.created_at >= now() - timedelta(hours=1),
            )
        )
    if (recent or 0) >= settings.trainings_per_hour:
        raise RateLimitedError("Too many training runs. Try again later.", 3600)

    if not database.training_slots.acquire(blocking=False):
        raise RateLimitedError(BUSY, 30)
    try:
        with database.tenant(who.organization_id) as session:
            sales = _load_sales(session, who.organization_id)
        if sales.revenue.empty:
            raise InsufficientDataError("There is no sales data. Upload a sales file first.")
        try:
            algorithm, payload, params, metrics, warnings = _fit(task, sales)
        except forecasting.InsufficientData as problem:
            raise InsufficientDataError(str(problem)) from None
    finally:
        database.training_slots.release()

    artifact, checksum = persistence.dump(payload)
    panel = sales.panel(task)
    model = MlModel(
        organization_id=who.organization_id,
        created_by=who.user_id,
        task=task,
        algorithm=algorithm,
        data_from=panel.index[0].date(),
        data_to=panel.index[-1].date(),
        data_fingerprint=data.fingerprint(panel),
        metrics=metrics,
        params=params,
        warnings=warnings,
        library_versions=persistence.library_versions(),
        artifact=artifact,
        artifact_sha256=checksum,
    )
    with database.tenant(who.organization_id, who.user_id) as session:
        # Two runs finishing together must not take the same version number
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"ml:{who.organization_id}"},
        )
        same = (MlModel.organization_id == who.organization_id, MlModel.task == task)
        model.version = session.scalar(
            select(func.coalesce(func.max(MlModel.version), 0) + 1).where(*same)
        )
        session.add(model)
        session.flush()
        session.execute(
            update(MlModel)
            .where(*same, MlModel.version <= model.version - KEPT_ARTIFACTS)
            .values(artifact=None)
        )
        audit.record(
            session,
            "model.trained",
            organization_id=who.organization_id,
            actor_user_id=who.user_id,
            session_id=who.session_id,
            caller=who.caller,
            target_type="ml_model",
            target_id=model.id,
            details={"task": task},
        )
    return model


def list_models(
    database: Database, who: Principal, task: str | None, limit: int, offset: int
) -> list[MlModel]:
    require(database, who, Role.VIEWER)
    query = select(MlModel).where(MlModel.organization_id == who.organization_id)
    if task:
        query = query.where(MlModel.task == task)
    query = query.order_by(MlModel.created_at.desc(), MlModel.id).limit(limit).offset(offset)
    with database.tenant(who.organization_id) as session:
        return list(session.scalars(query))


def get_model(database: Database, who: Principal, model_id: UUID) -> MlModel:
    require(database, who, Role.VIEWER)
    with database.tenant(who.organization_id) as session:
        model = session.scalar(
            select(MlModel).where(
                MlModel.organization_id == who.organization_id, MlModel.id == model_id
            )
        )
    if model is None:
        raise NotFoundError("Model not found.")
    return model


# ---- prediction -----------------------------------------------------------------------------


@dataclass
class Loaded:
    record: MlModel
    payload: dict
    sales: Sales

    @property
    def panel(self) -> pd.DataFrame:
        return self.sales.panel(self.record.task)

    def used(self) -> dict:
        record = self.record
        return {
            "version": record.version,
            "algorithm": record.algorithm,
            "trained_at": record.created_at,
            "data_to": record.data_to,
            "data_changed": data.fingerprint(self.panel) != record.data_fingerprint,
            "warnings": record.warnings,
        }

    def used_forecast(self) -> dict:
        metrics = self.record.metrics
        return self.used() | {
            "test": metrics["candidates"][metrics["chosen"]]["test"],
            "baseline": metrics["best_baseline"],
            "baseline_test": metrics["candidates"][metrics["best_baseline"]]["test"],
        }

    def forecaster(self) -> forecasting.Forecaster:
        p = self.payload
        return forecasting.Forecaster(p["name"], p["estimator"], p["scales"])


def _load(database: Database, who: Principal, task: str) -> Loaded:
    """The newest model for the task and the sales as they are now."""
    require(database, who, Role.VIEWER)
    with database.tenant(who.organization_id) as session:
        record = session.scalar(
            select(MlModel)
            .options(undefer(MlModel.artifact))
            .where(MlModel.organization_id == who.organization_id, MlModel.task == task)
            .order_by(MlModel.version.desc())
            .limit(1)
        )
        if record is None:
            raise NotFoundError(NOT_TRAINED)
        sales = _load_sales(session, who.organization_id)
    if sales.revenue.empty:
        raise InsufficientDataError("There is no sales data any more.")
    try:
        payload = persistence.load(record.artifact, record.artifact_sha256, record.library_versions)
    except persistence.ModelLoadError as problem:
        raise ConflictError(str(problem)) from None
    return Loaded(record, payload, sales)


def _points(values: pd.Series) -> list[dict]:
    return [{"date": day.date(), "value": round(float(v), 2)} for day, v in values.items()]


def _beyond_tested(horizon: int) -> list[str]:
    if horizon <= forecasting.HORIZON:
        return []
    return [f"Accuracy was measured for {forecasting.HORIZON} days ahead, not for {horizon}."]


def forecast_sales(database: Database, who: Principal, horizon: int) -> dict:
    loaded = _load(database, who, "sales")
    values = loaded.forecaster().predict(loaded.panel, horizon)[data.REVENUE]
    sigma = loaded.record.params["sigma"].get(data.REVENUE)
    return {
        "model": loaded.used_forecast(),
        "history_to": loaded.panel.index[-1].date(),
        "typical_daily_error": round(sigma, 2) if sigma is not None else None,
        "total": round(float(values.sum()), 2),
        "points": _points(values),
        "warnings": _beyond_tested(horizon),
    }


def _product_forecasts(loaded: Loaded, horizon: int) -> pd.DataFrame:
    """Units per day for every product the model covers and that still has sales."""
    units = loaded.sales.units
    covered = [sku for sku in loaded.record.params["series"] if sku in units.columns]
    if not covered:
        raise InsufficientDataError("None of the model's products have sales any more.")
    return loaded.forecaster().predict(units[covered], horizon)


def forecast_demand(
    database: Database, who: Principal, horizon: int, sku: str | None, limit: int, offset: int
) -> dict:
    loaded = _load(database, who, "demand")
    values = _product_forecasts(loaded, horizon)
    if sku is not None and sku not in values.columns:
        raise NotFoundError("There is no forecast for that SKU.")
    names = [sku] if sku is not None else list(values.columns)
    sigma = loaded.record.params["sigma"]
    return {
        "model": loaded.used_forecast(),
        "history_to": loaded.sales.units.index[-1].date(),
        "products_available": len(values.columns),
        "products": [
            {
                "sku": name,
                "typical_daily_error": round(sigma[name], 2) if name in sigma else None,
                "total_units": round(float(values[name].sum()), 2),
                "points": _points(values[name]),
            }
            for name in names[offset : offset + limit]
        ],
        "warnings": _beyond_tested(horizon),
    }


def inventory_risk(
    database: Database,
    who: Principal,
    lead_time_days: int | None,
    level: str | None,
    limit: int,
    offset: int,
) -> dict:
    loaded = _load(database, who, "demand")
    stock_query = analytics.latest_stock(who.organization_id, None)
    lead_query = (
        select(Product.sku, Supplier.default_lead_time_days)
        .join(Supplier, Supplier.id == Product.supplier_id)
        .where(Product.organization_id == who.organization_id)
    )
    with database.tenant(who.organization_id) as session:
        stock = session.execute(stock_query).all()
        supplier_days = dict(session.execute(lead_query).all())
    if not stock:
        raise InsufficientDataError("There is no stock data. Upload an inventory file first.")

    def lead_time(sku: str) -> int:
        days = lead_time_days or supplier_days.get(sku, DEFAULT_LEAD_TIME_DAYS)
        return min(max(days, 1), MAX_LEAD_TIME_DAYS)

    values = _product_forecasts(loaded, max(lead_time(row.sku) for row in stock))
    sigma = loaded.record.params["sigma"]
    history_to = loaded.sales.units.index[-1].date()

    items, missing = [], []
    for row in sorted(stock, key=lambda r: r.sku):
        if row.sku not in values.columns or row.sku not in sigma:
            missing.append(row.sku)
            continue
        days = lead_time(row.sku)
        found = risk.assess(
            values[row.sku].to_numpy(), float(row.quantity_on_hand), sigma[row.sku], days
        )
        items.append(
            {
                "sku": row.sku,
                "name": row.name,
                "level": found.level,
                "quantity_on_hand": float(row.quantity_on_hand),
                "stock_as_of": row.as_of,
                "lead_time_days": days,
                "demand_over_lead_time": round(found.demand_over_lead_time, 2),
                "safety_stock": round(found.safety_stock, 2),
                "stockout_probability": round(found.stockout_probability, 3),
                "days_until_stockout": found.days_until_stockout,
                "suggested_order": found.suggested_order,
            }
        )
    warnings = [
        "Stock already on order and minimum order sizes are not considered.",
        "Days when a product was out of stock look like low demand, so demand may be understated.",
    ]
    if any(abs((history_to - row.as_of).days) > STALE_STOCK_DAYS for row in stock):
        warnings.append(
            f"Some stock counts are more than {STALE_STOCK_DAYS} days away from the last "
            "sale. Upload a current inventory file."
        )
    items.sort(key=lambda item: (-item["stockout_probability"], item["sku"]))
    if level:
        items = [item for item in items if item["level"] == level]
    return {
        "model": loaded.used_forecast(),
        "history_to": history_to,
        "measured_coverage": loaded.record.metrics["coverage_7_days"],
        "products_assessed": len(stock) - len(missing),
        "not_assessed": missing,
        "items": items[offset : offset + limit],
        "warnings": warnings,
    }


def anomalies(database: Database, who: Principal, days: int, limit: int) -> dict:
    loaded = _load(database, who, "anomaly")
    p = loaded.payload
    detector = anomaly.Detector(
        p["method"], {name: tuple(pair) for name, pair in p["stats"].items()}, p["estimator"]
    )
    panel = loaded.panel
    found = detector.detect(panel)
    start = max(panel.index[0], panel.index[-1] - pd.Timedelta(days=days - 1))
    found = found[found["day"] >= start]
    # Newest first, the strangest first within a day
    found = found.sort_values(["day", "score", "series"], ascending=[False, False, True])
    items = [
        {
            "date": row.day.date(),
            "series": "revenue" if row.series == data.REVENUE else "units",
            "sku": None if row.series == data.REVENUE else row.series.removeprefix(SKU_PREFIX),
            "direction": "high" if row.actual > row.expected else "low",
            "actual": round(float(row.actual), 2),
            "expected": round(float(row.expected), 2),
            "score": round(float(np.nan_to_num(row.score)), 3),
        }
        for row in found.head(limit).itertuples()
    ]
    return {
        "model": loaded.used(),
        "date_from": start.date(),
        "date_to": panel.index[-1].date(),
        "total_found": len(found),
        "items": items,
    }
