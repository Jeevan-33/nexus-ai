"""Public health checks. They must never reveal versions, settings or internals."""

from fastapi import APIRouter

from app.schemas.health import Health, Readiness

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> Health:
    """The process is running."""
    return Health()


@router.get("/health/ready")
def ready() -> Readiness:
    """The application can serve requests. No external dependencies exist yet."""
    return Readiness()
