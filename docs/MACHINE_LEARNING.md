# Machine Learning Engine (Phase 6)

Code: `backend/app/ml/` (pure Pandas, NumPy and scikit-learn) and `backend/app/services/ml.py` (database, roles, versions). API: `/api/v1/ml/*`.

Every result here was measured on **synthetic data**, whose patterns we wrote ourselves. It shows the pipeline works, not that it will be this accurate for a real shop.

## Concepts

| Term | Meaning here |
|---|---|
| Supervised learning | Learn `y = f(X)` from past days where both are known, then apply it to days where `y` is not |
| Regression | Supervised learning where `y` is a number: rupees or units |
| Time-series forecasting | Predict later values of something ordered in time. Neighbouring days are related, so rows cannot be shuffled |
| Feature engineering | Turn raw sales into inputs that carry signal: weekday, sales 7 days ago, average of 28 days |
| Training and test data | Learn on one part, score on a part never seen. Here the split is by date |
| Data leakage | Using anything that would not be known at prediction time, which makes scores look better than reality |
| Overfitting | Memorising noise: low training error, high error on new days |
| Model evaluation | Measuring error on unseen days, and comparing it with a simple baseline |
| Model persistence | Saving a fitted model and loading it later without retraining |

## The data pipeline

`sales rows → one value per day and product → features → backtest → chosen model → saved`

- **Sales** (`revenue`) is net of returns, as on the dashboard. **Demand** (`units`) ignores returns: a return does not mean fewer people wanted the product.
- **Zero or missing?** A product with no row on a day the shop sold something sold 0. A day with no rows at all is *missing*, unless that weekday is empty at least 80% of the time (the shop is closed then: 0). Before its first sale a product is unknown, not 0.
- The last 730 days are used. The same rows always give the same result: queries are ordered and the models use fixed seeds.

### Chronological split

```
|------- train -------|-- validate 1 --|-- validate 2 --|-- validate 3 --|--- test ---|
oldest                        each period is 14 days                            newest
```

For each period, a model is fitted on **earlier days only** and forecasts the next 14. The validation periods choose the model. The test period only reports how good it was. Then the chosen method is fitted again on all the data.

A regression model replaces the best baseline only if its validation MAE is at least 2% lower.

### How leakage is prevented

- Features for day *t* use days before *t* only.
- Forecasting several days ahead feeds in earlier *forecasts*, never actual values.
- Each product's scale is computed from the training days only.
- Gradient boosting's early stopping is off, because it holds out random rows.
- A test changes all future values and checks that no backtest forecast moves.

## Metrics, by hand

Error `e = predicted − actual`.

| Day | Actual | Predicted | e | \|e\| | e² | \|e\|/actual |
|---|---|---|---|---|---|---|
| 1 | 100 | 90 | −10 | 10 | 100 | 10.0% |
| 2 | 80 | 90 | +10 | 10 | 100 | 12.5% |
| 3 | 0 | 5 | +5 | 5 | 25 | undefined |
| 4 | 120 | 100 | −20 | 20 | 400 | 16.7% |

- **MAE** = (10+10+5+20)/4 = **11.25** units: the typical miss.
- **RMSE** = √((100+100+25+400)/4) = √156.25 = **12.5**: large misses weigh more.
- **MAPE** = (10 + 12.5 + 16.7)/3 = **13.1%**: day 3 is skipped, and the skip is reported.
- **WAPE** = 45/300 = **15%**: total error over total sales, safe with zeros.
- **Bias** = (−10+10+5−20)/4 = **−3.75**: it forecasts too low on average.

## The models, with their intuition

### Baselines

| Name | Forecast | Intuition |
|---|---|---|
| naive | The last value | Tomorrow is like today |
| seasonal_naive | Same weekday last week | The week repeats |
| weekday_average | Mean of the last 4 same weekdays | The week repeats, and averaging removes noise |
| moving_average | Mean of the last 28 days | Only the level matters |

**Example.** The last four Saturdays sold 120, 130, 126 and 144 units, and yesterday (Friday) sold 90. For Saturday: naive says 90, seasonal naive 144, weekday average (120+130+126+144)/4 = **130**. If Saturday sells 140, the errors are 50, 4 and 10.

### Ridge regression

`ŷ = b + w₁x₁ + … + wₙxₙ`, choosing the weights to minimise `Σ(y − ŷ)² + α Σw²`. The first part fits the data. The second keeps weights small, so a few odd days cannot dominate. Here `α = 1`, and `x` is the weekday, sales 1, 7 and 14 days ago, and the 7 and 28 day averages.

**Example with one feature** (sales a week ago → sales today), rows (8,9), (10,11), (12,12), (14,16):

1. Means: x̄ = 11, ȳ = 12.
2. Sxy = Σ(x−x̄)(y−ȳ) = 9 + 1 + 0 + 12 = 22. Sxx = Σ(x−x̄)² = 9 + 1 + 1 + 9 = 20.
3. Ordinary least squares: w = 22/20 = 1.1.
4. Ridge: w = Sxy/(Sxx + α) = 22/21 = **1.048**. The penalty pulls it towards 0.
5. b = ȳ − w·x̄ = 12 − 1.048×11 = **0.476**.
6. A week ago 13 units → forecast 0.476 + 1.048×13 = **14.10**.

Many products share one model. Each is first divided by its own average, so "1.2" means "20% above usual" for rice and for salt alike.

### Gradient boosting

Start from the average. Repeatedly fit a small decision tree to what is still wrong, and add a fraction of it: `F_new = F_old + 0.05 × tree`. Trees can learn rules a straight line cannot ("Saturday **and** busy week"), but cannot predict beyond levels they have seen and need more data.

