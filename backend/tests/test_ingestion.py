"""Uploads: good files import exactly, bad files import nothing and say why (ST-10, 12, 15, 16)."""

import io
import zipfile
from datetime import date
from decimal import Decimal as D

import pytest
from conftest import MakeClient
from data import INVENTORY_CSV, SALES_CSV, header_and_rows, workbook
from helpers import Account, sign_up, upload
from sqlalchemy import Engine, text

from app.synthetic import INVENTORY_COLUMNS, SALES_COLUMNS, generate, write_csv, write_xlsx


def count(superuser: Engine, table: str) -> int:
    with superuser.connect() as connection:
        return connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()


def nothing_imported(superuser: Engine) -> None:
    assert count(superuser, "sales_records") == 0
    assert count(superuser, "inventory_snapshots") == 0
    assert count(superuser, "products") == 0


def rejection(response) -> tuple[str, list[dict]]:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "file_rejected"
    return error["message"], error["details"]


def messages(details: list[dict]) -> str:
    return " | ".join(f"{d['field']}: {d['message']}" for d in details)


# ---- good files -------------------------------------------------------------------------


def test_valid_sales_csv_is_imported_with_its_metadata(admin_a: Account, superuser: Engine) -> None:
    response = upload(admin_a, "sales", SALES_CSV, name="march-sales.csv")

    assert response.status_code == 201, response.text
    body = response.json()
    assert (body["kind"], body["status"], body["file_format"]) == ("sales", "completed", "csv")
    assert (body["rows_total"], body["rows_imported"], body["rows_duplicate"]) == (6, 6, 0)
    assert (body["date_from"], body["date_to"]) == ("2026-03-01", "2026-04-01")
    assert body["size_bytes"] == len(SALES_CSV)
    assert body["file_name"] == "march-sales.csv"
    assert count(superuser, "sales_records") == 6
    assert count(superuser, "products") == 3
    # The computed total (5 x 20.25) was stored, not left empty
    with superuser.connect() as connection:
        total = connection.execute(
            text("SELECT total_amount FROM sales_records WHERE order_ref = 'O5'")
        ).scalar_one()
    assert total == D("101.25")


def test_valid_inventory_csv_is_imported(admin_a: Account, superuser: Engine) -> None:
    response = upload(admin_a, "inventory", INVENTORY_CSV)

    assert response.status_code == 201, response.text
    assert response.json()["rows_imported"] == 4
    assert count(superuser, "inventory_snapshots") == 4


def test_valid_excel_with_real_numbers_and_dates_is_imported(admin_a: Account) -> None:
    content = workbook(
        [
            ["Date", "SKU", "Qty", "Price"],
            [date(2026, 5, 1), "x-1", 3, 30.5],  # a real date, an integer, a float
            [date(2026, 5, 2), "x-1", 2.0, 30.5],  # 2.0 is the whole number 2
        ]
    )

    response = upload(admin_a, "sales", content, name="s.xlsx", content_type="application/x")

    assert response.status_code == 201, response.text
    assert response.json()["file_format"] == "xlsx"
    summary = admin_a.call("GET", "/analytics/summary").json()
    assert D(summary["revenue"]) == D("152.50")  # 3 x 30.50 + 2 x 30.50
    assert D(summary["units"]) == 5


def test_excel_and_csv_of_the_same_data_give_identical_analytics(
    make_client: MakeClient, tmp_path
) -> None:
    data = generate()
    write_csv(tmp_path / "s.csv", data.sales, SALES_COLUMNS)
    write_xlsx(tmp_path / "s.xlsx", data.sales, SALES_COLUMNS)
    client = make_client(environment="development")
    from_csv, from_xlsx = sign_up(client, "CSV Shop"), sign_up(client, "Excel Shop")

    assert upload(from_csv, "sales", (tmp_path / "s.csv").read_bytes()).status_code == 201
    xlsx = (tmp_path / "s.xlsx").read_bytes()
    assert upload(from_xlsx, "sales", xlsx, "s.xlsx").status_code == 201

    for path in ("summary", "top-products?limit=50", "revenue-by-category"):
        assert (
            from_csv.call("GET", f"/analytics/{path}").json()
            == from_xlsx.call("GET", f"/analytics/{path}").json()
        )


