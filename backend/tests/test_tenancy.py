"""One organization can never see or change another's data (ST-06, 08, 09, 11, 26)."""

from uuid import uuid4

import pytest
from conftest import TEST_DATABASE, LocalDatabase
from fastapi.testclient import TestClient
from helpers import Account, new_email, new_password
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import ProgrammingError

from app.db.database import database_url
from app.models import Base

SUPPLIER = {"name": "Marker Supplier A", "default_lead_time_days": 7}


def test_organizations_cannot_reach_each_other_through_the_api(
    admin_a: Account, admin_b: Account
) -> None:
    supplier = admin_a.call("POST", "/suppliers", json=SUPPLIER).json()

    assert admin_b.call("GET", "/suppliers").json() == []
    assert (
        admin_b.call("PATCH", f"/suppliers/{supplier['id']}", json={"name": "Taken"}).status_code
        == 404
    )
    assert admin_b.call("GET", "/organization").json()["name"] == "Binod Traders"
    members = admin_b.call("GET", "/members").json()
    assert [m["email"] for m in members] == [admin_b.email]
    assert admin_b.call("DELETE", f"/members/{admin_a.user_id}").status_code == 404
    change = {"role": "viewer"}
    assert admin_b.call("PATCH", f"/members/{admin_a.user_id}", json=change).status_code == 404
    audit = admin_b.call("GET", "/audit-logs").text
    assert supplier["id"] not in audit and admin_a.user_id not in audit
    assert admin_a.call("GET", "/suppliers").json() == [supplier]


def test_the_organization_cannot_be_chosen_by_the_client(
    admin_a: Account, admin_b: Account
) -> None:
    body = SUPPLIER | {"organization_id": admin_a.organization_id}

    assert admin_b.call("POST", "/suppliers", json=body).status_code == 422


def test_adding_another_organizations_user_is_refused(admin_a: Account, admin_b: Account) -> None:
    body = {"email": admin_a.email, "password": new_password(), "role": "viewer"}

    assert admin_b.call("POST", "/members", json=body).status_code == 409


def test_same_supplier_name_is_allowed_in_two_organizations(
    admin_a: Account, admin_b: Account
) -> None:
    assert admin_a.call("POST", "/suppliers", json=SUPPLIER).status_code == 201
    assert admin_b.call("POST", "/suppliers", json=SUPPLIER).status_code == 201
    assert admin_b.call("POST", "/suppliers", json=SUPPLIER).status_code == 409


# --- The database itself, without the application's filters ---


@pytest.fixture
def app_role(local: LocalDatabase):
    """One connection only, so that every transaction reuses it, as a pool would."""
    engine = create_engine(
        database_url(
            local.db_host,
            local.db_port,
            TEST_DATABASE,
            "nexus_app",
            local.db_app_password.get_secret_value(),
        ),
        pool_size=1,
        max_overflow=0,
    )
    yield engine
    engine.dispose()


def run_as(engine: Engine, organization_id: str | None, statement: str, **values):
    with engine.begin() as connection:
        if organization_id:
            connection.execute(
                text("SELECT set_config('app.current_org_id', :v, true)"), {"v": organization_id}
            )
        result = connection.execute(text(statement), values)
        return result.fetchall() if result.returns_rows else result.rowcount


TENANT_TABLES = ["organizations", "memberships", "suppliers", "audit_logs"]


@pytest.fixture
def two_organizations(admin_a: Account, admin_b: Account) -> tuple[str, str]:
    admin_a.call("POST", "/suppliers", json=SUPPLIER)
    return admin_a.organization_id, admin_b.organization_id


@pytest.mark.parametrize("table", TENANT_TABLES)
def test_no_tenant_context_means_no_rows(two_organizations, app_role: Engine, table) -> None:
    assert run_as(app_role, None, f"SELECT * FROM {table}") == []


def test_context_shows_only_that_organization(two_organizations, app_role: Engine) -> None:
    a, b = two_organizations

    assert len(run_as(app_role, a, "SELECT * FROM suppliers")) == 1
    assert run_as(app_role, b, "SELECT * FROM suppliers") == []
    assert len(run_as(app_role, b, "SELECT id, email FROM users")) == 1


