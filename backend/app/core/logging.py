"""One JSON object per log line.

Only listed fields are written. Request bodies, query strings, headers and exception
messages are left out, because any of them can carry personal data or secrets.
"""

import json
import logging
import traceback
from datetime import UTC, datetime
from pathlib import Path

from app.core.context import request_id_var

LOGGER_NAME = "nexus"
HANDLER_NAME = "nexus-console"
EXTRA_FIELDS = (
    "method",
    "route",
    "status",
    "duration_ms",
    "user_id",
    "organization_id",
    "failed_checks",
    "removed",
)

logger = logging.getLogger(LOGGER_NAME)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, object] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": record.getMessage(),
        }
        if request_id := request_id_var.get():
            entry["request_id"] = request_id
        entry.update({f: getattr(record, f) for f in EXTRA_FIELDS if hasattr(record, f)})
        if record.exc_info and record.exc_info[0]:
            entry["exception"] = record.exc_info[0].__name__
            entry["traceback"] = [
                f"{Path(frame.filename).name}:{frame.lineno} {frame.name}"
                for frame in traceback.extract_tb(record.exc_info[2])
            ]
        return json.dumps(entry, default=str)


def configure_logging(level: str) -> None:
    """Safe to call more than once."""
    handler = logging.StreamHandler()
    handler.set_name(HANDLER_NAME)
    handler.setFormatter(JsonFormatter())
    for old in [h for h in logger.handlers if h.name == HANDLER_NAME]:
        logger.removeHandler(old)
    logger.addHandler(handler)
    logger.propagate = False
    logger.setLevel(level)
    # Uvicorn has already added a plain text handler. Replace it, or lines appear twice
    server = logging.getLogger("uvicorn")
    server.handlers = [handler]
    server.propagate = False
    # Uvicorn's access log records query strings. RequestLogMiddleware replaces it
    logging.getLogger("uvicorn.access").disabled = True
