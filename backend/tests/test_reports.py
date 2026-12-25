"""Report exports: right numbers, right roles, safe files (T-06)."""

import csv
import io
from decimal import Decimal as D

import pytest
from data import INVENTORY_CSV, SALES_CSV
from helpers import Account, upload
from openpyxl import load_workbook


@pytest.fixture
def loaded(admin_a: Account) -> Account:
    assert upload(admin_a, "sales", SALES_CSV).status_code == 201
    assert upload(admin_a, "inventory", INVENTORY_CSV).status_code == 201
    return admin_a


def export(account: Account, report: str, file_format: str = "csv", **params):
    return account.call(
        "GET", "/reports/export", params={"report": report, "format": file_format, **params}
    )


def rows(response) -> list[list[str]]:
    return list(csv.reader(io.StringIO(response.text)))


def test_sales_by_product_csv_matches_the_dashboard(loaded: Account) -> None:
    response = export(loaded, "sales_by_product")

    assert response.status_code == 200
    assert rows(response) == [
        ["SKU", "Product", "Category", "Revenue (INR)", "Units", "Share of revenue (%)"],
        ["A1", "Rice", "Staples", "700.00", "7.000", "58.4"],
        ["B1", "Soap", "Care", "396.50", "13.000", "33.1"],
        ["C1", "Tea", "Staples", "101.25", "5.000", "8.5"],
    ]


def test_sales_by_day_lists_only_days_with_sales_and_honours_the_range(loaded: Account) -> None:
    response = export(loaded, "sales_by_day", **{"from": "2026-03-01", "to": "2026-03-09"})

    assert [r[:2] for r in rows(response)] == [
        ["Date", "Revenue (INR)"],
        ["2026-03-01", "291.50"],
        ["2026-03-02", "100.00"],
        ["2026-03-08", "400.00"],
        ["2026-03-09", "305.00"],
    ]


def test_sales_by_category_and_inventory(loaded: Account) -> None:
    categories = rows(export(loaded, "sales_by_category"))
    stock = rows(export(loaded, "inventory_status"))

    assert categories[1:] == [
        ["Staples", "801.25", "12.000", "66.9"],
        ["Care", "396.50", "13.000", "33.1"],
    ]
    assert [r[0] for r in stock[1:]] == ["B1", "C1", "A1", "D1"]
    a1 = dict(zip(stock[0], stock[3], strict=True))
    assert a1["Status"] == "in_stock" and D(a1["Stock value (INR)"]) == D("980.00")
    assert a1["Days of cover"] == "60.0"
    c1 = dict(zip(stock[0], stock[2], strict=True))
    assert c1["Unit cost (INR)"] == "" and c1["Days of cover"] == ""  # empty, not "None"


def test_csv_is_sent_as_a_download_that_browsers_will_not_reinterpret(loaded: Account) -> None:
    response = export(loaded, "sales_by_category")

    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"] == (
        'attachment; filename="nexus-sales-by-category-start_latest.csv"'
    )
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"


def test_the_excel_report_has_a_sheet_per_table_with_real_numbers(loaded: Account) -> None:
    response = export(loaded, "full", "xlsx")

    assert response.status_code == 200
    assert "spreadsheetml" in response.headers["content-type"]
    book = load_workbook(io.BytesIO(response.content), data_only=True)
    assert book.sheetnames == [
        "Sales by day",
        "Sales by product",
        "Sales by category",
        "Inventory status",
    ]
    products = list(book["Sales by product"].iter_rows(values_only=True))
    assert products[1][:4] == ("A1", "Rice", "Staples", 700)  # a number, not text
    assert sum(r[3] for r in products[1:]) == D("1197.75")


def test_the_full_report_is_excel_only(loaded: Account) -> None:
    response = export(loaded, "full", "csv")

    assert response.status_code == 422


@pytest.mark.parametrize(
    "params",
    [
        {"report": "everything"},
        {"report": "sales_by_day", "format": "pdf"},
        {"report": "sales_by_day; DROP TABLE x"},
        {"report": "sales_by_day", "from": "soon"},
        {},
    ],
)
def test_unknown_reports_and_formats_are_refused(loaded: Account, params: dict) -> None:
    response = loaded.call("GET", "/reports/export", params=params)

    assert response.status_code == 422


def test_viewers_cannot_export_but_analysts_can(
    admin_a: Account, viewer_a: Account, analyst_a: Account
) -> None:
    assert export(viewer_a, "sales_by_day").status_code == 403
    assert export(analyst_a, "sales_by_day").status_code == 200


def test_exports_need_a_signed_in_user(client) -> None:
    assert client.get("/api/v1/reports/export?report=sales_by_day").status_code == 401


def test_an_empty_organization_gets_a_header_only_file(admin_a: Account) -> None:
    response = export(admin_a, "sales_by_product")

    assert response.status_code == 200
    assert len(rows(response)) == 1


def test_exports_are_audited_without_content(loaded: Account) -> None:
    export(loaded, "sales_by_product", "csv")

    entry = next(
        e for e in loaded.call("GET", "/audit-logs").json() if e["action"] == "report.exported"
    )

    assert entry["details"] == {"report": "sales_by_product", "format": "csv"}
