"""Daily forecasting: simple baselines, two regression models, and a chronological backtest.

One definition of the features is used for both training and predicting, and every feature
of a day is computed only from days before it.
"""

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge

from app.ml.metrics import evaluate

HORIZON = 14  # Days ahead that are tested
MIN_DAYS = 42  # Train 14, validate 14, test 14
MIN_ML_DAYS = 84  # Enough to train a regression model before two validation periods
MIN_SERIES_DAYS = 14  # A series needs this much history before a fold to be scored in it
VALIDATION_FOLDS = 3
# A regression model must beat the best baseline by this much to be worth its complexity
REQUIRED_GAIN = 0.02

BASELINES = ("naive", "seasonal_naive", "weekday_average", "moving_average")
MODELS = ("ridge", "gradient_boosting")
FEATURE_NAMES = [f"weekday_{d}" for d in range(7)] + [
    "lag_1", "lag_7", "lag_14", "mean_7", "mean_28",
]  # fmt: skip
CONTEXT_DAYS = 29  # What the features of one day look back over, plus that day


class InsufficientData(ValueError):
    """There is too little history. The message says how much is needed."""


def future_days(history: pd.DataFrame, horizon: int) -> pd.DatetimeIndex:
    return pd.date_range(history.index[-1] + pd.Timedelta(days=1), periods=horizon, freq="D")


# ---- baselines ------------------------------------------------------------------------------


def baseline(name: str, history: pd.DataFrame, horizon: int) -> pd.DataFrame:
    days = future_days(history, horizon)
    weekday = history.index.day_of_week
    if name == "naive":  # Tomorrow is like today
        values = np.tile(history.ffill().iloc[-1].to_numpy(), (horizon, 1))
    elif name == "moving_average":  # Tomorrow is like the last four weeks on average
        values = np.tile(history.tail(28).mean().to_numpy(), (horizon, 1))
    elif name in ("seasonal_naive", "weekday_average"):  # ...like the same weekday before
        weeks = 1 if name == "seasonal_naive" else 4
        by_weekday = {
            day: history[weekday == day].apply(lambda s, n=weeks: s.dropna().tail(n).mean())
            for day in range(7)
        }
        values = np.array([by_weekday[day.day_of_week].to_numpy() for day in days])
    else:
        raise ValueError(f"unknown baseline: {name}")
    result = pd.DataFrame(values, index=days, columns=history.columns)
    return result.fillna(history.mean()).fillna(0.0)


# ---- regression models ----------------------------------------------------------------------


def features(scaled: pd.DataFrame) -> np.ndarray:
    """Array of (day, series, feature). Row t uses only values before day t."""
    past = scaled.shift(1)
    mean_28 = past.rolling(28, min_periods=7).mean()
    columns = [
        np.repeat((scaled.index.day_of_week == d).astype(float)[:, None], scaled.shape[1], axis=1)
        for d in range(7)
    ]
    columns += [scaled.shift(lag).fillna(mean_28).to_numpy() for lag in (1, 7, 14)]
    columns += [past.rolling(7, min_periods=1).mean().fillna(mean_28).to_numpy()]
    columns += [mean_28.to_numpy()]
    return np.stack(columns, axis=2)


def scales(history: pd.DataFrame) -> dict[str, float]:
    """Each series' typical size, so big and small products can share one model."""
    means = history.abs().mean()
    return {str(name): float(v) if v and v > 0 else 1.0 for name, v in means.items()}


def _scale_vector(history: pd.DataFrame, known: dict[str, float]) -> np.ndarray:
    # A series the model was not trained on is scaled by its own history
    fallback = scales(history)
    return np.array([known.get(str(c), fallback[str(c)]) for c in history.columns])


def _estimator(name: str):
    if name == "ridge":
        return Ridge(alpha=1.0)
    return HistGradientBoostingRegressor(
        max_depth=3,
        learning_rate=0.05,
        max_iter=200,
        min_samples_leaf=20,
        l2_regularization=1.0,
        early_stopping=False,  # It would hold out random rows, which leaks time order
        random_state=0,
    )


@dataclass
class Forecaster:
    """A fitted model. Baselines have nothing to fit: their state is the history itself."""

    name: str
    estimator: object = None
    scales: dict[str, float] = field(default_factory=dict)

    @classmethod
    def fit(cls, name: str, history: pd.DataFrame, estimator: object = None) -> "Forecaster":
        if name in BASELINES:
            return cls(name)
        typical = scales(history)
        scaled = history / _scale_vector(history, typical)
        x, y = features(scaled), scaled.to_numpy()
        usable = ~np.isnan(y) & ~np.isnan(x).any(axis=2)
        if usable.sum() < 20:
            raise InsufficientData("There are too few complete days to train a regression model.")
        model = estimator or _estimator(name)
        model.fit(x[usable], y[usable])
        return cls(name, model, typical)

    def predict(self, history: pd.DataFrame, horizon: int) -> pd.DataFrame:
        """Forecast day by day, each step using the earlier forecasts as if they happened."""
        if history.empty:
            raise InsufficientData("There is no sales history.")
        if self.name in BASELINES:
            return baseline(self.name, history, horizon).clip(lower=0)
        scale = _scale_vector(history, self.scales)
        window = history.tail(CONTEXT_DAYS + 27) / scale
        # A series with nothing recent has no features: its long-run level stands in
        level = (history / scale).mean().fillna(0.0)
        for day in future_days(history, horizon):
            window = pd.concat([window, pd.DataFrame(np.nan, index=[day], columns=window.columns)])
            x = features(window.tail(CONTEXT_DAYS))[-1]
            stand_in = np.repeat(level.to_numpy()[:, None], 5, axis=1)
            x[:, 7:] = np.where(np.isnan(x[:, 7:]), stand_in, x[:, 7:])
            window.loc[day] = np.clip(self.estimator.predict(x), 0, None)
        return window.tail(horizon) * scale


