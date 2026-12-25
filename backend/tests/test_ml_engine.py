"""The ML engine on small inputs whose right answers can be worked out by hand."""

import math

import numpy as np
import pandas as pd
import pytest
import skops.io

from app import synthetic
from app.ml import anomaly, data, forecasting, persistence, risk
from app.ml.metrics import evaluate

WEEK = [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0]  # Monday to Sunday
MONDAY = "2026-01-05"


def series(values: list[float], name: str = "A") -> pd.DataFrame:
    index = pd.date_range(MONDAY, periods=len(values), freq="D")
    return pd.DataFrame({name: values}, index=index, dtype=float)


def noisy(days: int = 120, columns: int = 2) -> pd.DataFrame:
    rng = np.random.default_rng(1)
    index = pd.date_range(MONDAY, periods=days, freq="D")
    base = np.array([WEEK[d.day_of_week] for d in index])
    return pd.DataFrame(
        {f"S{i}": base * (i + 1) + rng.normal(0, 3, days) for i in range(columns)}, index=index
    ).clip(lower=0)


def sales_rows(*rows: tuple) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=data.COLUMNS)


# ---- metrics ----------------------------------------------------------------------------------


def test_metrics_match_a_hand_calculation() -> None:
    # Errors are +10, -20, +10, 0
    scores = evaluate([100, 200, 0, 50], [110, 180, 10, 50])

    assert scores["mae"] == 10
    assert scores["rmse"] == pytest.approx(math.sqrt(150))
    assert scores["mape"] == pytest.approx((10 + 10 + 0) / 3)  # The zero day is skipped
    assert scores["wape"] == pytest.approx(40 / 350 * 100)
    assert scores["bias"] == 0
    assert (scores["days_scored"], scores["zero_days_skipped_in_mape"]) == (4, 1)


def test_percentages_are_none_when_nothing_was_sold() -> None:
    scores = evaluate([0, 0], [1, 3])

    assert (scores["mae"], scores["mape"], scores["wape"]) == (2, None, None)


def test_unknown_actual_days_are_not_scored() -> None:
    assert evaluate([10, np.nan], [12, 999])["mae"] == 2


@pytest.mark.parametrize(
    ("actual", "predicted"),
    [([1, 2], [1]), ([], []), ([np.nan], [1]), ([1], [np.inf]), ([1], [np.nan])],
)
def test_metrics_refuse_bad_input(actual, predicted) -> None:
    with pytest.raises(ValueError):
        evaluate(actual, predicted)


# ---- the data pipeline, including missing data ------------------------------------------------


def test_panel_tells_unknown_from_zero() -> None:
    revenue, units, warnings = data.panels(
        sales_rows(
            ("2026-01-05", "A", 2, 20.0),
            ("2026-01-06", "A", 1, 10.0),
            ("2026-01-06", "B", 5, 50.0),
            # Nothing at all on the 7th
            ("2026-01-08", "B", 1, 10.0),
        )
    )

    assert revenue["revenue"].tolist()[:2] == [20, 60]
    assert math.isnan(revenue["revenue"].iloc[2])  # A day with no data is missing
    assert units.loc["2026-01-08", "A"] == 0  # The shop sold, but not this product
    assert math.isnan(units.loc["2026-01-05", "B"])  # Before its first sale
    assert "1 of 4 days" in warnings[0]


def test_a_weekday_the_shop_is_closed_counts_as_zero() -> None:
    days = [d for d in pd.date_range(MONDAY, periods=42) if d.day_of_week != 6]

    revenue, units, warnings = data.panels(sales_rows(*[(d, "A", 1, 5.0) for d in days]))

    assert revenue[revenue.index.day_of_week == 6]["revenue"].tolist() == [0] * 5
    assert not units["A"].isna().any()
    assert warnings == []


def test_no_rows_give_empty_panels() -> None:
    revenue, units, warnings = data.panels(sales_rows())

    assert revenue.empty and units.empty and warnings == []


def test_the_fingerprint_follows_the_data() -> None:
    panel = series([1, 2, 3])

    assert data.fingerprint(panel) == data.fingerprint(panel.copy())
    assert data.fingerprint(panel) != data.fingerprint(series([1, 2, 4]))