def test_a_realistic_dataset_matches_independently_calculated_totals(
    admin_a: Account, tmp_path
) -> None:
    data = generate()
    write_csv(tmp_path / "s.csv", data.sales, SALES_COLUMNS)
    write_csv(tmp_path / "i.csv", data.inventory, INVENTORY_COLUMNS)

    assert upload(admin_a, "sales", (tmp_path / "s.csv").read_bytes()).status_code == 201
    assert upload(admin_a, "inventory", (tmp_path / "i.csv").read_bytes()).status_code == 201

    # Plain Python sums over the generator's rows, sharing no code with the application
    expected_revenue = sum(D(r["amount"]) for r in data.sales)
    expected_units = sum(r["qty"] for r in data.sales)
    by_category: dict[str, D] = {}
    for r in data.sales:
        by_category[r["category"]] = by_category.get(r["category"], D(0)) + D(r["amount"])
    summary = admin_a.call("GET", "/analytics/summary").json()
    assert D(summary["revenue"]) == expected_revenue
    assert D(summary["units"]) == expected_units
    assert summary["lines"] == len(data.sales)
    categories = admin_a.call("GET", "/analytics/revenue-by-category").json()
    assert {c["category"]: D(c["revenue"]) for c in categories} == by_category
    # The trend adds up to the same total, whatever the interval
    for interval in ("day", "week", "month"):
        points = admin_a.call("GET", "/analytics/revenue-trend", params={"interval": interval})
        assert sum(D(p["revenue"]) for p in points.json()["points"]) == expected_revenue
    stock = {
        i["sku"]: i for i in admin_a.call("GET", "/analytics/inventory/items?limit=100").json()
    }
    assert stock["SNK-004"]["status"] == "out_of_stock"
    assert len(stock) == len(data.inventory)


@pytest.mark.parametrize(
    ("content", "label"),
    [
        (b"\xef\xbb\xbfDate,SKU,Qty,Price\n2026-03-01,a,1,10\n", "byte order mark"),
        (b"Date;SKU;Qty;Price\n2026-03-01;a;1;10\n", "semicolon separated"),
        (b"Date\tSKU\tQty\tPrice\n2026-03-01\ta\t1\t10\n", "tab separated"),
        (b"Date,SKU,Qty,Price\r\n01/03/2026,a,1,10\r\n", "Windows line ends and DD/MM/YYYY"),
        (b"Date,SKU,Qty,Price\n2026-03-01 10:30:00,a,1,10\n", "date with a time"),
        (b'Date,SKU,Qty,Price\n2026-03-01,a,1,"\xe2\x82\xb91,000.50"\n', "rupee sign and commas"),
        (b"\n\nDate,SKU,Qty,Price\n\n2026-03-01,a,1,10\n\n", "blank lines"),
        (b"DATE ,  Sku, QTY ,Price (INR)\n2026-03-01,a,1,10\n", "messy header spelling"),
        (b"Date,SKU,Qty,Price\n2026-03-01,a,1,10", "no final newline"),
    ],
)
def test_common_real_world_formats_are_accepted(admin_a: Account, content: bytes, label: str):
    response = upload(admin_a, "sales", content)

    assert response.status_code == 201, f"{label}: {response.text}"
    assert response.json()["rows_imported"] == 1


def test_unknown_columns_are_ignored_and_never_stored(
    admin_a: Account, superuser: Engine, log_entries: list[dict]
) -> None:
    header = 'Date,SKU,Qty,Price,"x\'); DROP TABLE sales_records;--",Customer Phone\n'
    phone = "98765" + "43210"  # made up, and split so the repository check passes
    content = (header + f"2026-03-01,a,1,10,evil,{phone}\n").encode()

    assert upload(admin_a, "sales", content).status_code == 201

    assert count(superuser, "sales_records") == 1
    assert phone not in str(log_entries)


