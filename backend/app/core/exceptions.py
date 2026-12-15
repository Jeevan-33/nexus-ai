"""Errors that services may raise. They know nothing about HTTP."""

Details = list[dict[str, str | int]]


class AppError(Exception):
    """An expected failure. The message is shown to the caller, so keep internals out of it."""

    code = "bad_request"

    def __init__(self, message: str, details: Details | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or []


class InvalidInputError(AppError):
    code = "validation_error"


class AuthenticationError(AppError):
    code = "not_authenticated"


class ForbiddenError(AppError):
    code = "forbidden"


class NotFoundError(AppError):
    code = "not_found"


class ConflictError(AppError):
    code = "conflict"


class RateLimitedError(AppError):
    code = "rate_limited"

    def __init__(self, message: str, retry_after_seconds: int) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class ServiceUnavailableError(AppError):
    code = "service_unavailable"
