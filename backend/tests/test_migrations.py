"""The schema can be built, removed and rebuilt, and matches the models."""

from alembic import command
from conftest import alembic_config
from sqlalchemy import Engine, inspect

from app.models import Base


def test_downgrade_and_upgrade(superuser: Engine) -> None:
    try:
        command.downgrade(alembic_config(), "base")
        assert set(inspect(superuser).get_table_names()) <= {"alembic_version"}
    finally:
        command.upgrade(alembic_config(), "head")

    assert set(Base.metadata.tables) <= set(inspect(superuser).get_table_names())


def test_models_and_migrations_agree(superuser: Engine) -> None:
    # Raises if a model was changed without a migration
    command.check(alembic_config())