**First step on the same rows.** Start at 12. Residuals are −3, −1, 0, +4. Split at x ≤ 13. Each leaf is `sum of residuals / (count + 1)`: left −4/4 = −1, right 4/2 = +2. After one step: left 12 − 0.05 = **11.95**, right 12 + 0.10 = **12.10**. The model repeats this 200 times.

### Stock-out risk

Not a trained classifier: the data has no record of past stock-outs to learn from. It combines the demand forecast with how wrong that forecast has been.

`D = forecast over lead time`, `s = σ × √L` (σ is the daily error in the backtest, errors assumed independent), `P(stock-out) = P(Normal(D, s) > stock)`, `safety stock = 1.65 × s`, `order = max(0, ⌈D + safety − stock⌉)`.

**Example.** 10 units a day, lead time 4 days, σ = 5, stock 50.
D = 40, s = 5×√4 = 10. Stock is (50−40)/10 = 1 spread above demand, so P = **15.9%** (medium). Safety stock 16.5, order ⌈40 + 16.5 − 50⌉ = **7**. At this rate the stock is gone on day 5.

`high` is P ≥ 50%, `medium` P ≥ 10%. Lead time is the request's, else the supplier's, else 7 days.

### Anomaly detection

**Robust z-score.** *Usual* is the median of the same weekday over up to 8 earlier weeks, so busy Saturdays are not flagged for being Saturdays. `z = (residual − median) / (1.4826 × MAD)`, flagged when |z| > 3.5. Median and MAD (median distance from the median) are used because a few huge values barely move them.

**Example.** Earlier Tuesdays: 40, 44, 38, 42 → usual 41. Today 75 → residual 34. If residuals centre on 0 with MAD 4: z = 34/5.93 = **5.7**, so it is flagged.

**Isolation Forest.** Cut the data with random splits. An unusual point is separated in few cuts, a normal one needs many. The average number of cuts is the score. It looks at the z-score, the distance from the 28 day average and the change since yesterday.

There are no labelled anomalies, so spikes (×3.5) and drops (to zero) are planted in a copy of the data and each method must find them. The forest is used only if its F1 is at least 0.02 higher.

## Measured results (synthetic shop, 120 days, seed 7)

Test period: the newest 14 days.

| | Total revenue: test MAE (₹) | MAPE | Product units: test MAE | MAPE |
|---|---|---|---|---|
| naive | 3,096 | 16.1% | 4.32 | 32.4% |
| seasonal_naive | 7,608 | 39.1% | 7.45 | 60.0% |
| weekday_average | 2,529 | 13.0% | 3.92 | 27.1% |
| moving_average | 2,750 | 14.0% | 3.76 | 23.3% |
| ridge | 2,217 | 11.4% | 3.81 | 24.1% |
| gradient_boosting | 4,745 | 24.2% | 3.94 | 25.5% |

Chosen on validation: **ridge** for revenue, **moving_average** for products.

Planted anomalies (seed 7, 120 days): robust z-score precision 0.54, recall 0.49, F1 0.51. Isolation Forest 0.40, 0.49, 0.44. **So about half of planted anomalies are missed.** A drop to zero for a slow seller is often within normal variation.

### Why there is no XGBoost

XGBoost 3.5.0 was tried on the same periods, over 8 seeds, 120 and 365 days, both tasks (32 cases). It beat the better of ridge and scikit-learn's gradient boosting by 2% or more in **3**. On 120 days of revenue its mean test MAE was ₹4,357 against ridge's ₹2,240. It would add a large dependency for no gain. Try it again with real data.

## Versions, experiments and saved models

Each training run adds a row to `ml_models`: version, method, data period and fingerprint, every candidate's scores, warnings and library versions. The newest 5 saved models per task are kept, older rows keep their scores.

Saved with **skops**, not pickle or joblib, which can run any code when loading. Loading checks a SHA-256 checksum, the scikit-learn version and a two-entry list of allowed types. The model is stored in PostgreSQL under Row-Level Security, so it is isolated, backed up and deleted like other business data.

`data_changed: true` means sales were added or removed since training.

## API

| Call | Role | Returns |
|---|---|---|
| `POST /api/v1/ml/models` `{"task": "sales" \| "demand" \| "anomaly"}` | Analyst | Trains a new version |
| `GET /api/v1/ml/models`, `/models/{id}` | Viewer | Experiments |
| `GET /api/v1/ml/forecasts/sales?horizon=14` | Viewer | Revenue per day |
| `GET /api/v1/ml/forecasts/demand?sku=&horizon=` | Viewer | Units per product per day |
| `GET /api/v1/ml/inventory-risk?lead_time_days=&level=` | Viewer | Risk and suggested order |
| `GET /api/v1/ml/anomalies?days=90` | Viewer | Unusual days |

## Minimum history

| Days | What happens |
|---|---|
| Under 42 | Forecasting is refused with `insufficient_data` |
| 42 to 83 | Baselines only, with a warning |
| 84 or more | Regression models are compared too |
| Under 56 | Anomaly detection is refused |
| Product under 28 | That product is not forecast, with a warning |

## Limits

- Days out of stock look like low demand. Inventory files are single snapshots, so this cannot be corrected yet.
- No holidays, prices or promotions. A festival is a surprise to the model.
- The 1.65σ safety stock covered one week of demand in 96% to 100% of synthetic backtest cases, above the 95% aim, so it may order more than needed. The figure is returned as `measured_coverage`.
- Anomaly precision on real data is unknown.
- Training runs inside the request, one at a time (worst case tried, 500 products over 730 days: about 17 s and 300 MB). The planned background worker (ST-27) is **not built**.