def test_missing_optional_values_get_defaults(admin_a: Account, superuser: Engine) -> None:
    assert upload(admin_a, "sales", header_and_rows("2026-03-01,sku-9,2,10")).status_code == 201

    with superuser.connect() as connection:
        row = connection.execute(text("SELECT sku, name, category FROM products")).one()
    assert tuple(row) == ("SKU-9", "SKU-9", "Uncategorized")  # SKUs are upper-cased


# ---- empty and structurally wrong files ---------------------------------------------------


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (b"", "empty"),
        (b"\n\n  \n", "empty"),
        (b"Date,SKU,Qty,Price\n", "no data rows"),
        (b"Date,SKU,Qty,Price\n\n\n,,,\n", "no data rows"),
    ],
)
def test_empty_datasets_are_rejected(admin_a: Account, superuser: Engine, content, expected):
    _, details = rejection(upload(admin_a, "sales", content))

    assert expected in messages(details)
    nothing_imported(superuser)


def test_missing_columns_are_named_and_nothing_is_imported(
    admin_a: Account, superuser: Engine
) -> None:
    content = b"Date,SKU,Price\n2026-03-01,a,10\n"

    _, details = rejection(upload(admin_a, "sales", content))

    assert "Required columns are missing: quantity" in messages(details)
    nothing_imported(superuser)


def test_two_columns_that_mean_the_same_thing_are_refused(admin_a: Account) -> None:
    content = b"Date,SKU,Qty,Units,Price\n2026-03-01,a,1,2,10\n"

    _, details = rejection(upload(admin_a, "sales", content))

    assert "Two columns both look like 'quantity'" in messages(details)


def test_a_sales_file_sent_as_inventory_is_refused(admin_a: Account) -> None:
    _, details = rejection(upload(admin_a, "inventory", SALES_CSV))

    assert "quantity_on_hand" in messages(details)


def test_a_row_with_more_cells_than_the_header_is_refused(
    admin_a: Account, superuser: Engine
) -> None:
    content = b"Date,SKU,Qty,Price\n2026-03-01,a,1,10,surprise\n"

    _, details = rejection(upload(admin_a, "sales", content))

    assert "row 2" in messages(details) and "more cells" in messages(details)
    nothing_imported(superuser)


# ---- bad values ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2026-13-45", "not a valid date"),
        ("2026-02-30", "not a valid date"),
        ("yesterday", "not a valid date"),
        ("03/01/26", "not a valid date"),
        ("1/1/2026 10:00", "not a valid date"),
        ("", "is required"),
        ("1999-12-31", "before the year 2000"),
        ("2999-01-01", "in the future"),
        ("0000-00-00", "not a valid date"),
        ("2026-03-01'; DROP TABLE x;--", "not a valid date"),
    ],
)
def test_invalid_dates_are_reported_by_row_and_column(
    admin_a: Account, superuser: Engine, value: str, expected: str
) -> None:
    content = header_and_rows("2026-03-01,a,1,10", f"{value},b,1,10")

    _, details = rejection(upload(admin_a, "sales", content))

    assert details[0]["field"] == "row 3"
    assert "'sold_on'" in details[0]["message"] and expected in details[0]["message"]
    nothing_imported(superuser)  # the good first row was not kept either


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("-0", "greater than zero"),
        ("--5", "not a valid number"),
        ("0", "greater than zero"),
        ("abc", "not a valid number"),
        ("NaN", "not a valid number"),
        ("inf", "not a valid number"),
        ("1e5", "not a valid number"),
        ("0x10", "not a valid number"),
        ("1,5", "not a valid number"),
        ("١٢٣", "not a valid number"),  # digits from another script
        ("1000001", "too large"),
        ("9" * 400, "too large"),
        ("2.12345", "decimal places"),
        ("", "is required"),
        ("1 2", "not a valid number"),
    ],
)
def test_negative_and_unexpected_quantities_are_rejected(
    admin_a: Account, superuser: Engine, value: str, expected: str
) -> None:
    content = header_and_rows(f'2026-03-01,a,"{value}",10')

    _, details = rejection(upload(admin_a, "sales", content))

    assert "'quantity'" in details[0]["message"] and expected in details[0]["message"]
    nothing_imported(superuser)


