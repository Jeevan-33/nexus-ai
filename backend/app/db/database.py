"""Database connections and the tenant context that Row-Level Security reads.

Two PostgreSQL roles with separate pools:
- nexus_auth: only for sign-in, sessions and account creation
- nexus_app:  everything else
Neither owns a table or can bypass Row-Level Security.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from threading import BoundedSemaphore
from uuid import UUID

from sqlalchemy import URL, Engine, create_engine, text
from sqlalchemy.orm import Session

from app.core.config import Settings


def database_url(host: str, port: int, name: str, user: str, password: str) -> URL:
    # URL.create escapes the password, so no character in it can change the address
    return URL.create(
        "postgresql+psycopg",
        username=user,
        password=password,
        host=host,
        port=port,
        database=name,
    )


def set_context(
    session: Session, *, organization_id: UUID | None = None, user_id: UUID | None = None
) -> None:
    """Say who this transaction is for. The values vanish when the transaction ends."""
    for name, value in (("app.current_org_id", organization_id), ("app.current_user_id", user_id)):
        if value is not None:
            session.execute(
                text("SELECT set_config(:name, :value, true)"),
                {"name": name, "value": str(value)},
            )


class Database:
    def __init__(self, settings: Settings) -> None:
        def engine(user: str, password: str) -> Engine:
            return create_engine(
                database_url(settings.db_host, settings.db_port, settings.db_name, user, password),
                pool_pre_ping=True,
                pool_size=5,
                max_overflow=5,
                # Keeps passwords and business values out of error messages
                hide_parameters=True,
                connect_args={"connect_timeout": 3},
            )

        self.app_engine = engine("nexus_app", settings.db_app_password.get_secret_value())
        self.auth_engine = engine("nexus_auth", settings.db_auth_password.get_secret_value())
        self.import_slots = BoundedSemaphore(settings.concurrent_imports)
        self.training_slots = BoundedSemaphore(settings.concurrent_trainings)
        self.generation_slots = BoundedSemaphore(settings.concurrent_generations)

    @contextmanager
    def tenant(self, organization_id: UUID, user_id: UUID | None = None) -> Iterator[Session]:
        """One transaction limited to one organization. Commits if no exception is raised."""
        with Session(self.app_engine, expire_on_commit=False) as session, session.begin():
            set_context(session, organization_id=organization_id, user_id=user_id)
            yield session

    @contextmanager
    def auth(self) -> Iterator[Session]:
        """One transaction as nexus_auth. Call set_context once the user is known."""
        with Session(self.auth_engine, expire_on_commit=False) as session, session.begin():
            yield session

    def ping(self) -> bool:
        with self.app_engine.connect() as connection:
            return connection.execute(text("SELECT 1")).scalar() == 1

    def dispose(self) -> None:
        self.app_engine.dispose()
        self.auth_engine.dispose()
