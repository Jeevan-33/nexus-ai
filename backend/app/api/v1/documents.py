"""Documents for the knowledge assistant."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request
from fastapi.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from app.api.dependencies import DatabaseDep, ModelsDep, PrincipalDep, SettingsDep
from app.api.v1.prefix import PREFIX
from app.core.exceptions import FileRejectedError
from app.models import Document
from app.schemas.errors import error_docs
from app.schemas.knowledge import AccessChange, DeleteDocument, DocumentOut
from app.services import documents

router = APIRouter(
    prefix=f"{PREFIX}/documents", tags=["documents"], responses=error_docs(401, 403, 422)
)

UPLOAD_BODY = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["file"],
                    "properties": {
                        "file": {"type": "string", "format": "binary"},
                        "title": {"type": "string", "maxLength": 200},
                        "min_role": {"type": "string", "enum": ["viewer", "analyst", "admin"]},
                    },
                }
            }
        },
    }
}


def _out(document: Document, settings) -> DocumentOut:
    result = DocumentOut.model_validate(document)
    result.needs_reindex = document.embedding_model != settings.embedding_model
    return result


@router.post(
    "", status_code=201, openapi_extra=UPLOAD_BODY, responses=error_docs(409, 413, 429, 503)
)
async def upload_document(
    request: Request,
    who: PrincipalDep,
    database: DatabaseDep,
    settings: SettingsDep,
    models: ModelsDep,
) -> DocumentOut:
    """Add a PDF, text or Markdown file. Only its text is kept, in passages."""
    async with request.form(max_files=1, max_fields=3, max_part_size=1024) as form:
        file, title = form.get("file"), str(form.get("title") or "").strip()
        min_role = str(form.get("min_role") or "viewer")
        if not isinstance(file, UploadFile):
            raise FileRejectedError("Attach a file in the 'file' field.")
        if min_role not in ("viewer", "analyst", "admin"):
            raise FileRejectedError("'min_role' must be viewer, analyst or admin.")
        if len(title) > 200 or not title.isprintable():
            raise FileRejectedError("The title must be at most 200 printable characters.")
        document = await run_in_threadpool(
            documents.upload,
            database,
            settings,
            models,
            who,
            file.file,
            file.filename,
            title,
            min_role,
        )
    return _out(document, settings)


@router.get("")
def list_documents(
    who: PrincipalDep,
    database: DatabaseDep,
    settings: SettingsDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> list[DocumentOut]:
    return [_out(d, settings) for d in documents.list_documents(database, who, limit, offset)]


@router.get("/{document_id}", responses=error_docs(404))
def get_document(
    document_id: UUID, who: PrincipalDep, database: DatabaseDep, settings: SettingsDep
) -> DocumentOut:
    return _out(documents.get(database, who, document_id), settings)


@router.patch("/{document_id}", responses=error_docs(404))
def change_access(
    document_id: UUID,
    body: AccessChange,
    who: PrincipalDep,
    database: DatabaseDep,
    settings: SettingsDep,
) -> DocumentOut:
    """Change the lowest role that may see the document."""
    return _out(documents.change_access(database, who, document_id, body.min_role), settings)


@router.post("/{document_id}/reindex", responses=error_docs(404, 503))
def reindex(
    document_id: UUID,
    who: PrincipalDep,
    database: DatabaseDep,
    settings: SettingsDep,
    models: ModelsDep,
) -> DocumentOut:
    return _out(documents.reindex(database, settings, models, who, document_id), settings)


@router.delete("/{document_id}", status_code=204, responses=error_docs(404, 429))
def delete_document(
    document_id: UUID, body: DeleteDocument, who: PrincipalDep, database: DatabaseDep
) -> None:
    """Remove the document, its passages and vectors. The password is asked again."""
    documents.delete_document(database, who, document_id, body.password)
