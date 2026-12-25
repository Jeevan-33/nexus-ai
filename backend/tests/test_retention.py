"""Old conversations are removed, and nothing else can be."""

import pytest
from fastapi.testclient import TestClient
from helpers import Account, run_as
from sqlalchemy import Engine, text
from sqlalchemy.exc import ProgrammingError

from app.maintenance import purge_expired_conversations


def conversation(superuser: Engine, account: Account, days_idle: int) -> None:
    with superuser.begin() as connection:
        connection.execute(
            text(
                "WITH c AS (INSERT INTO conversations "
                "(id, organization_id, user_id, title, created_at, updated_at) "
                "VALUES (gen_random_uuid(), :org, :user, :days, "
                "now() - interval '200 days', now() - make_interval(days => :idle)) "
                "RETURNING id, organization_id) "
                "INSERT INTO messages (id, organization_id, conversation_id, role, content, "
                "citations, document_ids, created_at) "
                "SELECT gen_random_uuid(), organization_id, id, 'user', 'q', '[]', '[]', now() "
                "FROM c"
            ),
            {
                "org": account.organization_id,
                "user": account.user_id,
                "days": str(days_idle),
                "idle": days_idle,
            },
        )


def remaining(superuser: Engine) -> tuple[list[str], int]:
    with superuser.connect() as connection:
        titles = connection.scalars(text("SELECT title FROM conversations ORDER BY title"))
        return list(titles), connection.scalar(text("SELECT count(*) FROM messages"))


@pytest.fixture
def aged(admin_a: Account, admin_b: Account, superuser: Engine) -> None:
    for account, idle in ((admin_a, 89), (admin_a, 91), (admin_b, 180), (admin_b, 1)):
        conversation(superuser, account, idle)


def test_only_conversations_idle_for_90_days_are_removed(
    aged, client: TestClient, superuser: Engine
) -> None:
    database = client.app.state.database

    assert purge_expired_conversations(database) == 2
    assert remaining(superuser) == (["1", "89"], 2)  # Their messages went with them
    assert purge_expired_conversations(database) == 0


def test_the_application_role_can_remove_nothing_more(
    aged, app_role: Engine, superuser: Engine, admin_a: Account
) -> None:
    # Even without any organization set, only the function reaches across tenants
    assert run_as(app_role, None, "DELETE FROM conversations") == 0
    with pytest.raises(ProgrammingError, match="permission denied"):
        run_as(app_role, None, "DELETE FROM messages")
    assert run_as(app_role, None, "SELECT purge_expired_conversations()")[0][0] == 2
    assert remaining(superuser)[0] == ["1", "89"]


def test_the_server_cleans_up_when_it_starts(aged, client: TestClient, superuser: Engine) -> None:
    client.app.state.settings.warm_up_models = False

    with client:  # Runs startup and shutdown
        for _ in range(100):
            if len(remaining(superuser)[0]) == 2:
                break
            client.get("/health")

    assert remaining(superuser)[0] == ["1", "89"]
