"""Imported business data never crosses organizations: API, Row-Level Security, foreign keys."""

from decimal import Decimal as D
from uuid import uuid4

import pytest
from data import INVENTORY_CSV, INVENTORY_LATER_CSV, SALES_CSV, header_and_rows
from helpers import Account, run_as, upload
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError, ProgrammingError

NEW_TABLES = ["products", "datasets", "sales_records", "inventory_snapshots", "ingestion_errors"]


@pytest.fixture
def both_loaded(admin_a: Account, admin_b: Account) -> tuple[Account, Account]:
    """A holds the standard files. B holds one small, different sale."""
    assert upload(admin_a, "sales", SALES_CSV).status_code == 201
    assert upload(admin_a, "inventory", INVENTORY_CSV).status_code == 201
    assert upload(admin_b, "sales", header_and_rows("2026-06-01,A1,9,1.00")).status_code == 201
    return admin_a, admin_b


def get(account: Account, path: str, **params):
    response = account.call("GET", path, params=params)
    assert response.status_code == 200, response.text
    return response.json()


# ---- through the API ------------------------------------------------------------------------


def test_each_organization_sees_only_its_own_analytics(both_loaded) -> None:
    a, b = both_loaded

    assert D(get(a, "/analytics/summary")["revenue"]) == D("1197.75")
    assert D(get(b, "/analytics/summary")["revenue"]) == D("9.00")
    # Both have a product "A1": they are two different products
    assert [p["sku"] for p in get(b, "/analytics/top-products")] == ["A1"]
    assert D(get(b, "/analytics/top-products")[0]["revenue"]) == D("9.00")
    assert get(b, "/analytics/inventory/summary")["products_tracked"] == 0
    assert "Rice" not in str(get(b, "/analytics/top-products"))


def test_names_and_categories_do_not_leak_between_organizations(both_loaded) -> None:
    a, b = both_loaded

    everything_b_can_see = str(
        [
            get(b, "/analytics/top-products"),
            get(b, "/analytics/revenue-by-category"),
            get(b, "/analytics/inventory/items"),
            get(b, "/datasets"),
        ]
    )

    for private in ("Rice", "Soap", "Staples", "march", a.organization_id):
        assert private not in everything_b_can_see


def test_another_organizations_dataset_is_not_found(both_loaded) -> None:
    a, b = both_loaded
    dataset = get(a, "/datasets")[0]

    assert b.call("GET", f"/datasets/{dataset['id']}").status_code == 404
    assert b.call("GET", f"/datasets/{dataset['id']}/errors").status_code == 404
    assert [d["id"] for d in get(b, "/datasets")] != [dataset["id"]]
    assert dataset["id"] not in str(get(b, "/datasets"))


def test_another_organizations_rejected_upload_errors_are_not_readable(
    admin_a: Account, admin_b: Account
) -> None:
    response = upload(admin_a, "sales", header_and_rows("bad,a,1,10"))
    dataset_id = response.json()["error"]["details"][-1]["message"]

    assert admin_a.call("GET", f"/datasets/{dataset_id}/errors").status_code == 200
    assert admin_b.call("GET", f"/datasets/{dataset_id}/errors").status_code == 404


def test_the_same_file_can_be_uploaded_by_two_organizations(
    admin_a: Account, admin_b: Account
) -> None:
    # A's upload must not reveal, by a refusal, that someone else already sent these bytes
    assert upload(admin_a, "sales", SALES_CSV).status_code == 201
    assert upload(admin_b, "sales", SALES_CSV).status_code == 201

    assert get(admin_a, "/analytics/summary") == get(admin_b, "/analytics/summary")


def test_the_organization_cannot_be_chosen_in_an_upload(
    admin_a: Account, admin_b: Account, superuser: Engine
) -> None:
    response = admin_b.client.post(
        "/api/v1/datasets",
        headers=admin_b.headers,
        data={"kind": "sales", "organization_id": admin_a.organization_id},
        files={"file": ("a.csv", header_and_rows("2026-03-01,a,1,10"))},
    )

    # Unknown form fields are ignored, and the data lands in the caller's own organization
    assert response.status_code in (201, 422)
    with superuser.connect() as connection:
        owners = connection.execute(text("SELECT DISTINCT organization_id FROM datasets")).all()
    assert [str(o[0]) for o in owners] in ([], [admin_b.organization_id])
    assert get(admin_a, "/datasets") == []


def test_a_column_named_organization_in_the_file_is_ignored(
    admin_a: Account, admin_b: Account, superuser: Engine
) -> None:
    content = (
        f"Date,SKU,Qty,Price,organization_id\n2026-03-01,a,1,10,{admin_a.organization_id}\n"
    ).encode()

    assert upload(admin_b, "sales", content).status_code == 201

    with superuser.connect() as connection:
        owner = connection.execute(text("SELECT DISTINCT organization_id FROM sales_records")).all()
    assert [str(o[0]) for o in owner] == [admin_b.organization_id]


