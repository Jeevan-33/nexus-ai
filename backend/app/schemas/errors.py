from typing import Any

from pydantic import BaseModel


class ErrorBody(BaseModel):
    code: str
    message: str
    details: list[dict[str, str | int]] = []
    request_id: str | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


def error_docs(*statuses: int) -> dict[int | str, dict[str, Any]]:
    """Tells the API documentation which error statuses use ErrorResponse."""
    return {status: {"model": ErrorResponse} for status in statuses}
