"""Deleting and replacing uploads, returns, repeated rows, and limits that protect the server."""

import io
import zipfile
from decimal import Decimal as D

import pytest
from conftest import MakeClient
from data import INVENTORY_CSV, SALES_CSV, header_and_rows, workbook
from helpers import Account, sign_up, upload
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError, ProgrammingError

from app.ingestion.extract import FileProblem, read_rows

OLD = header_and_rows("2026-03-01,a,2,10", "2026-03-02,b,1,5")
NEW = header_and_rows("2026-03-01,a,3,10")


def count(superuser: Engine, table: str) -> int:
    with superuser.connect() as connection:
        return connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()


def summary(account: Account) -> dict:
    return account.call("GET", "/analytics/summary").json()


def delete(account: Account, dataset_id: str, password: str | None = None):
    body = {"password": account.password if password is None else password}
    return account.call("DELETE", f"/datasets/{dataset_id}", json=body)


def replace(account: Account, dataset_id: str, content: bytes, password: str | None = None,
            kind: str = "sales"):  # fmt: skip
    return account.client.post(
        "/api/v1/datasets",
        headers=account.headers,
        data={"kind": kind, "replaces": dataset_id, "password": password or account.password},
        files={"file": ("new.csv", content, "text/csv")},
    )


# ---- deleting -------------------------------------------------------------------------------


def test_deleting_removes_the_rows_and_unused_products(admin_a: Account, superuser) -> None:
    first = upload(admin_a, "sales", OLD).json()["id"]
    upload(admin_a, "sales", header_and_rows("2026-04-01,a,1,10"))

    assert delete(admin_a, first).status_code == 204

    assert D(summary(admin_a)["revenue"]) == D("10.00")
    assert count(superuser, "sales_records") == 1
    assert count(superuser, "products") == 1  # "b" was only in the deleted file
    assert admin_a.call("GET", f"/datasets/{first}").status_code == 404
    # The same file may be uploaded again
    assert upload(admin_a, "sales", OLD).status_code == 201


def test_deleting_needs_the_password(admin_a: Account, superuser: Engine) -> None:
    dataset = upload(admin_a, "sales", OLD).json()["id"]

    assert delete(admin_a, dataset, "not-the-password").status_code == 422
    assert count(superuser, "sales_records") == 2


def test_password_guessing_through_delete_is_slowed_down(admin_a: Account) -> None:
    dataset = upload(admin_a, "sales", OLD).json()["id"]

    codes = [delete(admin_a, dataset, f"guess-{n}-guess").status_code for n in range(8)]

    assert codes[-1] == 429


def test_viewers_cannot_delete_or_replace(admin_a: Account, viewer_a: Account) -> None:
    dataset = upload(admin_a, "sales", OLD).json()["id"]

    assert delete(viewer_a, dataset).status_code == 403
    assert replace(viewer_a, dataset, NEW).status_code == 403


def test_another_organization_cannot_delete_or_replace(
    admin_a: Account, admin_b: Account, superuser: Engine
) -> None:
    dataset = upload(admin_a, "sales", OLD).json()["id"]

    assert delete(admin_b, dataset).status_code == 404
    assert replace(admin_b, dataset, NEW).status_code == 404
    assert count(superuser, "sales_records") == 2


def test_the_database_keeps_deletes_inside_one_organization(
    admin_a: Account, admin_b: Account, app_role: Engine, superuser: Engine
) -> None:
    upload(admin_a, "sales", OLD)
    with app_role.begin() as connection:
        connection.execute(
            text("SELECT set_config('app.current_org_id', :v, true)"),
            {"v": admin_b.organization_id},
        )
        connection.execute(text("DELETE FROM datasets"))
        connection.execute(text("DELETE FROM products"))
    assert count(superuser, "sales_records") == 2


def test_a_product_with_sales_cannot_be_deleted_from_under_them(
    admin_a: Account, app_role: Engine
) -> None:
    upload(admin_a, "sales", OLD)
    with pytest.raises((IntegrityError, ProgrammingError)), app_role.begin() as connection:
        connection.execute(
            text("SELECT set_config('app.current_org_id', :v, true)"),
            {"v": admin_a.organization_id},
        )
        connection.execute(text("DELETE FROM products"))


# ---- replacing ------------------------------------------------------------------------------


def test_replacing_swaps_the_old_figures_for_the_new(admin_a: Account) -> None:
    old = upload(admin_a, "sales", OLD).json()["id"]

    response = replace(admin_a, old, NEW)

    assert response.status_code == 201, response.text
    assert response.json()["warnings"] == []
    assert D(summary(admin_a)["revenue"]) == D("30.00")
    assert [d["id"] for d in admin_a.call("GET", "/datasets").json()] == [response.json()["id"]]


def test_a_bad_replacement_leaves_the_old_data_alone(admin_a: Account) -> None:
    old = upload(admin_a, "sales", OLD).json()["id"]

    assert replace(admin_a, old, header_and_rows("bad,a,1,10")).status_code == 422

    assert D(summary(admin_a)["revenue"]) == D("25.00")
    assert admin_a.call("GET", f"/datasets/{old}").json()["status"] == "completed"


