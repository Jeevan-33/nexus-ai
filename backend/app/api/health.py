"""Public health checks. They must never reveal versions, settings or internals.

They stay outside /api/v1: monitoring tools need an address that never changes.
"""

from collections.abc import Callable

from fastapi import APIRouter

from app.api.dependencies import ReadinessChecksDep
from app.core.exceptions import ServiceUnavailableError
from app.core.logging import logger
from app.schemas.errors import error_docs
from app.schemas.health import Health, Readiness

router = APIRouter(tags=["health"])


def passes(check: Callable[[], bool]) -> bool:
    try:
        return check()
    except Exception:
        logger.exception("readiness_check_error")
        return False


@router.get("/health")
def health() -> Health:
    """The process is running."""
    return Health()


@router.get("/health/ready", responses=error_docs(503))
def ready(checks: ReadinessChecksDep) -> Readiness:
    """The application can serve requests."""
    failed = [name for name, check in checks.items() if not passes(check)]
    if failed:
        # Which check failed goes to the log only
        logger.warning("readiness_failed", extra={"failed_checks": failed})
        raise ServiceUnavailableError("The service is not ready.")
    return Readiness()
