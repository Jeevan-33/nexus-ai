"""Report downloads. Analysts and admins only."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.responses import Response, StreamingResponse

from app.api.dependencies import DatabaseDep, PrincipalDep
from app.api.v1.prefix import PREFIX
from app.schemas.errors import error_docs
from app.services import reports
from app.services.analytics import DateRange

router = APIRouter(
    prefix=f"{PREFIX}/reports", tags=["reports"], responses=error_docs(401, 403, 422)
)

# Never cached, never guessed to be something else, always saved rather than shown
HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


@router.get("/export", response_class=Response)
def export_report(
    who: PrincipalDep,
    database: DatabaseDep,
    report: Annotated[str, Query(pattern=f"^({'|'.join(reports.REPORTS)})$")],
    file_format: Annotated[str, Query(alias="format", pattern="^(csv|xlsx)$")] = "csv",
    start: Annotated[date | None, Query(alias="from")] = None,
    end: Annotated[date | None, Query(alias="to")] = None,
) -> Response:
    """Download a report. `full` (Excel only) holds every table, one per sheet."""
    result = reports.export(database, who, report, file_format, DateRange(start, end))
    headers = {**HEADERS, "Content-Disposition": f'attachment; filename="{result.filename}"'}
    if isinstance(result.body, bytes):
        return Response(result.body, media_type=result.media_type, headers=headers)
    return StreamingResponse(result.body, media_type=result.media_type, headers=headers)
