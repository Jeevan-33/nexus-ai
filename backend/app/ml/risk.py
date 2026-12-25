"""Will a product run out before new stock can arrive?

Not a trained classifier: the data holds no record of past stock-outs to learn from. The risk
comes from the demand forecast and from how wrong that forecast was in the backtest.
"""

import math
from dataclasses import dataclass

import numpy as np

SERVICE_Z = 1.65  # Stock enough to cover demand about 95% of the time
HIGH, MEDIUM = 0.5, 0.1


@dataclass(frozen=True)
class Risk:
    demand_over_lead_time: float
    safety_stock: float
    stockout_probability: float
    days_until_stockout: int | None  # None: not within the days forecast
    suggested_order: int
    level: str  # "high", "medium" or "low"


def assess(forecast: np.ndarray, on_hand: float, sigma: float, lead_time_days: int) -> Risk:
    """`forecast` is units per day from tomorrow. `sigma` is the typical error of one day."""
    forecast = np.asarray(forecast, dtype=float)
    if not 1 <= lead_time_days <= len(forecast):
        raise ValueError("the forecast must cover the whole lead time")
    if not np.isfinite(forecast).all() or (forecast < 0).any():
        raise ValueError("forecast values must be zero or more")
    if not on_hand >= 0 or not sigma >= 0:  # Also refuses NaN
        raise ValueError("stock and sigma must be zero or more")

    demand = float(forecast[:lead_time_days].sum())
    # Daily errors are assumed independent, so their variances add
    spread = sigma * math.sqrt(lead_time_days)
    if spread:
        # P(demand > stock) for demand ~ Normal(demand, spread)
        probability = 0.5 * math.erfc((on_hand - demand) / (spread * math.sqrt(2)))
    else:
        probability = 1.0 if demand > on_hand else 0.0
    if on_hand == 0 and demand > 0:
        probability = 1.0

    safety = SERVICE_Z * spread
    used_up = np.nonzero(np.cumsum(forecast) >= on_hand)[0]
    days = 0 if on_hand == 0 else int(used_up[0]) + 1 if used_up.size else None
    level = "high" if probability >= HIGH else "medium" if probability >= MEDIUM else "low"
    return Risk(
        demand_over_lead_time=demand,
        safety_stock=safety,
        stockout_probability=probability,
        days_until_stockout=days,
        # Rounded first, so that 10.000000001 does not become 11
        suggested_order=max(0, math.ceil(round(demand + safety - on_hand, 6))),
        level=level,
    )