def test_exports_hold_only_the_callers_data(both_loaded) -> None:
    a, b = both_loaded

    for report in ("sales_by_product", "sales_by_category", "inventory_status", "sales_by_day"):
        text_b = b.call("GET", "/reports/export", params={"report": report}).text
        assert "Rice" not in text_b and "Staples" not in text_b and "Soap" not in text_b
    csv_a = a.call("GET", "/reports/export", params={"report": "sales_by_product"}).text
    assert "Rice" in csv_a


# ---- in the database, without the application's filters --------------------------------------


@pytest.fixture
def ids(both_loaded) -> tuple[str, str]:
    a, b = both_loaded
    # So that every table holds rows of both, and "only its own" cannot pass by being empty
    assert upload(b, "inventory", INVENTORY_LATER_CSV).status_code == 201
    return a.organization_id, b.organization_id


@pytest.mark.parametrize("table", NEW_TABLES)
def test_no_tenant_context_means_no_rows(ids, app_role: Engine, table: str) -> None:
    assert run_as(app_role, None, f"SELECT * FROM {table}") == []


@pytest.mark.parametrize("table", NEW_TABLES)
def test_a_tenant_context_shows_only_its_own_rows(ids, app_role: Engine, table: str) -> None:
    a, b = ids
    rows_a = run_as(app_role, a, f"SELECT organization_id FROM {table}")
    rows_b = run_as(app_role, b, f"SELECT organization_id FROM {table}")

    assert {str(r[0]) for r in rows_a} <= {a}
    assert {str(r[0]) for r in rows_b} <= {b}
    if table != "ingestion_errors":
        assert rows_a and rows_b


def test_cannot_plant_rows_in_another_organization(ids, app_role: Engine) -> None:
    a, b = ids
    insert = (
        "INSERT INTO products (id, organization_id, sku, name, category, created_at) "
        "VALUES (:id, :org, 'PLANTED', 'x', 'x', now())"
    )

    with pytest.raises(ProgrammingError, match="row-level security"):
        run_as(app_role, b, insert, id=uuid4(), org=a)


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM sales_records",
        "DELETE FROM inventory_snapshots",
        "DELETE FROM ingestion_errors",
        "UPDATE sales_records SET total_amount = 1",
        "UPDATE datasets SET checksum = 'x'",
        "UPDATE datasets SET kind = 'inventory'",
        "UPDATE products SET name = 'renamed'",
        "TRUNCATE sales_records",
    ],
)
def test_imported_data_cannot_be_rewritten_or_deleted_by_the_application(
    ids, app_role: Engine, statement: str
) -> None:
    with pytest.raises(ProgrammingError):
        run_as(app_role, ids[0], statement)


def test_a_sale_cannot_point_at_another_organizations_product(ids, superuser: Engine) -> None:
    """Even the all-powerful role cannot link across organizations: composite foreign keys."""
    a, b = ids
    with superuser.begin() as connection:
        product_of_b = connection.execute(
            text("SELECT id FROM products WHERE organization_id = :b LIMIT 1"), {"b": b}
        ).scalar_one()
        dataset_of_a = connection.execute(
            text("SELECT id FROM datasets WHERE organization_id = :a LIMIT 1"), {"a": a}
        ).scalar_one()

    with pytest.raises(IntegrityError, match="foreign key"), superuser.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO sales_records (id, organization_id, dataset_id, product_id, sold_on, "
                "quantity, unit_price, total_amount) "
                "VALUES (:id, :a, :d, :p, '2026-01-01', 1, 1, 1)"
            ),
            {"id": uuid4(), "a": a, "d": dataset_of_a, "p": product_of_b},
        )


def test_database_refuses_impossible_values_even_if_the_application_did_not(
    ids, superuser: Engine
) -> None:
    a, _ = ids
    with superuser.begin() as connection:
        refs = connection.execute(
            text(
                "SELECT d.id, p.id FROM datasets d JOIN products p USING (organization_id) "
                "WHERE d.organization_id = :a LIMIT 1"
            ),
            {"a": a},
        ).one()
    insert = (
        "INSERT INTO sales_records (id, organization_id, dataset_id, product_id, sold_on, "
        "quantity, unit_price, total_amount) VALUES (:id, :a, :d, :p, '2026-01-01', :q, :u, :t)"
    )

    for q, u, t in ((-1, 1, 1), (0, 1, 1), (1, -1, 1), (1, 1, -1)):
        with pytest.raises(IntegrityError, match="check constraint"), superuser.begin() as c:
            c.execute(
                text(insert),
                {"id": uuid4(), "a": a, "d": refs[0], "p": refs[1], "q": q, "u": u, "t": t},
            )
