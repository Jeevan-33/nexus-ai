"""The one role check. Every service function that reads or changes data calls it first."""

from app.core.exceptions import ForbiddenError
from app.db.database import Database
from app.security.principal import Principal, Role
from app.services import audit


def require(database: Database, who: Principal, needed: Role) -> None:
    if who.role >= needed:
        return
    with database.tenant(who.organization_id) as session:
        audit.security_event(
            session,
            "auth.access_denied",
            who.caller,
            user_id=who.user_id,
            session_id=who.session_id,
        )
    raise ForbiddenError("Your role does not allow this.")
