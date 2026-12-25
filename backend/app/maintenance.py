"""Housekeeping. Runs daily inside the server, or once with: python -m app.maintenance"""

import asyncio

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.logging import configure_logging, logger
from app.db.database import Database

INTERVAL_SECONDS = 24 * 60 * 60


def purge_expired_conversations(database: Database) -> int:
    """Delete conversations with no activity for 90 days (docs/DATA_PRIVACY_POLICY.md)."""
    with Session(database.app_engine) as session, session.begin():
        removed = session.scalar(text("SELECT purge_expired_conversations()"))
    logger.info("retention", extra={"removed": removed})
    return removed


async def run_daily(database: Database) -> None:
    while True:
        try:
            await asyncio.to_thread(purge_expired_conversations, database)
        except Exception:  # The server must keep running. The next day tries again
            logger.exception("retention_failed")
        await asyncio.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":
    settings = Settings()
    configure_logging(settings.log_level)
    print(f"Removed {purge_expired_conversations(Database(settings))} expired conversations")
