"""Runs migrations as nexus_migrator, the only role that may change the schema."""

from alembic import context
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import create_engine, pool

from app.core.config import BACKEND_DIR
from app.db.database import database_url
from app.models import Base


class MigrationSettings(BaseSettings):
    """Kept apart from the application, which never holds the migrator password."""

    model_config = SettingsConfigDict(
        env_prefix="NEXUS_", env_file=BACKEND_DIR / ".env", extra="ignore"
    )

    db_migrator_password: SecretStr
    db_host: str = "127.0.0.1"
    db_port: int = 5433
    db_name: str = "nexus"


def run() -> None:
    settings = MigrationSettings()
    url = database_url(
        settings.db_host,
        settings.db_port,
        # Tests point this at their own database
        context.config.attributes.get("database", settings.db_name),
        "nexus_migrator",
        settings.db_migrator_password.get_secret_value(),
    )
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()


run()
