"""Unusual days, in total revenue and in each product's units.

"Usual" for a day is the median of the same weekday over the previous weeks, so a busy
Saturday is not unusual just because it is busier than Friday.

There are no labelled anomalies to learn from or to score against. To compare the two
methods, known spikes and drops are planted in a copy of the data and each method is
asked to find them.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from app.ml.forecasting import InsufficientData

MIN_DAYS = 56  # Four earlier weeks to compare with, then four weeks to examine
WEEKS, MIN_WEEKS = 8, 4
Z_LIMIT = 3.5
CONTAMINATION = 0.02  # Share of days the isolation forest calls unusual
METHODS = ("robust_z", "isolation_forest")
REQUIRED_GAIN = 0.02  # In F1, for the forest to replace the simpler rule


def expected(panel: pd.DataFrame) -> pd.DataFrame:
    """Median of the same weekday in earlier weeks. Uses only the past."""
    return panel.groupby(panel.index.day_of_week, group_keys=False).apply(
        lambda group: group.shift(1).rolling(WEEKS, min_periods=MIN_WEEKS).median()
    ).sort_index()  # fmt: skip


def spread(residual: pd.DataFrame) -> pd.DataFrame:
    """Centre and scale of each series' residuals, resistant to the outliers themselves."""
    centre = residual.median()
    deviation = (residual - centre).abs()
    scale = 1.4826 * deviation.median()  # Matches the standard deviation for normal data
    scale = scale.where(scale > 0, 1.2533 * deviation.mean())  # Mostly-identical values
    return pd.DataFrame({"centre": centre, "scale": scale.where(scale > 0)})


def _table(panel: pd.DataFrame, stats: dict[str, tuple[float, float]]) -> dict[str, np.ndarray]:
    usual = expected(panel)
    centre = np.array([stats.get(c, (np.nan, np.nan))[0] for c in panel.columns])
    scale = np.array([stats.get(c, (np.nan, np.nan))[1] for c in panel.columns])
    z = ((panel - usual) - centre) / scale
    month = panel.shift(1).rolling(28, min_periods=7).mean()
    inputs = np.stack(
        [z.to_numpy(), ((panel - month) / scale).to_numpy(), (panel.diff() / scale).to_numpy()],
        axis=2,
    )
    return {"expected": usual.to_numpy(), "z": z.to_numpy(), "inputs": inputs}


@dataclass
class Detector:
    method: str
    stats: dict[str, tuple[float, float]]  # series -> (centre, scale)
    estimator: IsolationForest | None = None

    @classmethod
    def fit(cls, method: str, panel: pd.DataFrame) -> "Detector":
        found = spread(panel - expected(panel)).dropna()
        stats = {str(n): (float(r.centre), float(r.scale)) for n, r in found.iterrows()}
        if not stats:
            raise InsufficientData("No series varies enough to say what is unusual.")
        estimator = None
        if method == "isolation_forest":
            inputs = _table(panel, stats)["inputs"]
            complete = inputs[~np.isnan(inputs).any(axis=2)]
            estimator = IsolationForest(
                n_estimators=200, contamination=CONTAMINATION, random_state=0
            ).fit(complete)
        return cls(method, stats, estimator)

    def detect(self, panel: pd.DataFrame) -> pd.DataFrame:
        """One row per unusual day: day, series, actual, expected, score."""
        table = _table(panel, self.stats)
        z = table["z"]
        if self.method == "robust_z":
            flagged = np.nan_to_num(np.abs(z)) > Z_LIMIT
            score = np.abs(z)
        else:
            inputs = table["inputs"]
            complete = ~np.isnan(inputs).any(axis=2)
            flagged, score = np.zeros(z.shape, bool), np.full(z.shape, np.nan)
            if complete.any():
                decision = self.estimator.decision_function(inputs[complete])
                flagged[complete], score[complete] = decision < 0, -decision
        rows, columns = np.nonzero(flagged)
        return pd.DataFrame(
            {
                "day": panel.index[rows],
                "series": panel.columns[columns],
                "actual": panel.to_numpy()[rows, columns],
                "expected": table["expected"][rows, columns],
                "score": score[rows, columns],
            }
        )


def plant(panel: pd.DataFrame, seed: int = 0) -> tuple[pd.DataFrame, set[tuple[int, int]]]:
    """A copy with some ordinary days turned into spikes (x3.5) and drops (to zero)."""
    stats = Detector.fit("robust_z", panel).stats
    table = _table(panel, stats)
    values = panel.to_numpy().copy()
    ordinary = np.argwhere((np.abs(table["z"]) < 2) & (values > 0))
    if not len(ordinary):
        raise InsufficientData("There are no ordinary days to test the methods on.")
    count = min(len(ordinary), max(5, len(ordinary) // 50))
    chosen = ordinary[np.random.default_rng(seed).choice(len(ordinary), count, replace=False)]
    for index, (row, column) in enumerate(chosen):
        values[row, column] = 0.0 if index % 2 else values[row, column] * 3.5
    planted = pd.DataFrame(values, index=panel.index, columns=panel.columns)
    return planted, {(int(r), int(c)) for r, c in chosen}


def compare(panel: pd.DataFrame) -> dict[str, dict]:
    """Precision, recall and F1 of each method on planted anomalies.

    A real anomaly already in the data counts against precision, so precision is a lower bound.
    """
    planted, truth = plant(panel)
    result = {}
    for method in METHODS:
        found = Detector.fit(method, planted).detect(planted)
        cells = {
            (panel.index.get_loc(r.day), panel.columns.get_loc(r.series))
            for r in found.itertuples()
        }
        hit = len(cells & truth)
        precision = hit / len(cells) if cells else 0.0
        recall = hit / len(truth)
        f1 = 2 * precision * recall / (precision + recall) if hit else 0.0
        result[method] = {
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "planted": len(truth),
            "flagged": len(cells),
        }
    return result


def train(panel: pd.DataFrame) -> tuple[Detector, dict[str, dict]]:
    if len(panel) < MIN_DAYS:
        raise InsufficientData(
            f"Anomaly detection needs at least {MIN_DAYS} days of sales history. "
            f"There are {len(panel)}."
        )
    candidates = compare(panel)
    better = candidates["isolation_forest"]["f1"] >= candidates["robust_z"]["f1"] + REQUIRED_GAIN
    return Detector.fit("isolation_forest" if better else "robust_z", panel), candidates