def test_replacing_needs_the_password_and_the_same_kind(admin_a: Account) -> None:
    old = upload(admin_a, "sales", OLD).json()["id"]

    assert replace(admin_a, old, NEW, "not-the-password").status_code == 422
    assert replace(admin_a, old, INVENTORY_CSV, kind="inventory").status_code == 409
    assert D(summary(admin_a)["revenue"]) == D("25.00")


def test_deletes_and_replacements_are_audited(admin_a: Account, superuser: Engine) -> None:
    old = upload(admin_a, "sales", OLD).json()["id"]
    new = replace(admin_a, old, NEW).json()["id"]
    delete(admin_a, new)

    with superuser.connect() as connection:
        actions = {row[0] for row in connection.execute(text("SELECT action FROM audit_logs"))}
    assert {"dataset.replaced", "dataset.deleted"} <= actions


# ---- returns --------------------------------------------------------------------------------


def test_returns_are_netted_off_the_totals(admin_a: Account) -> None:
    content = (
        b"Date,Order ID,SKU,Qty,Price,Amount\n"
        b"2026-03-01,O1,a,5,10,50\n"
        b"2026-03-02,R1,a,-2,10,\n"  # the total is worked out
        b"2026-03-03,R2,a,-1,10,-10\n"
    )

    assert upload(admin_a, "sales", content).status_code == 201

    body = summary(admin_a)
    assert D(body["revenue"]) == D("20.00")
    assert D(body["units"]) == 2
    assert D(body["returned_value"]) == D("30.00")
    assert D(body["units_returned"]) == 3
    assert body["orders"] == 1  # a return is not an order
    top = admin_a.call("GET", "/analytics/top-products").json()
    assert D(top[0]["revenue"]) == D("20.00")


@pytest.mark.parametrize(
    "row", ["2026-03-01,a,0,10,", "2026-03-01,a,-1,10,10", "2026-03-01,a,1,10,-10",
            "2026-03-01,a,1,-10,", "2026-03-01,a,-2000000,1,"],
)  # fmt: skip
def test_contradictory_returns_are_refused(admin_a: Account, row: str) -> None:
    content = f"Date,SKU,Qty,Price,Amount\n{row}\n".encode()

    assert upload(admin_a, "sales", content).status_code == 422


def test_more_returned_than_sold_does_not_break_stock_cover(admin_a: Account) -> None:
    upload(admin_a, "sales", header_and_rows("2026-03-09,a,-4,10"))
    upload(admin_a, "inventory", b"date,sku,stock\n2026-03-10,a,5\n")

    item = admin_a.call("GET", "/analytics/inventory/items").json()[0]

    assert D(item["average_daily_sales"]) == 0 and item["days_of_cover"] is None


# ---- repeated rows --------------------------------------------------------------------------


def test_repeated_rows_can_be_kept_when_they_are_real_sales(admin_a: Account) -> None:
    content = header_and_rows("2026-03-01,a,1,10", "2026-03-01,a,1,10")

    response = admin_a.client.post(
        "/api/v1/datasets",
        headers=admin_a.headers,
        data={"kind": "sales", "keep_repeats": "true"},
        files={"file": ("a.csv", content, "text/csv")},
    )

    assert response.json()["rows_imported"] == 2
    assert D(summary(admin_a)["revenue"]) == D("20.00")


# ---- protecting the server ------------------------------------------------------------------


def rewrite(content: bytes, part: str, data: bytes) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(content)) as source, zipfile.ZipFile(out, "w") as target:
        for entry in source.infolist():
            if entry.filename != part:
                target.writestr(entry.filename, source.read(entry))
        target.writestr(part, data)
    return out.getvalue()


NS = b'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'


@pytest.mark.parametrize(
    ("part", "data", "reason"),
    [
        ("xl/styles.xml", b"<a>" + b" " * (11 * 1024 * 1024) + b"</a>", "too much text"),
        (
            "xl/worksheets/sheet1.xml",
            b"<worksheet " + NS + b"><sheetData><row>" + b"<c/>" * 60_000
            + b"</row></sheetData></worksheet>",
            "row",
        ),
        (  # a nested row must not reset the count
            "xl/worksheets/sheet1.xml",
            b"<worksheet " + NS + b"><sheetData><row>" + (b"<row/>" + b"<c/>" * 1000) * 60
            + b"</row></sheetData></worksheet>",
            "row",
        ),
    ],
)  # fmt: skip
def test_excel_files_built_to_exhaust_memory_are_refused(tmp_path, part, data, reason) -> None:
    path = tmp_path / "x.upload"
    path.write_bytes(rewrite(workbook([["Date", "SKU", "Qty", "Price"]]), part, data))

    with pytest.raises(FileProblem, match=reason):
        list(read_rows(path, "xlsx", 100, 50))


def test_only_a_few_imports_run_at_once(make_client: MakeClient) -> None:
    client = make_client(environment="development", concurrent_imports=1)
    admin = sign_up(client, "Busy Shop")
    slots = client.app.state.database.import_slots

    with slots:
        busy = upload(admin, "sales", SALES_CSV)

    assert busy.status_code == 429 and busy.headers["retry-after"]
    assert upload(admin, "sales", SALES_CSV).status_code == 201


def test_answers_carry_browser_protections(admin_a: Account) -> None:
    headers = admin_a.call("GET", "/analytics/summary").headers

    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "no-referrer"
    assert headers["cache-control"] == "no-store"