# ---- forecasting ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("naive", [70] * 7),
        ("seasonal_naive", WEEK),
        ("weekday_average", WEEK),
        ("moving_average", [40] * 7),
    ],
)
def test_baselines_on_a_repeating_week(name, expected) -> None:
    forecast = forecasting.baseline(name, series(WEEK * 4), 7)

    assert forecast["A"].tolist() == expected


def test_features_use_only_earlier_days() -> None:
    panel = noisy(60)
    changed = panel.copy()
    changed.iloc[40:] = 9999

    before, after = forecasting.features(panel), forecasting.features(changed)

    # Row 40 is computed from days 0 to 39, so it must not notice the change
    np.testing.assert_array_equal(before[:41], after[:41])
    assert not np.array_equal(before[41], after[41])


@pytest.mark.parametrize("name", [*forecasting.BASELINES, *forecasting.MODELS])
def test_the_backtest_cannot_see_the_future(name) -> None:
    panel = noisy()
    changed = panel.copy()
    changed.iloc[100:] = 9999

    _, honest = forecasting._backtest(name, panel, 100, 14)
    _, after_change = forecasting._backtest(name, changed, 100, 14)

    pd.testing.assert_frame_equal(honest, after_change)


def test_periods_are_in_time_order() -> None:
    validation, test = forecasting.folds(120)

    assert validation == [64, 78, 92] and test == 106


def test_training_compares_everything_and_beats_or_keeps_the_baseline() -> None:
    result = forecasting.train(noisy())

    assert set(result.candidates) == {*forecasting.BASELINES, *forecasting.MODELS}
    score = {n: c["validation"]["mae"] for n, c in result.candidates.items()}
    assert score[result.chosen] <= score[result.best_baseline]
    assert result.best_baseline == min(forecasting.BASELINES, key=score.get)
    assert result.periods["test_to"] == "2026-05-04"
    assert all(v > 0 for v in result.sigma.values())


def test_training_is_reproducible() -> None:
    first, second = forecasting.train(noisy()), forecasting.train(noisy())

    assert first.candidates == second.candidates and first.sigma == second.sigma


def test_short_history_uses_baselines_only() -> None:
    result = forecasting.train(noisy(60))

    assert set(result.candidates) == set(forecasting.BASELINES)
    assert "Regression models need" in result.warnings[0]


def test_too_little_history_is_refused() -> None:
    with pytest.raises(forecasting.InsufficientData, match="at least 42 days"):
        forecasting.train(noisy(41))


def test_gaps_do_not_break_training_or_prediction() -> None:
    panel = noisy()
    panel.iloc[[5, 6, 50, 119]] = np.nan
    panel.iloc[:30, 1] = np.nan  # A product launched later

    result = forecasting.train(panel)
    forecast = result.forecaster.predict(panel, 14)

    assert forecast.shape == (14, 2)
    assert np.isfinite(forecast.to_numpy()).all() and (forecast >= 0).all().all()


def test_a_series_unknown_to_the_model_can_still_be_forecast() -> None:
    model = forecasting.Forecaster.fit("ridge", noisy())
    other = noisy(columns=3)

    assert np.isfinite(model.predict(other, 3).to_numpy()).all()


def test_predicting_from_nothing_is_refused() -> None:
    with pytest.raises(forecasting.InsufficientData):
        forecasting.Forecaster("naive").predict(series([]), 7)


# ---- saving and loading -----------------------------------------------------------------------


@pytest.mark.parametrize("name", forecasting.MODELS)
def test_a_reloaded_model_predicts_the_same(name) -> None:
    panel = noisy()
    model = forecasting.Forecaster.fit(name, panel)
    blob, checksum = persistence.dump({"e": model.estimator, "s": model.scales})

    loaded = persistence.load(blob, checksum, persistence.library_versions())
    again = forecasting.Forecaster(name, loaded["e"], loaded["s"])

    pd.testing.assert_frame_equal(model.predict(panel, 14), again.predict(panel, 14))


class Unexpected:
    pass