# ---- evaluation -----------------------------------------------------------------------------


def folds(days: int, horizon: int = HORIZON) -> tuple[list[int], int]:
    """Where each period starts: (validation starts, oldest first; test start).

    |---- train ----|-- validation periods --|-- test --|
    """
    test = days - horizon
    starts = [test - k * horizon for k in range(VALIDATION_FOLDS, 0, -1)]
    minimum = MIN_ML_DAYS - 3 * horizon if days >= MIN_ML_DAYS else MIN_SERIES_DAYS
    return [s for s in starts if s >= minimum], test


@dataclass
class Result:
    chosen: str
    best_baseline: str
    forecaster: Forecaster  # Fitted on all the data
    candidates: dict[str, dict]  # name -> {"validation": metrics, "test": metrics}
    sigma: dict[str, float]  # Typical daily error of the chosen model, per series
    coverage_7_days: float | None
    periods: dict
    warnings: list[str]


def _backtest(name: str, panel: pd.DataFrame, start: int, horizon: int, estimator_factory=None):
    """Fit on days before `start`, forecast the next `horizon`, return (actual, predicted)."""
    history = panel.iloc[:start]
    history = history.loc[:, history.count() >= MIN_SERIES_DAYS]
    actual = panel.iloc[start : start + horizon][history.columns]
    estimator = estimator_factory() if estimator_factory else None
    predicted = Forecaster.fit(name, history, estimator).predict(history, horizon)
    return actual, predicted


def train(panel: pd.DataFrame, horizon: int = HORIZON) -> Result:
    """Choose on the validation periods, report on the test period, then refit on everything."""
    observed = int(panel.notna().any(axis=1).sum())
    if len(panel) < MIN_DAYS or observed < MIN_DAYS * 2 // 3:
        raise InsufficientData(
            f"Forecasting needs at least {MIN_DAYS} days of sales history with sales on most "
            f"of them. There are {len(panel)} days, {observed} with sales."
        )
    validation, test = folds(len(panel), horizon)
    # A period can only be used if some series already had enough history when it began
    validation = [s for s in validation if (panel.iloc[:s].count() >= MIN_SERIES_DAYS).any()]
    if not validation:
        raise InsufficientData(
            f"No series has {MIN_SERIES_DAYS} days of history before the test periods."
        )
    names = list(BASELINES)
    warnings = []
    if len(panel) >= MIN_ML_DAYS:
        names += MODELS
    else:
        warnings.append(
            f"Only simple baselines were compared. Regression models need {MIN_ML_DAYS} days."
        )

    runs = {}
    for name in names:
        try:
            runs[name] = [_backtest(name, panel, s, horizon) for s in [*validation, test]]
        except InsufficientData as problem:  # Only the regression models raise it here
            warnings.append(f"{name} was not compared. {problem}")
    names = list(runs)

    def pooled(pairs) -> dict:
        return evaluate(
            np.concatenate([a.to_numpy().ravel() for a, _ in pairs]),
            np.concatenate([p.to_numpy().ravel() for _, p in pairs]),
        )

    candidates = {
        name: {"validation": pooled(pairs[:-1]), "test": pooled(pairs[-1:])}
        for name, pairs in runs.items()
    }

    def score(name: str) -> float:
        return candidates[name]["validation"]["mae"]

    best_baseline = min(BASELINES, key=score)
    chosen = best_baseline
    fitted = [name for name in names if name in MODELS]
    if fitted:
        best_model = min(fitted, key=score)
        if score(best_model) <= score(best_baseline) * (1 - REQUIRED_GAIN):
            chosen = best_model
    if candidates[chosen]["test"]["mae"] > candidates[best_baseline]["test"]["mae"]:
        warnings.append(
            f"On the newest {horizon} days, {chosen} did worse than {best_baseline}. "
            "Treat this forecast with caution."
        )

    # Is "forecast + 1.65 sigma" really enough about 95% of the time? Estimate sigma on the
    # validation periods and check it on the test period, which it has not seen
    covered, checked = 0, 0
    early = _errors(runs[chosen][:-1])
    actual, predicted = runs[chosen][-1]
    for column in actual.columns:
        if column in early and actual[column].iloc[:7].notna().all():
            limit = predicted[column].iloc[:7].sum() + 1.65 * early[column] * np.sqrt(7)
            covered += int(actual[column].iloc[:7].sum() <= limit)
            checked += 1

    return Result(
        chosen=chosen,
        best_baseline=best_baseline,
        forecaster=Forecaster.fit(chosen, panel),
        candidates=candidates,
        sigma=_errors(runs[chosen]),
        coverage_7_days=covered / checked if checked else None,
        periods={
            "horizon": horizon,
            "validation_from": [panel.index[s].date().isoformat() for s in validation],
            "test_from": panel.index[test].date().isoformat(),
            "test_to": panel.index[-1].date().isoformat(),
        },
        warnings=warnings,
    )


def _errors(pairs) -> dict[str, float]:
    """Root mean squared daily error per series, over the given backtest periods."""
    squared = pd.concat([(predicted - actual) ** 2 for actual, predicted in pairs])
    return {str(c): float(np.sqrt(v)) for c, v in squared.mean().items() if not np.isnan(v)}