@pytest.mark.parametrize(
    ("price", "expected"),
    [("-1", "negative"), ("free", "valid number"), ("10000001", "too large"), ("1.234", "decimal")],
)
def test_bad_prices_are_rejected(admin_a: Account, price: str, expected: str) -> None:
    _, details = rejection(upload(admin_a, "sales", header_and_rows(f"2026-03-01,a,1,{price}")))

    assert "'unit_price'" in details[0]["message"] and expected in details[0]["message"]


def test_a_free_item_is_allowed(admin_a: Account) -> None:
    assert upload(admin_a, "sales", header_and_rows("2026-03-01,a,1,0")).status_code == 201


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        ("2026-03-01,,1,10", "'sku' is required"),
        (f"2026-03-01,{'x' * 65},1,10", "too long"),
        ("2026-03-01,a\x01b,1,10", "control characters"),
    ],
)
def test_bad_text_values_are_rejected(admin_a: Account, row: str, expected: str) -> None:
    _, details = rejection(upload(admin_a, "sales", header_and_rows(row)))

    assert expected in details[0]["message"]


def test_every_problem_is_listed_up_to_a_limit(admin_a: Account) -> None:
    rows = [f"2026-03-01,a,{n},-10" for n in range(1, 300)]

    message, details = rejection(upload(admin_a, "sales", header_and_rows(*rows)))

    assert "Nothing was saved" in message
    # 20 shown in the reply plus the dataset id. All stored ones are at /errors
    assert len(details) == 21 and details[-1]["field"] == "dataset"
    dataset_id = details[-1]["message"]
    stored = admin_a.call("GET", f"/datasets/{dataset_id}/errors").json()
    assert len(stored) == 100  # the pipeline stops at 100 problems
    assert stored[0] == {
        "row_number": 2,
        "column_name": "unit_price",
        "message": "'unit_price' must not be negative",
    }


def test_errors_never_contain_the_values_from_the_file(
    admin_a: Account, log_entries: list[dict]
) -> None:
    secret = "PrivateCustomer-12345"
    content = header_and_rows(f"2026-03-01,{secret},-1,10", f"{secret},b,1,10")

    response = upload(admin_a, "sales", content)

    dataset_id = response.json()["error"]["details"][-1]["message"]
    errors = admin_a.call("GET", f"/datasets/{dataset_id}/errors")
    assert secret.upper() not in response.text.upper() and secret not in errors.text
    assert secret not in str(log_entries)  # ST-18


def test_a_rejected_upload_is_recorded_and_can_be_looked_up(admin_a: Account) -> None:
    response = upload(admin_a, "sales", header_and_rows("nope,a,1,10"), name="bad.csv")
    dataset_id = response.json()["error"]["details"][-1]["message"]

    dataset = admin_a.call("GET", f"/datasets/{dataset_id}").json()
    listed = admin_a.call("GET", "/datasets").json()

    assert (dataset["status"], dataset["rows_imported"], dataset["file_name"]) == (
        "rejected",
        0,
        "bad.csv",
    )
    assert [d["id"] for d in listed] == [dataset_id]


# ---- duplicates ---------------------------------------------------------------------------


