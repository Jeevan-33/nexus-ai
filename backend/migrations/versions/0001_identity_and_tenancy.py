"""Organizations, users, sessions, audit records and suppliers, with Row-Level Security.

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

# The organization and user of the current transaction. Unset means NULL: no rows match
ORG = "NULLIF(current_setting('app.current_org_id', true), '')::uuid"
USER = "NULLIF(current_setting('app.current_user_id', true), '')::uuid"


def uuid_column(name: str, *args, **kwargs) -> sa.Column:
    return sa.Column(name, sa.Uuid(), *args, **kwargs)


def time_column(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def text_column(name: str, length: int, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.String(length), nullable=nullable)


def foreign_key(table: str, column: str, target: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [column],
        [f"{target}.id"],
        name=op.f(f"fk_{table}_{column}_{target}"),
        ondelete="CASCADE",
    )


def primary_key(table: str, *columns: str) -> sa.PrimaryKeyConstraint:
    return sa.PrimaryKeyConstraint(*columns, name=op.f(f"pk_{table}"))


def create_tables() -> None:
    op.create_table(
        "organizations",
        uuid_column("id", nullable=False),
        text_column("name", 100),
        text_column("country", 2),
        text_column("currency", 3),
        text_column("timezone", 50),
        text_column("locale", 10),
        text_column("date_format", 10),
        time_column("created_at"),
        primary_key("organizations", "id"),
        sa.CheckConstraint("country = 'IN'", name=op.f("ck_organizations_country")),
        sa.CheckConstraint("currency = 'INR'", name=op.f("ck_organizations_currency")),
        sa.CheckConstraint("timezone = 'Asia/Kolkata'", name=op.f("ck_organizations_timezone")),
        sa.CheckConstraint("locale = 'en-IN'", name=op.f("ck_organizations_locale")),
        sa.CheckConstraint("date_format = 'DD/MM/YYYY'", name=op.f("ck_organizations_date_format")),
    )
    op.create_table(
        "users",
        uuid_column("id", nullable=False),
        text_column("email", 254),
        text_column("password_hash", 255),
        time_column("disabled_at", nullable=True),
        time_column("created_at"),
        primary_key("users", "id"),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
        sa.CheckConstraint("email = lower(email)", name=op.f("ck_users_email_lowercase")),
    )
    op.create_table(
        "memberships",
        uuid_column("user_id", nullable=False),
        uuid_column("organization_id", nullable=False),
        text_column("role", 20),
        time_column("created_at"),
        primary_key("memberships", "user_id", "organization_id"),
        foreign_key("memberships", "user_id", "users"),
        foreign_key("memberships", "organization_id", "organizations"),
        sa.CheckConstraint(
            "role IN ('admin', 'analyst', 'viewer')", name=op.f("ck_memberships_role")
        ),
    )
    op.create_index(op.f("ix_memberships_organization_id"), "memberships", ["organization_id"])
    op.create_table(
        "sessions",
        uuid_column("id", nullable=False),
        uuid_column("user_id", nullable=False),
        uuid_column("active_organization_id", nullable=False),
        text_column("csrf_token_hash", 64),
        time_column("absolute_expires_at"),
        time_column("revoked_at", nullable=True),
        sa.Column("created_ip", postgresql.INET(), nullable=True),
        text_column("user_agent", 200, nullable=True),
        time_column("created_at"),
        primary_key("sessions", "id"),
        foreign_key("sessions", "user_id", "users"),
        sa.ForeignKeyConstraint(
            ["active_organization_id"],
            ["organizations.id"],
            name=op.f("fk_sessions_active_organization_id_organizations"),
            ondelete="CASCADE",
        ),
    )
    op.create_index(op.f("ix_sessions_user_id"), "sessions", ["user_id"])
    op.create_table(
        "refresh_tokens",
        uuid_column("id", nullable=False),
        uuid_column("session_id", nullable=False),
        text_column("token_hash", 64),
        time_column("expires_at"),
        time_column("used_at", nullable=True),
        time_column("created_at"),
        primary_key("refresh_tokens", "id"),
        foreign_key("refresh_tokens", "session_id", "sessions"),
        sa.UniqueConstraint("token_hash", name=op.f("uq_refresh_tokens_token_hash")),
    )
    op.create_index(op.f("ix_refresh_tokens_session_id"), "refresh_tokens", ["session_id"])
    op.create_table(
        "login_attempts",
        uuid_column("id", nullable=False),
        text_column("kind", 20),
        text_column("key_hash", 64),
        sa.Column("source_ip", postgresql.INET(), nullable=True),
        sa.Column("succeeded", sa.Boolean(), nullable=False),
        time_column("occurred_at"),
        primary_key("login_attempts", "id"),
    )
    for column in ("key_hash", "source_ip"):
        op.create_index(
            op.f(f"ix_login_attempts_kind_{column}_occurred_at"),
            "login_attempts",
            ["kind", column, "occurred_at"],
        )
    op.create_table(
        "audit_logs",
        uuid_column("id", nullable=False),
        time_column("occurred_at"),
        uuid_column("organization_id", nullable=False),
        text_column("actor_type", 20),
        uuid_column("actor_user_id", nullable=True),
        uuid_column("session_id", nullable=True),
        uuid_column("request_id", nullable=True),
        sa.Column("source_ip", postgresql.INET(), nullable=True),
        text_column("action", 50),
        text_column("outcome", 20),
        text_column("target_type", 30, nullable=True),
        uuid_column("target_id", nullable=True),
        sa.Column("metadata", postgresql.JSONB(), nullable=False),
        primary_key("audit_logs", "id"),
    )
    op.create_index(
        op.f("ix_audit_logs_organization_id_occurred_at"),
        "audit_logs",
        ["organization_id", "occurred_at"],
    )
    op.create_table(
        "security_events",
        uuid_column("id", nullable=False),
        time_column("occurred_at"),
        text_column("event_type", 50),
        uuid_column("user_id", nullable=True),
        uuid_column("session_id", nullable=True),
        uuid_column("request_id", nullable=True),
        sa.Column("source_ip", postgresql.INET(), nullable=True),
        sa.Column("metadata", postgresql.JSONB(), nullable=False),
        primary_key("security_events", "id"),
    )
    op.create_index(op.f("ix_security_events_occurred_at"), "security_events", ["occurred_at"])
    op.create_table(
        "suppliers",
        uuid_column("id", nullable=False),
        uuid_column("organization_id", nullable=False),
        text_column("name", 100),
        sa.Column("default_lead_time_days", sa.Integer(), nullable=False),
        time_column("created_at"),
        primary_key("suppliers", "id"),
        foreign_key("suppliers", "organization_id", "organizations"),
        sa.UniqueConstraint("organization_id", "id", name=op.f("uq_suppliers_organization_id_id")),
        sa.UniqueConstraint(
            "organization_id", "name", name=op.f("uq_suppliers_organization_id_name")
        ),
        sa.CheckConstraint(
            "default_lead_time_days BETWEEN 0 AND 365", name=op.f("ck_suppliers_lead_time")
        ),
    )


def protect(table: str, *policies: tuple[str, str, str]) -> None:
    """Turn on Row-Level Security, also for the owner, and add (role, command, rule)."""
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    for number, (role, command, rule) in enumerate(policies, start=1):
        if command == "INSERT":
            clause = f"WITH CHECK ({rule})"
        elif command in ("SELECT", "DELETE"):
            clause = f"USING ({rule})"
        else:
            clause = f"USING ({rule}) WITH CHECK ({rule})"
        op.execute(
            f"CREATE POLICY {table}_{role}_{number} ON {table} FOR {command} "
            f"TO nexus_{role} {clause}"
        )


def add_row_level_security() -> None:
    current = f"organization_id = {ORG}"
    is_member = "SELECT 1 FROM memberships m WHERE m.organization_id = organizations.id"
    protect(
        "organizations",
        ("app", "SELECT", f"id = {ORG}"),
        ("app", "UPDATE", f"id = {ORG}"),
        ("auth", "SELECT", f"id = {ORG} OR EXISTS ({is_member} AND m.user_id = {USER})"),
        ("auth", "INSERT", f"id = {ORG}"),
    )
    protect(
        "memberships",
        ("app", "ALL", current),
        ("auth", "SELECT", f"user_id = {USER} OR {current}"),
        ("auth", "INSERT", current),
    )
    protect(
        "users",
        # auth must find a user by email before any organization is known
        ("auth", "ALL", "true"),
        (
            "app",
            "SELECT",
            "EXISTS (SELECT 1 FROM memberships m "  # noqa: S608 - fixed text, no input
            f"WHERE m.user_id = users.id AND m.organization_id = {ORG})",
        ),
    )
    protect(
        "audit_logs",
        ("app", "SELECT", current),
        ("app", "INSERT", current),
        ("auth", "INSERT", current),
    )
    protect("suppliers", ("app", "ALL", current))


def add_grants() -> None:
    """Least privilege: a right that is not listed here does not exist."""
    grants = {
        "nexus_auth": {
            "users": "SELECT, INSERT, UPDATE (password_hash)",
            "organizations": "SELECT, INSERT",
            "memberships": "SELECT, INSERT",
            "sessions": "SELECT, INSERT, UPDATE, DELETE",
            "refresh_tokens": "SELECT, INSERT, UPDATE, DELETE",
            "login_attempts": "SELECT, INSERT, UPDATE, DELETE",
            "audit_logs": "INSERT",
            "security_events": "SELECT, INSERT",
        },
        "nexus_app": {
            "users": "SELECT (id, email)",
            "organizations": "SELECT, UPDATE (name)",
            "memberships": "SELECT, UPDATE (role), DELETE",
            # No UPDATE or DELETE: the application cannot rewrite history
            "audit_logs": "SELECT, INSERT",
            "security_events": "INSERT",
            "suppliers": "SELECT, INSERT, UPDATE (name, default_lead_time_days)",
        },
    }
    for role, tables in grants.items():
        for table, rights in tables.items():
            op.execute(f"GRANT {rights} ON {table} TO {role}")


def upgrade() -> None:
    create_tables()
    add_row_level_security()
    add_grants()


def downgrade() -> None:
    # Policies reference memberships, so the tables that use it go first.
    # Dropping a table also drops its policies and grants
    for policy in ("organizations_auth_3", "users_app_2"):
        table = policy.rsplit("_", 2)[0]
        op.execute(f"DROP POLICY {policy} ON {table}")
    for table in (
        "suppliers",
        "security_events",
        "audit_logs",
        "login_attempts",
        "refresh_tokens",
        "sessions",
        "memberships",
        "users",
        "organizations",
    ):
        op.drop_table(table)