def test_loading_refuses_what_it_should() -> None:
    blob, checksum = persistence.dump({"a": 1})
    versions = persistence.library_versions()
    hostile = skops.io.dumps({"a": Unexpected()})

    with pytest.raises(persistence.ModelLoadError, match="damaged"):
        persistence.load(blob + b"x", checksum, versions)
    with pytest.raises(persistence.ModelLoadError, match="library version"):
        persistence.load(blob, checksum, versions | {"scikit-learn": "0.1"})
    with pytest.raises(persistence.ModelLoadError, match="unexpected content"):
        persistence.load(hostile, persistence.hashlib.sha256(hostile).hexdigest(), versions)
    with pytest.raises(persistence.ModelLoadError, match="cannot be read"):
        persistence.load(b"junk", persistence.hashlib.sha256(b"junk").hexdigest(), versions)


# ---- inventory risk ---------------------------------------------------------------------------


def test_risk_matches_a_hand_calculation() -> None:
    # 10 a day for 4 days is 40. One day is off by 5, so 4 days are off by 5 * sqrt(4) = 10
    found = risk.assess(np.full(14, 10.0), on_hand=50, sigma=5, lead_time_days=4)

    assert found.demand_over_lead_time == 40
    assert found.safety_stock == pytest.approx(16.5)
    assert found.stockout_probability == pytest.approx(0.1587, abs=1e-4)  # One sigma above
    assert found.days_until_stockout == 5
    assert found.suggested_order == 7  # ceil(40 + 16.5 - 50)
    assert found.level == "medium"


@pytest.mark.parametrize(
    ("on_hand", "level", "days"), [(0, "high", 0), (30, "high", 3), (1000, "low", None)]
)
def test_risk_levels(on_hand, level, days) -> None:
    found = risk.assess(np.full(14, 10.0), on_hand, sigma=5, lead_time_days=4)

    assert (found.level, found.days_until_stockout) == (level, days)


def test_risk_without_forecast_error() -> None:
    assert risk.assess(np.full(7, 2.0), 13, 0, 7).stockout_probability == 1
    assert risk.assess(np.full(7, 2.0), 14, 0, 7).stockout_probability == 0


@pytest.mark.parametrize(
    ("forecast", "on_hand", "sigma", "lead"),
    [
        ([1, 2], 5, 1, 3),
        ([1, 2], 5, 1, 0),
        ([-1, 2], 5, 1, 1),
        ([np.nan], 5, 1, 1),
        ([1], -1, 1, 1),
        ([1], np.nan, 1, 1),
        ([1], 5, -1, 1),
    ],
)
def test_risk_refuses_bad_input(forecast, on_hand, sigma, lead) -> None:
    with pytest.raises(ValueError):
        risk.assess(np.array(forecast, dtype=float), on_hand, sigma, lead)


# ---- anomalies --------------------------------------------------------------------------------


def test_robust_z_finds_a_spike_and_ignores_busy_weekends() -> None:
    panel = noisy(90, columns=1)
    panel.iloc[75, 0] = 500

    detector = anomaly.Detector.fit("robust_z", panel)
    found = detector.detect(panel)

    assert panel.index[75] in set(found["day"])
    spike = found[found["day"] == panel.index[75]].iloc[0]
    assert spike["actual"] == 500 and spike["expected"] < 100
    assert len(found) <= 4  # A plain threshold would flag every weekend


def test_expected_uses_only_earlier_weeks() -> None:
    usual = anomaly.expected(series(WEEK * 6))

    assert usual["A"].iloc[:28].isna().all()
    assert usual["A"].iloc[28:].tolist() == WEEK * 2


def test_anomaly_training_reports_both_methods() -> None:
    detector, candidates = anomaly.train(noisy(150))

    assert set(candidates) == set(anomaly.METHODS)
    assert detector.method in anomaly.METHODS
    assert all(0 <= c["f1"] <= 1 and c["planted"] > 0 for c in candidates.values())


def test_anomaly_detection_needs_history_and_variation() -> None:
    with pytest.raises(forecasting.InsufficientData, match="at least 56 days"):
        anomaly.train(noisy(55))
    with pytest.raises(forecasting.InsufficientData, match="varies"):
        anomaly.train(series([5] * 80))


def test_synthetic_shop_data_goes_through_the_whole_pipeline() -> None:
    frame = pd.DataFrame(synthetic.generate().sales).rename(columns={"date": "day", "qty": "units"})
    frame["revenue"] = frame["amount"].astype(float)

    revenue, units, _ = data.panels(frame[data.COLUMNS])

    assert revenue.shape == (120, 1) and units.shape == (120, 25)
    assert forecasting.train(revenue).forecaster.predict(revenue, 7).shape == (7, 1)
