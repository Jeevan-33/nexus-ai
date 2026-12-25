"""From sales rows to a panel of daily values. The same rows always give the same panel."""

import hashlib

import pandas as pd

MAX_HISTORY_DAYS = 730  # Older sales are not used
# A weekday with no sales at all this often is treated as a day the shop is closed
CLOSED_SHARE, CLOSED_MIN_WEEKS = 0.8, 4
REVENUE = "revenue"
COLUMNS = ["day", "sku", "units", "revenue"]


def panels(rows: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
    """Return (revenue, units per SKU, warnings) from rows of day, sku, units, revenue.

    `units` counts what was sold, without returns: a return does not reduce demand.
    `revenue` is net of returns, as on the dashboard.
    """
    if rows.empty:
        empty = pd.DataFrame(index=pd.DatetimeIndex([]))
        return empty.assign(**{REVENUE: []}), empty, []
    rows = rows.assign(day=pd.to_datetime(rows["day"]))
    last = rows["day"].max()
    rows = rows[rows["day"] > last - pd.Timedelta(days=MAX_HISTORY_DAYS)]
    days = pd.date_range(rows["day"].min(), last, freq="D")

    revenue = rows.groupby("day")["revenue"].sum().astype(float).reindex(days).to_frame(REVENUE)
    units = rows.pivot_table(index="day", columns="sku", values="units", aggfunc="sum")
    units = units.reindex(days).astype(float).sort_index(axis=1)

    # A product with no row on an open day sold nothing that day
    open_days = revenue[REVENUE].notna()
    units.loc[open_days] = units.loc[open_days].fillna(0.0)

    closed = pd.Series(False, index=days)
    for weekday in range(7):
        on_weekday = days.day_of_week == weekday
        if on_weekday.sum() >= CLOSED_MIN_WEEKS:
            if (~open_days[on_weekday]).mean() >= CLOSED_SHARE:
                closed |= on_weekday & ~open_days
    revenue.loc[closed, REVENUE] = 0.0
    units.loc[closed] = 0.0

    # Before its first sale a product did not exist: unknown, not zero
    first_sale = rows[rows["units"] > 0].groupby("sku")["day"].min()
    for sku in units.columns:
        if sku in first_sale:
            units.loc[units.index < first_sale[sku], sku] = float("nan")
        else:
            units[sku] = float("nan")

    warnings = []
    if unknown := int(revenue[REVENUE].isna().sum()):
        warnings.append(
            f"{unknown} of {len(days)} days have no sales at all. They are treated as missing "
            "data, not as zero."
        )
    return revenue, units, warnings


def fingerprint(panel: pd.DataFrame) -> str:
    """Changes if any day, series or value changes. Tells whether a model's data is current."""
    text = panel.round(3).to_csv(date_format="%Y-%m-%d", lineterminator="\n")
    return hashlib.sha256(text.encode()).hexdigest()
