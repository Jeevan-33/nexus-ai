"""Forecast errors. A day whose actual value is unknown (NaN) is not scored."""

import numpy as np


def evaluate(actual: np.ndarray, predicted: np.ndarray) -> dict[str, float | int | None]:
    """MAE, RMSE, MAPE, WAPE and bias. Percentages are None when they would be undefined.

    MAPE skips days that sold nothing (dividing by zero) and says how many it skipped.
    WAPE is total error over total actual, which stays meaningful with many small days.
    """
    actual = np.asarray(actual, dtype=float).ravel()
    predicted = np.asarray(predicted, dtype=float).ravel()
    if actual.shape != predicted.shape:
        raise ValueError("actual and predicted must have the same length")
    known = ~np.isnan(actual)
    actual, predicted = actual[known], predicted[known]
    if not actual.size:
        raise ValueError("there is nothing to score")
    if not np.isfinite(predicted).all():
        raise ValueError("predictions must be finite numbers")

    error = predicted - actual
    nonzero = actual != 0
    total = np.abs(actual).sum()
    return {
        "mae": float(np.abs(error).mean()),
        "rmse": float(np.sqrt((error**2).mean())),
        "mape": float(np.abs(error[nonzero] / actual[nonzero]).mean() * 100)
        if nonzero.any()
        else None,
        "wape": float(np.abs(error).sum() / total * 100) if total else None,
        "bias": float(error.mean()),
        "days_scored": int(actual.size),
        "zero_days_skipped_in_mape": int((~nonzero).sum()),
    }
