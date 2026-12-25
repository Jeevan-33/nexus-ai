"""Tests use a real PostgreSQL (database nexus_test) with the real application roles.

Start it with: python scripts/tasks.py db
"""

import json
import logging
from collections.abc import Callable, Iterator

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from helpers import Account, sign_up
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import Engine, create_engine, text

from app.core.config import BACKEND_DIR, Settings
from app.core.logging import LOGGER_NAME, JsonFormatter
from app.db.database import database_url
from app.main import create_app
from app.models import Base

TEST_DATABASE = "nexus_test"
TEST_JWT_SECRET = "test-only-signing-key-" + "k" * 24
MakeClient = Callable[..., TestClient]


class LocalDatabase(BaseSettings):
    """The only values taken from backend/.env: how to reach the local PostgreSQL."""

    model_config = SettingsConfigDict(
        env_prefix="NEXUS_", env_file=BACKEND_DIR / ".env", extra="ignore"
    )

    db_host: str = "127.0.0.1"
    db_port: int = 5433
    db_superuser_password: SecretStr
    db_app_password: SecretStr
    db_auth_password: SecretStr


@pytest.fixture(scope="session")
def local() -> LocalDatabase:
    return LocalDatabase()


def alembic_config() -> Config:
    config = Config(BACKEND_DIR / "alembic.ini")
    config.attributes["database"] = TEST_DATABASE
    return config


@pytest.fixture(scope="session")
def superuser(local: LocalDatabase) -> Iterator[Engine]:
    """Sees everything. Only for preparing the database and checking what was written."""
    command.upgrade(alembic_config(), "head")
    engine = create_engine(
        database_url(
            local.db_host,
            local.db_port,
            TEST_DATABASE,
            "postgres",
            local.db_superuser_password.get_secret_value(),
        )
    )
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def empty_database(superuser: Engine) -> None:
    tables = ", ".join(Base.metadata.tables)
    with superuser.begin() as connection:
        # A hard stop against ever erasing the development database
        assert connection.scalar(text("SELECT current_database()")) == TEST_DATABASE
        connection.execute(text(f"TRUNCATE {tables}"))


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


@pytest.fixture
def make_client(monkeypatch: pytest.MonkeyPatch, local: LocalDatabase) -> Iterator[MakeClient]:
    """Build an app from explicit settings, ignoring NEXUS_ variables."""
    for name in Settings.model_fields:
        monkeypatch.delenv(f"NEXUS_{name.upper()}", raising=False)
    apps = []

    def make(host: str = "localhost", ip: str = "127.0.0.1", **values: object) -> TestClient:
        defaults = {
            "jwt_secret": TEST_JWT_SECRET,
            "db_host": local.db_host,
            "db_port": local.db_port,
            "db_name": TEST_DATABASE,
            "db_app_password": local.db_app_password,
            "db_auth_password": local.db_auth_password,
        }
        app = create_app(Settings(_env_file=None, **(defaults | values)))
        apps.append(app)
        return TestClient(app, base_url=f"http://{host}", client=(ip, 50000))

    yield make
    for app in apps:
        app.state.database.dispose()
        app.state.models.close()


@pytest.fixture
def client(make_client: MakeClient) -> TestClient:
    return make_client(environment="development")


@pytest.fixture
def admin_a(client: TestClient) -> Account:
    return sign_up(client, "Asha Stores")


@pytest.fixture
def admin_b(client: TestClient) -> Account:
    return sign_up(client, "Binod Traders")


@pytest.fixture
def analyst_a(admin_a: Account) -> Account:
    return admin_a.add("analyst")


@pytest.fixture
def viewer_a(admin_a: Account) -> Account:
    return admin_a.add("viewer")


@pytest.fixture
def log_entries() -> Iterator[list[dict]]:
    """The application's log lines, formatted exactly as they would be written."""
    entries: list[dict] = []

    class Collect(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            entries.append(json.loads(self.format(record)))

    handler = Collect()
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger(LOGGER_NAME)
    logger.addHandler(handler)
    yield entries
    logger.removeHandler(handler)
