"""Analytics are checked against totals calculated by hand (see tests/data.py)."""

from decimal import Decimal as D

import pytest
from data import INVENTORY_CSV, INVENTORY_LATER_CSV, SALES_CSV
from helpers import Account, upload


@pytest.fixture
def loaded(admin_a: Account) -> Account:
    assert upload(admin_a, "sales", SALES_CSV).status_code == 201
    return admin_a


def get(account: Account, path: str, **params):
    response = account.call("GET", f"/analytics/{path}", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_summary_of_everything(loaded: Account) -> None:
    body = get(loaded, "summary")

    assert D(body["revenue"]) == D("1197.75")
    assert D(body["units"]) == 25
    assert (body["lines"], body["orders"], body["products_sold"]) == (6, 5, 3)
    # 1 March to 1 April is 32 days: 1197.75 / 32 = 37.4296875
    assert D(body["average_daily_revenue"]) == D("37.43")
    assert body["previous_revenue"] is None and body["revenue_change_pct"] is None


def test_summary_for_a_date_range_compares_with_the_period_before(loaded: Account) -> None:
    body = get(loaded, "summary", **{"from": "2026-03-02", "to": "2026-03-09"})

    assert D(body["revenue"]) == D("805.00")  # 100 + 400 + 305
    assert D(body["units"]) == 15
    assert D(body["average_daily_revenue"]) == D("100.63")  # 805 / 8 days, 100.625 rounds up
    # The 8 days before: 22 Feb to 1 Mar, which holds only the 291.50 of 1 March
    assert D(body["previous_revenue"]) == D("291.50")
    assert D(body["revenue_change_pct"]) == D("176.2")


def test_the_range_is_inclusive_at_both_ends(loaded: Account) -> None:
    one_day = get(loaded, "summary", **{"from": "2026-03-01", "to": "2026-03-01"})

    assert D(one_day["revenue"]) == D("291.50")
    assert one_day["lines"] == 2


def test_an_empty_range_gives_zeros_not_errors(loaded: Account) -> None:
    body = get(loaded, "summary", **{"from": "2025-01-01", "to": "2025-01-31"})

    assert D(body["revenue"]) == 0 and body["lines"] == 0
    assert D(body["average_daily_revenue"]) == 0
    assert body["previous_revenue"] is not None and D(body["revenue_change_pct"] or 0) == 0


def test_organization_with_no_data_gets_empty_answers(admin_a: Account) -> None:
    assert D(get(admin_a, "summary")["revenue"]) == 0
    assert get(admin_a, "revenue-trend")["points"] == []
    assert get(admin_a, "top-products") == []
    assert get(admin_a, "revenue-by-category") == []
    assert get(admin_a, "inventory/summary")["products_tracked"] == 0
    assert get(admin_a, "inventory/items") == []


def test_start_after_end_is_refused(loaded: Account) -> None:
    response = loaded.call(
        "GET", "/analytics/summary", params={"from": "2026-03-09", "to": "2026-03-01"}
    )

    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["field"] == "from"


def test_not_a_date_is_refused(loaded: Account) -> None:
    response = loaded.call("GET", "/analytics/summary", params={"from": "yesterday"})

    assert response.status_code == 422


def test_monthly_trend(loaded: Account) -> None:
    points = get(loaded, "revenue-trend", interval="month")["points"]

    assert [(p["period"], D(p["revenue"]), D(p["units"]), p["lines"]) for p in points] == [
        ("2026-03-01", D("1096.50"), 20, 5),
        ("2026-04-01", D("101.25"), 5, 1),
    ]


def test_weekly_trend_starts_on_monday_and_has_no_gaps(loaded: Account) -> None:
    points = get(
        loaded, "revenue-trend", interval="week", **{"from": "2026-03-01", "to": "2026-04-01"}
    )["points"]

    assert [(p["period"], D(p["revenue"])) for p in points] == [
        ("2026-02-23", D("291.50")),  # Sunday 1 March belongs to the week of 23 February
        ("2026-03-02", D("500.00")),  # 100 on Monday and 400 on Sunday 8 March
        ("2026-03-09", D("305.00")),
        ("2026-03-16", D("0.00")),
        ("2026-03-23", D("0.00")),
        ("2026-03-30", D("101.25")),
    ]


def test_daily_trend_fills_days_without_sales(loaded: Account) -> None:
    points = get(
        loaded, "revenue-trend", interval="day", **{"from": "2026-03-01", "to": "2026-03-03"}
    )["points"]

    assert [(p["period"], D(p["revenue"]), p["lines"]) for p in points] == [
        ("2026-03-01", D("291.50"), 2),
        ("2026-03-02", D("100.00"), 1),
        ("2026-03-03", D("0.00"), 0),
    ]


def test_a_daily_chart_over_years_is_refused(loaded: Account) -> None:
    response = loaded.call(
        "GET",
        "/analytics/revenue-trend",
        params={"from": "2020-01-01", "to": "2026-01-01", "interval": "day"},
    )

    assert response.status_code == 422


def test_top_products_by_revenue_and_by_units(loaded: Account) -> None:
    by_revenue = get(loaded, "top-products")
    by_units = get(loaded, "top-products", by="units")

    assert [(p["sku"], D(p["revenue"]), D(p["units"]), D(p["share_pct"])) for p in by_revenue] == [
        ("A1", D("700.00"), 7, D("58.4")),
        ("B1", D("396.50"), 13, D("33.1")),
        ("C1", D("101.25"), 5, D("8.5")),
    ]
    assert [p["sku"] for p in by_units] == ["B1", "A1", "C1"]
    assert [p["sku"] for p in get(loaded, "top-products", limit=1)] == ["A1"]


def test_top_products_respect_the_date_range(loaded: Account) -> None:
    rows = get(loaded, "top-products", **{"from": "2026-04-01"})

    assert [(p["sku"], D(p["revenue"]), D(p["share_pct"])) for p in rows] == [
        ("C1", D("101.25"), D("100.0"))
    ]


def test_revenue_by_category(loaded: Account) -> None:
    rows = get(loaded, "revenue-by-category")

    assert [(c["category"], D(c["revenue"]), D(c["units"]), D(c["share_pct"])) for c in rows] == [
        ("Staples", D("801.25"), 12, D("66.9")),
        ("Care", D("396.50"), 13, D("33.1")),
    ]


def test_inventory_status_and_cover(loaded: Account) -> None:
    assert upload(loaded, "inventory", INVENTORY_CSV).status_code == 201

    summary = get(loaded, "inventory/summary")
    items = get(loaded, "inventory/items")

    assert summary["as_of"] == "2026-03-10"
    assert summary["products_tracked"] == 4
    assert D(summary["units_on_hand"]) == 72  # 14 + 0 + 8 + 50
    assert D(summary["stock_value"]) == D("1230.00")  # 14 x 70 + 0 x 20 + 50 x 5
    assert summary["products_without_cost"] == 1
    assert (summary["out_of_stock"], summary["low_stock"], summary["in_stock"]) == (1, 1, 2)

    # Most urgent first: out of stock, low, then fewest days of cover (no sales sorts last)
    assert [(i["sku"], i["status"]) for i in items] == [
        ("B1", "out_of_stock"),
        ("C1", "low_stock"),
        ("A1", "in_stock"),
        ("D1", "in_stock"),
    ]
    by_sku = {i["sku"]: i for i in items}
    # A1 sold 7 in the 30 days to 10 March: 7 / 30 a day, 14 / (7 / 30) = 60 days
    assert D(by_sku["A1"]["average_daily_sales"]) == D("0.233")
    assert D(by_sku["A1"]["days_of_cover"]) == D("60.0")
    assert D(by_sku["A1"]["stock_value"]) == D("980.00")
    assert D(by_sku["B1"]["days_of_cover"]) == D("0.0")
    # C1 sold nothing before 10 March (its only sale is on 1 April)
    assert D(by_sku["C1"]["average_daily_sales"]) == 0
    assert by_sku["C1"]["days_of_cover"] is None and by_sku["C1"]["stock_value"] is None
    assert by_sku["D1"]["days_of_cover"] is None and by_sku["D1"]["reorder_level"] is None


def test_inventory_uses_the_newest_count_unless_asked_for_a_day(loaded: Account) -> None:
    assert upload(loaded, "inventory", INVENTORY_CSV).status_code == 201
    assert upload(loaded, "inventory", INVENTORY_LATER_CSV).status_code == 201

    now = {i["sku"]: i for i in get(loaded, "inventory/items")}
    then = {i["sku"]: i for i in get(loaded, "inventory/items", as_of="2026-03-10")}

    assert D(now["A1"]["quantity_on_hand"]) == 3 and now["A1"]["status"] == "low_stock"
    assert now["A1"]["as_of"] == "2026-03-20"
    # 3 in stock, 7 sold in the 30 days to 20 March: 3 x 30 / 7 = 12.857
    assert D(now["A1"]["days_of_cover"]) == D("12.9")
    assert D(now["B1"]["quantity_on_hand"]) == 0  # the older count still stands for B1
    assert D(then["A1"]["quantity_on_hand"]) == 14 and then["A1"]["status"] == "in_stock"
    assert get(loaded, "inventory/summary", as_of="2026-03-01")["products_tracked"] == 0


def test_inventory_can_be_filtered_and_paged(loaded: Account) -> None:
    assert upload(loaded, "inventory", INVENTORY_CSV).status_code == 201

    assert [i["sku"] for i in get(loaded, "inventory/items", status="in_stock")] == ["A1", "D1"]
    assert [i["sku"] for i in get(loaded, "inventory/items", limit=1, offset=1)] == ["C1"]
    assert (
        loaded.call("GET", "/analytics/inventory/items", params={"status": "x"}).status_code == 422
    )


def test_viewers_can_read_analytics(loaded: Account, viewer_a: Account) -> None:
    assert D(get(viewer_a, "summary")["revenue"]) == D("1197.75")


def test_analytics_need_a_signed_in_user(client) -> None:
    for path in ("summary", "revenue-trend", "top-products", "inventory/items"):
        assert client.get(f"/api/v1/analytics/{path}").status_code == 401
