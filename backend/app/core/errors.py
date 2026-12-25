"""Turns every error into the one format described in docs/API_DESIGN.md."""

from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException

from app.core.context import request_id_var
from app.core.exceptions import (
    AppError,
    AuthenticationError,
    ConflictError,
    Details,
    FileRejectedError,
    ForbiddenError,
    InsufficientDataError,
    InvalidInputError,
    NotFoundError,
    PayloadTooLargeError,
    RateLimitedError,
    ServiceUnavailableError,
)
from app.core.logging import logger
from app.schemas.errors import ErrorBody, ErrorResponse

APP_ERROR_STATUS: dict[type[AppError], int] = {
    AuthenticationError: 401,
    ForbiddenError: 403,
    NotFoundError: 404,
    ConflictError: 409,
    PayloadTooLargeError: 413,
    FileRejectedError: 422,
    InvalidInputError: 422,
    InsufficientDataError: 422,
    RateLimitedError: 429,
    ServiceUnavailableError: 503,
}
HTTP_CODES = {
    400: "bad_request",
    404: "not_found",
    405: "method_not_allowed",
    413: "payload_too_large",
}
# Keeps a hostile request from producing an enormous answer
MAX_DETAILS = 20
MAX_FIELD_LENGTH = 100


def error_response(
    status: int,
    code: str,
    message: str,
    details: Details | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = ErrorResponse(
        error=ErrorBody(
            code=code,
            message=message,
            details=details or [],
            request_id=request_id_var.get(),
        )
    )
    return JSONResponse(body.model_dump(), status_code=status, headers=headers)


async def handle_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    # Only where and why. The rejected value is never sent back: it may be a password
    details: Details = [
        {
            "field": ".".join(str(part) for part in error["loc"])[:MAX_FIELD_LENGTH],
            "message": error["msg"],
        }
        for error in exc.errors()[:MAX_DETAILS]
    ]
    return error_response(422, InvalidInputError.code, "The request is not valid.", details)


async def handle_http_error(_: Request, exc: HTTPException) -> JSONResponse:
    """Errors raised by the framework itself, such as unknown path or wrong method."""
    message = exc.detail if isinstance(exc.detail, str) else HTTPStatus(exc.status_code).phrase
    code = HTTP_CODES.get(exc.status_code, "http_error")
    # Headers such as Allow on a 405 must survive
    return error_response(exc.status_code, code, message, headers=exc.headers)


async def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
    status = APP_ERROR_STATUS.get(type(exc), 400)
    headers = None
    if isinstance(exc, AuthenticationError):
        headers = {"WWW-Authenticate": "Bearer"}
    elif isinstance(exc, RateLimitedError):
        headers = {"Retry-After": str(exc.retry_after_seconds)}
    return error_response(status, exc.code, exc.message, exc.details, headers)


async def handle_database_unavailable(_: Request, exc: OperationalError) -> JSONResponse:
    logger.error("database_unavailable", exc_info=exc)
    return error_response(503, ServiceUnavailableError.code, "The service is not available.")


def register_exception_handlers(app: FastAPI) -> None:
    """Unexpected exceptions are handled by ErrorBoundaryMiddleware instead."""
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(HTTPException, handle_http_error)
    app.add_exception_handler(AppError, handle_app_error)
    app.add_exception_handler(OperationalError, handle_database_unavailable)