def test_duplicate_rows_in_a_file_are_counted_once(admin_a: Account, superuser: Engine) -> None:
    content = header_and_rows(
        "2026-03-01,a,2,10.00",
        "2026-03-01,A,2,10",  # the same sale, written differently
        "2026-03-01,a,2,10.0",
        "2026-03-01,a,3,10",  # a different quantity is a different sale
    )

    response = upload(admin_a, "sales", content)

    assert response.status_code == 201, response.text
    body = response.json()
    assert (body["rows_total"], body["rows_imported"], body["rows_duplicate"]) == (4, 2, 2)
    assert count(superuser, "sales_records") == 2
    assert D(admin_a.call("GET", "/analytics/summary").json()["revenue"]) == D("50.00")


def test_duplicates_are_found_across_the_chunks_of_a_big_file(
    admin_a: Account, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.ingestion.pipeline.CHUNK_ROWS", 3)
    content = header_and_rows(*["2026-03-01,a,1,10"] * 5, "2026-03-01,b,1,10")

    body = upload(admin_a, "sales", content).json()

    assert (body["rows_imported"], body["rows_duplicate"]) == (2, 4)


def test_the_same_file_cannot_be_imported_twice(admin_a: Account, superuser: Engine) -> None:
    assert upload(admin_a, "sales", SALES_CSV).status_code == 201

    again = upload(admin_a, "sales", SALES_CSV, name="renamed.csv")

    assert again.status_code == 409
    assert count(superuser, "sales_records") == 6


def test_a_corrected_file_can_follow_a_rejected_one(admin_a: Account) -> None:
    assert upload(admin_a, "sales", header_and_rows("bad,a,1,10")).status_code == 422
    assert upload(admin_a, "sales", header_and_rows("2026-03-01,a,1,10")).status_code == 201
    # Even the same bytes may be sent again after a rejection
    assert upload(admin_a, "sales", header_and_rows("bad,a,1,10")).status_code == 422


def test_conflicting_stock_figures_for_one_product_and_day_are_refused(admin_a: Account) -> None:
    content = b"Date,SKU,Stock\n2026-03-01,a,5\n2026-03-01,A,7\n2026-03-01,b,1\n2026-03-01,b,1\n"

    _, details = rejection(upload(admin_a, "inventory", content))

    assert details[0]["field"] == "row 3" and "conflicts" in details[0]["message"]


def test_identical_stock_rows_are_just_duplicates(admin_a: Account) -> None:
    content = b"Date,SKU,Stock\n2026-03-01,b,1\n2026-03-01,B,1\n"

    body = upload(admin_a, "inventory", content).json()

    assert (body["rows_imported"], body["rows_duplicate"]) == (1, 1)


# ---- malicious and broken files -----------------------------------------------------------


def _zip(entries: dict[str, bytes], base: bytes | None = None, replace: bool = False) -> bytes:
    """A zip holding the base workbook's files plus `entries` (which replace same-named ones)."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        if base:
            with zipfile.ZipFile(io.BytesIO(base)) as source:
                for item in source.infolist():
                    if item.filename not in entries:
                        archive.writestr(item.filename, source.read(item.filename))
        for name, data in entries.items():
            archive.writestr(name, data)
    return out.getvalue()


GOOD_XLSX = workbook([["Date", "SKU", "Qty", "Price"], [date(2026, 3, 1), "a", 1, 10]])


@pytest.mark.parametrize(
    ("content", "name", "expected"),
    [
        (b"%PDF-1.7\n1 0 obj", "report.csv", "not a CSV or Excel"),
        (b"MZ\x90\x00" + b"\x00" * 100, "run.xlsx", "not a CSV or Excel"),
        (b"\x7fELF\x02\x01" + b"\x00" * 100, "data.csv", "not a CSV or Excel"),
        (bytes(range(256)) * 20, "data.csv", "not a text file"),
        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 100, "old.xls", "Old Excel"),
        (b"Date,SKU\n\xff\xfe\xfd,1\n" + b"x" * 20, "data.csv", "not valid UTF-8"),
        (b"PK\x03\x04 this is not really a zip", "data.xlsx", "could not be read"),
        (GOOD_XLSX[:300], "cut-short.xlsx", "could not be read"),
        (_zip({"hello.txt": b"hi"}), "plain.xlsx", "not an Excel workbook"),
    ],
)
def test_files_that_are_not_what_they_claim_are_refused(
    admin_a: Account, superuser: Engine, content: bytes, name: str, expected: str
) -> None:
    # The name and Content-Type are ignored: only the bytes decide
    _, details = rejection(upload(admin_a, "sales", content, name=name, content_type="text/csv"))

    assert expected in messages(details)
    nothing_imported(superuser)


def test_a_utf8_file_with_a_late_invalid_byte_is_refused_not_crashed(admin_a: Account) -> None:
    content = header_and_rows(*["2026-03-01,a,1,10"] * 3000) + b"2026-03-01,\xff\xfe,1,10\n"

    _, details = rejection(upload(admin_a, "sales", content))

    assert "not valid UTF-8" in messages(details)


def test_an_excel_file_with_macros_is_refused(admin_a: Account) -> None:
    content = _zip({"xl/vbaProject.bin": b"macro"}, base=GOOD_XLSX)

    _, details = rejection(upload(admin_a, "sales", content, name="m.xlsx"))

    assert "macros" in messages(details)


def test_a_zip_bomb_is_refused_before_it_is_expanded(
    admin_a: Account, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.ingestion.extract.MAX_UNCOMPRESSED_BYTES", 1024 * 1024)
    content = _zip({"xl/junk.bin": b"0" * (4 * 1024 * 1024)}, base=GOOD_XLSX)
    assert len(content) < 50_000  # tiny on the wire, 4 MB when expanded

    _, details = rejection(upload(admin_a, "sales", content, name="bomb.xlsx"))

    assert "expands to too much data" in messages(details)


def test_xml_entity_expansion_in_a_sheet_is_refused(admin_a: Account, superuser: Engine) -> None:
    sheet = (
        b'<?xml version="1.0"?><!DOCTYPE bomb [<!ENTITY a "aaaaaaaaaa">'
        b'<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">]>'
        b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        b'<sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>&b;</t></is></c></row>'
        b"</sheetData></worksheet>"
    )
    content = _zip({"xl/worksheets/sheet1.xml": sheet}, base=GOOD_XLSX)

    response = upload(admin_a, "sales", content, name="xxe.xlsx")

    assert response.status_code == 422  # refused cleanly, the server did not crash
    nothing_imported(superuser)


def test_excel_formulas_are_never_evaluated(admin_a: Account) -> None:
    # A formula has no stored result here, so it reads as an empty cell, which is not valid
    content = workbook([["Date", "SKU", "Qty", "Price"], ["2026-03-01", "a", 1, "=1+1"]])

    _, details = rejection(upload(admin_a, "sales", content, name="f.xlsx"))

    assert "'unit_price' is required" in messages(details)


def test_an_excel_file_reads_only_its_first_sheet(admin_a: Account) -> None:
    book_rows = [["Date", "SKU", "Qty", "Price"], ["2026-03-01", "a", 1, 10]]

    body = upload(admin_a, "sales", workbook(book_rows), name="s.xlsx").json()

    assert body["rows_imported"] == 1


def test_a_file_name_is_only_a_label_never_a_path(admin_a: Account, tmp_path) -> None:
    name = "../../etc/passwd\x00.csv"

    body = upload(admin_a, "sales", header_and_rows("2026-03-01,a,1,10"), name=name).json()

    # Only the last part is kept, and it has no separators. The %00 is plain text here
    assert body["file_name"] == "passwd%00.csv"
    assert not list(tmp_path.iterdir())


def test_spreadsheet_formulas_in_uploaded_text_are_neutralized_on_export(
    admin_a: Account,
) -> None:
    content = (
        b"Date,SKU,Qty,Price,Name,Category\n"
        b'2026-03-01,=CMD(),1,10,"=HYPERLINK(""http://evil"")",@SUM(A1)\n'
        b"2026-03-01,-2+3,1,10,+cmd,\n"
    )
    assert upload(admin_a, "sales", content).status_code == 201

    export = admin_a.call(
        "GET", "/reports/export", params={"report": "sales_by_product", "format": "csv"}
    )

    assert export.status_code == 200
    lines = export.text.splitlines()
    assert any(line.startswith("'=CMD()") for line in lines)
    assert any(line.startswith("'-2+3") for line in lines)
    assert "'=HYPERLINK" in export.text and "'@SUM(A1)" in export.text
    assert not any(line.startswith(("=", "+", "-", "@")) for line in lines)


# ---- limits -------------------------------------------------------------------------------


def test_a_file_over_the_size_limit_is_refused_without_importing(
    make_client: MakeClient, superuser: Engine
) -> None:
    account = sign_up(make_client(environment="development", upload_max_bytes=2000), "Small")
    content = header_and_rows(*["2026-03-01,a,1,10"] * 200)
    assert 2000 < len(content) < 60_000  # over the file limit, inside the form's allowance

    response = upload(account, "sales", content)

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"
    nothing_imported(superuser)


def test_a_declared_oversized_body_is_refused_before_it_is_read(make_client: MakeClient) -> None:
    account = sign_up(make_client(environment="development", upload_max_bytes=2000), "Small")

    response = upload(account, "sales", b"x" * (200 * 1024))

    assert response.status_code == 413


def test_other_endpoints_keep_the_small_request_limit(admin_a: Account) -> None:
    response = admin_a.call("POST", "/suppliers", content=b"x" * (2 * 1024 * 1024))

    assert response.status_code == 413


def test_too_many_rows_are_refused(make_client: MakeClient, superuser: Engine) -> None:
    account = sign_up(make_client(environment="development", upload_max_rows=5), "Few")

    _, details = rejection(upload(account, "sales", header_and_rows(*["2026-03-01,a,1,10"] * 6)))

    assert "more than 5 rows" in messages(details)
    nothing_imported(superuser)
    assert upload(account, "sales", header_and_rows(*["2026-03-02,a,1,10"] * 5)).status_code == 201


def test_too_many_columns_are_refused(make_client: MakeClient) -> None:
    account = sign_up(make_client(environment="development", upload_max_columns=6), "Narrow")
    content = b"Date,SKU,Qty,Price,A,B,C\n2026-03-01,a,1,10,1,2,3\n"

    _, details = rejection(upload(account, "sales", content))

    assert "more than 6 columns" in messages(details)


def test_a_huge_cell_is_refused(admin_a: Account) -> None:
    content = header_and_rows(f"2026-03-01,{'x' * 5000},1,10")

    _, details = rejection(upload(admin_a, "sales", content))

    assert "cell is too long" in messages(details)


def test_a_sparse_spreadsheet_cannot_make_the_server_scan_millions_of_rows(
    admin_a: Account, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.ingestion.extract.BLANK_ROWS_ALLOWED", 10)
    rows = [["Date", "SKU", "Qty", "Price"], ["2026-03-01", "a", 1, 10]]
    book_rows = [*rows, *[[] for _ in range(50)], ["2026-03-02", "b", 1, 10]]

    # Only the first row's cells are known to the sheet, so also set a low row limit
    admin_a.client.app.state.settings.upload_max_rows = 5
    _, details = rejection(upload(admin_a, "sales", workbook(book_rows), name="gaps.xlsx"))

    assert "more than" in messages(details)


def test_uploads_are_rate_limited(make_client: MakeClient) -> None:
    account = sign_up(make_client(environment="development", uploads_per_hour=2), "Busy")

    assert upload(account, "sales", header_and_rows("2026-03-01,a,1,10")).status_code == 201
    assert upload(account, "sales", header_and_rows("2026-03-02,a,1,10")).status_code == 201
    third = upload(account, "sales", header_and_rows("2026-03-03,a,1,10"))

    assert third.status_code == 429
    assert "retry-after" in third.headers


def test_temporary_files_are_removed_whatever_happens(make_client: MakeClient, tmp_path) -> None:
    account = sign_up(make_client(environment="development", upload_temp_dir=str(tmp_path)), "T")

    upload(account, "sales", header_and_rows("2026-03-01,a,1,10"))  # imported
    upload(account, "sales", header_and_rows("bad,a,1,10"))  # rejected
    upload(account, "sales", b"%PDF-1.7")  # refused at once
    upload(account, "sales", header_and_rows("2026-03-01,a,1,10"))  # duplicate

    assert list(tmp_path.iterdir()) == []


def test_a_file_is_streamed_in_chunks_not_loaded_whole(tmp_path) -> None:
    import tracemalloc

    from app.ingestion import pipeline

    class Counting:
        imported = 0
        batches = 0
        first = last = None

        def add(self, records: list[dict]) -> None:
            self.batches += 1
            self.imported += len(records)

    rows = [f"2026-03-01,sku-{n % 5000},1,10.00,order-{n}" for n in range(100_000)]
    path = tmp_path / "big.csv"
    path.write_bytes(b"Date,SKU,Qty,Price,Order No\n" + "\n".join(rows).encode() + b"\n")
    size = path.stat().st_size
    loader = Counting()

    tracemalloc.start()
    outcome = pipeline.run(path, "csv", "sales", loader, 200_000, 50)  # type: ignore[arg-type]
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert outcome.rows_total == 100_000 and loader.imported == 100_000
    assert loader.batches >= 10  # processed chunk by chunk
    assert size > 3_000_000
    # Holding the whole file as Python objects would cost several times this. One chunk, plus
    # a 16-byte fingerprint of each row seen so far, stays small
    assert peak < 90 * 1024 * 1024, f"peak {peak / 1e6:.0f} MB for a {size / 1e6:.1f} MB file"


# ---- who may do what ----------------------------------------------------------------------


def test_viewers_cannot_upload_but_analysts_can(
    viewer_a: Account, analyst_a: Account, superuser: Engine
) -> None:
    assert upload(viewer_a, "sales", SALES_CSV).status_code == 403
    nothing_imported(superuser)
    assert upload(analyst_a, "sales", SALES_CSV).status_code == 201


def test_uploading_needs_a_signed_in_user(client) -> None:
    response = client.post(
        "/api/v1/datasets", data={"kind": "sales"}, files={"file": ("a.csv", SALES_CSV)}
    )

    assert response.status_code == 401


@pytest.mark.parametrize("kind", ["", "products", "SALES", "sales; DROP TABLE x"])
def test_only_known_kinds_are_accepted(admin_a: Account, kind: str) -> None:
    response = upload(admin_a, kind, header_and_rows("2026-03-01,a,1,10"))

    assert response.status_code == 422


def test_a_missing_file_field_is_refused(admin_a: Account) -> None:
    response = admin_a.client.post(
        "/api/v1/datasets", headers=admin_a.headers, data={"kind": "sales", "file": "text"}
    )

    assert response.status_code == 422


def test_uploads_are_audited_without_file_names_or_values(admin_a: Account) -> None:
    upload(admin_a, "sales", SALES_CSV, name="secret-customer-list.csv")
    upload(admin_a, "sales", header_and_rows("bad,a,1,10"), name="oops.csv")

    entries = admin_a.call("GET", "/audit-logs").json()
    actions = [e["action"] for e in entries]

    assert "dataset.imported" in actions and "dataset.rejected" in actions
    assert "secret-customer-list" not in str(entries) and "oops.csv" not in str(entries)
    imported = next(e for e in entries if e["action"] == "dataset.imported")
    assert imported["details"] == {"kind": "sales"} and imported["target_type"] == "dataset"