def test_context_does_not_survive_on_a_reused_connection(
    two_organizations, app_role: Engine
) -> None:
    a, _ = two_organizations
    assert run_as(app_role, a, "SELECT * FROM suppliers")

    assert run_as(app_role, None, "SELECT * FROM suppliers") == []


def test_cannot_write_into_another_organization(two_organizations, app_role: Engine) -> None:
    a, b = two_organizations
    insert = (
        "INSERT INTO suppliers (id, organization_id, name, default_lead_time_days, created_at) "
        "VALUES (:id, :org, 'planted', 1, now())"
    )

    with pytest.raises(ProgrammingError, match="row-level security"):
        run_as(app_role, b, insert, id=uuid4(), org=a)
    assert run_as(app_role, b, "UPDATE suppliers SET name = 'taken'") == 0


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT password_hash FROM users",
        "SELECT * FROM sessions",
        "SELECT * FROM refresh_tokens",
        "UPDATE audit_logs SET action = 'x'",
        "DELETE FROM audit_logs",
        "TRUNCATE suppliers",
        "SELECT * FROM security_events",
        "UPDATE organizations SET currency = 'INR'",
        "ALTER TABLE suppliers DISABLE ROW LEVEL SECURITY",
    ],
)
def test_application_role_is_limited(two_organizations, app_role: Engine, statement) -> None:
    with pytest.raises(ProgrammingError):
        run_as(app_role, two_organizations[0], statement)


def test_every_table_with_an_organization_has_forced_row_level_security(
    superuser: Engine,
) -> None:
    tenant_tables = {
        name for name, table in Base.metadata.tables.items() if "organization_id" in table.c
    } | {"organizations", "users"}
    with superuser.connect() as connection:
        protected = set(
            connection.execute(
                text(
                    "SELECT relname FROM pg_class "
                    "WHERE relkind = 'r' AND relrowsecurity AND relforcerowsecurity"
                )
            ).scalars()
        )
        roles = connection.execute(
            text(
                "SELECT rolname FROM pg_roles WHERE rolname LIKE 'nexus_%' "
                "AND (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb)"
            )
        ).fetchall()

    assert tenant_tables == protected
    assert roles == []


# Every right each application role holds: S select, I insert, U update, D delete
EXPECTED = {
    "nexus_app": {
        "users": "s",
        "organizations": "Su",
        "memberships": "SuD",
        "audit_logs": "SI",
        "security_events": "I",
        "suppliers": "SIu",
    },
    "nexus_auth": {
        "users": "SIu",
        "organizations": "SI",
        "memberships": "SI",
        "sessions": "SIUD",
        "refresh_tokens": "SIUD",
        "login_attempts": "SIUD",
        "audit_logs": "I",
        "security_events": "SI",
    },
}


@pytest.mark.parametrize("role", EXPECTED)
def test_grants_match_the_design(superuser: Engine, role: str) -> None:
    """A new table or grant that is not listed here fails the build."""
    actual = {}
    with superuser.connect() as connection:
        for table in Base.metadata.tables:
            rights = ""
            for letter, right in zip("SIUD", ["SELECT", "INSERT", "UPDATE", "DELETE"], strict=True):
                values = {"role": role, "table": table, "right": right}
                whole = connection.scalar(
                    text("SELECT has_table_privilege(:role, :table, :right)"), values
                )
                # Lower case: only some columns
                some = right != "DELETE" and connection.scalar(
                    text("SELECT has_any_column_privilege(:role, :table, :right)"), values
                )
                rights += letter if whole else letter.lower() if some else ""
            if rights:
                actual[table] = rights

    assert actual == EXPECTED[role]


def test_registration_needs_no_existing_tenant(client: TestClient) -> None:
    body = {"organization_name": "C", "email": new_email(), "password": new_password()}

    assert client.post("/api/v1/auth/register", json=body).status_code == 201
