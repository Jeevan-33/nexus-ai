"""FastAPI application. Start with: uvicorn app.main:create_app --factory"""

import asyncio
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import maintenance
from app.api import health, v1
from app.api.v1.prefix import PREFIX
from app.core.config import Settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import (
    BodyLimitMiddleware,
    ErrorBoundaryMiddleware,
    RequestLogMiddleware,
    SecurityHeadersMiddleware,
)
from app.db.database import Database
from app.rag.ollama import Ollama

FORM_OVERHEAD_BYTES = 64 * 1024


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    retention = asyncio.create_task(maintenance.run_daily(app.state.database))
    if app.state.settings.warm_up_models:
        # A daemon thread: a slow model load never holds up startup or shutdown
        threading.Thread(target=app.state.models.warm_up, daemon=True).start()
    yield
    retention.cancel()
    app.state.database.dispose()
    app.state.models.close()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title="NEXUS AI",
        description="Errors use one format: `{error: {code, message, details, request_id}}`.",
        docs_url="/docs" if settings.is_development else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.is_development else None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    # Connections are opened when first needed, so the app starts without a database
    app.state.database = Database(settings)
    app.state.models = Ollama(settings)
    register_exception_handlers(app)

    # The last one added is the outermost, so a request passes through these bottom to top
    # A file upload may be larger than other requests, by the size of the form around it
    size = settings.upload_max_bytes + FORM_OVERHEAD_BYTES
    uploads = {f"{PREFIX}/datasets": size, f"{PREFIX}/documents": size}
    app.add_middleware(BodyLimitMiddleware, max_bytes=settings.max_request_bytes, larger=uploads)
    app.add_middleware(ErrorBoundaryMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-CSRF-Token"],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestLogMiddleware)

    app.include_router(health.router)
    for router in v1.routers:
        app.include_router(router)
    return app
