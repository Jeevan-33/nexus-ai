"""Legitimate figures that must be accepted, and hostile or unlucky inputs that must not crash."""

import io
from datetime import timedelta
from decimal import Decimal as D

import pytest
from data import header_and_rows
from helpers import Account, upload
from openpyxl import load_workbook
from sqlalchemy import Engine, text

from app.ingestion.extract import _text


def revenue(account: Account) -> D:
    return D(account.call("GET", "/analytics/summary").json()["revenue"])


@pytest.mark.parametrize(
    ("written", "value"),
    [("1,25,000.50", "125000.50"), ("1,00,00,000", "10000000"), ("125,000", "125000")],
)
def test_indian_and_western_digit_grouping_are_accepted(
    admin_a: Account, written: str, value: str
) -> None:
    response = upload(admin_a, "sales", header_and_rows(f'2026-03-01,a,1,"{written}"'))

    assert response.status_code == 201, response.text
    assert revenue(admin_a) == D(value)


@pytest.mark.parametrize("written", ["1,2", "12,34", "1,0000", "1,000,00"])
def test_commas_in_the_wrong_places_are_still_refused(admin_a: Account, written: str) -> None:
    response = upload(admin_a, "sales", header_and_rows(f'2026-03-01,a,1,"{written}"'))

    assert response.status_code == 422, response.text


@pytest.mark.parametrize(
    ("stored", "read"),
    [(0.1 + 0.2, "0.3"), (91.50000000000001, "91.5"), (19.99, "19.99"), (2.0, "2")],
)
def test_excel_floating_point_noise_is_not_an_error(stored: float, read: str) -> None:
    # Excel writes 17 digits into the file but shows 15. We read what the person sees
    assert _text(stored) == read


def test_a_total_too_large_to_store_is_reported_on_its_row(admin_a: Account) -> None:
    response = upload(admin_a, "sales", header_and_rows("2026-03-01,a,1000000,10000000"))

    assert response.status_code == 422, response.text
    first = response.json()["error"]["details"][0]
    assert first == {"field": "row 2", "message": "'total_amount' is too large"}


@pytest.mark.parametrize(
    "path",
    [
        "/analytics/revenue-trend?from=2026-01-01&to=9999-12-31&interval=month",
        "/analytics/revenue-trend?from=0001-01-01&to=2026-01-01&interval=week",
        "/analytics/summary?from=0001-01-01&to=2026-01-01",
        "/analytics/summary?from=9999-12-31",
        "/analytics/top-products?to=9999-12-31",
        "/reports/export?report=sales_by_day&from=0001-01-01",
    ],
)
def test_dates_far_outside_the_data_are_refused_not_crashed(admin_a: Account, path: str) -> None:
    upload(admin_a, "sales", header_and_rows("2026-03-01,a,1,10"))

    response = admin_a.call("GET", path)

    assert response.status_code == 422, response.text


def test_the_full_report_leaves_nothing_out(admin_a: Account) -> None:
    sales = header_and_rows(*[f"2026-03-01,p{n:03d},1,10" for n in range(120)])
    stock = "date,sku,stock\n" + "".join(f"2026-03-01,p{n:03d},5\n" for n in range(120))
    assert upload(admin_a, "sales", sales).status_code == 201
    assert upload(admin_a, "inventory", stock.encode()).status_code == 201

    response = admin_a.call("GET", "/reports/export", params={"report": "full", "format": "xlsx"})

    book = load_workbook(io.BytesIO(response.content), read_only=True)
    assert len(list(book["Sales by product"].iter_rows())) == 121
    assert len(list(book["Inventory status"].iter_rows())) == 121


def test_the_inventory_report_honours_the_end_date(admin_a: Account) -> None:
    for day, stock in (("2026-03-01", 9), ("2026-03-20", 2)):
        content = f"date,sku,stock\n{day},a,{stock}\n".encode()
        assert upload(admin_a, "inventory", content).status_code == 201

    response = admin_a.call(
        "GET", "/reports/export", params={"report": "inventory_status", "to": "2026-03-10"}
    )

    assert response.text.splitlines()[1].split(",")[3:5] == ["2026-03-01", "9.000"]


def test_an_import_cut_off_by_a_crash_does_not_block_the_file_forever(
    admin_a: Account, superuser: Engine
) -> None:
    content = header_and_rows("2026-03-01,a,1,10")
    assert upload(admin_a, "sales", content).status_code == 201
    # What a killed server leaves behind: the record, but none of the rows
    with superuser.begin() as connection:
        connection.execute(text("DELETE FROM sales_records"))
        connection.execute(
            text("UPDATE datasets SET status = 'processing', created_at = now() - :age"),
            {"age": timedelta(hours=1)},
        )

    response = upload(admin_a, "sales", content)

    assert response.status_code == 201, response.text
    statuses = [d["status"] for d in admin_a.call("GET", "/datasets").json()]
    assert statuses == ["completed", "rejected"]


def test_an_import_still_running_is_not_taken_over(admin_a: Account, superuser: Engine) -> None:
    content = header_and_rows("2026-03-01,a,1,10")
    assert upload(admin_a, "sales", content).status_code == 201
    with superuser.begin() as connection:
        connection.execute(text("UPDATE datasets SET status = 'processing'"))

    assert upload(admin_a, "sales", content).status_code == 409


def test_overlapping_sales_files_are_warned_about(admin_a: Account) -> None:
    first = upload(admin_a, "sales", header_and_rows("2026-03-01,a,1,10", "2026-03-31,a,1,10"))
    apart = upload(admin_a, "sales", header_and_rows("2026-04-01,a,1,10"))
    # The same sales in different bytes: the checksum cannot catch this
    again = upload(admin_a, "sales", header_and_rows("2026-03-31,a,1,10.00"))

    assert first.json()["warnings"] == [] and apart.json()["warnings"] == []
    assert again.status_code == 201, again.text
    assert len(again.json()["warnings"]) == 1
    assert "counted twice" in again.json()["warnings"][0]


def test_overlap_warnings_never_look_at_another_organization(
    admin_a: Account, admin_b: Account
) -> None:
    upload(admin_a, "sales", header_and_rows("2026-03-01,a,1,10"))

    response = upload(admin_b, "sales", header_and_rows("2026-03-01,a,1,11"))

    assert response.json()["warnings"] == []
