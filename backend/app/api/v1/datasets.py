"""Dataset uploads. The file is read only after the caller is known to be allowed."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request
from fastapi.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from app.api.dependencies import DatabaseDep, PrincipalDep, SettingsDep
from app.api.v1.prefix import PREFIX
from app.core.exceptions import FileRejectedError
from app.schemas.datasets import ConfirmPassword, DatasetOut, IngestionErrorOut
from app.schemas.errors import error_docs
from app.services import datasets

KINDS = ("sales", "inventory")
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=1_000_000)]

router = APIRouter(
    prefix=f"{PREFIX}/datasets", tags=["datasets"], responses=error_docs(401, 403, 422)
)

UPLOAD_BODY = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["kind", "file"],
                    "properties": {
                        "kind": {"type": "string", "enum": list(KINDS)},
                        "file": {"type": "string", "format": "binary"},
                        "keep_repeats": {"type": "boolean", "default": False},
                        "replaces": {"type": "string", "format": "uuid"},
                        "password": {"type": "string", "description": "Needed with replaces"},
                    },
                }
            }
        },
    }
}


@router.post(
    "",
    status_code=201,
    openapi_extra=UPLOAD_BODY,
    responses=error_docs(409, 413, 422, 429),
)
async def upload_dataset(
    request: Request, who: PrincipalDep, database: DatabaseDep, settings: SettingsDep
) -> DatasetOut:
    """Import a sales or inventory file (.csv or .xlsx). A file with any bad row imports nothing."""
    # Parsed here, after sign-in, so an anonymous caller cannot make the server read a file
    async with request.form(max_files=1, max_fields=4, max_part_size=1024) as form:
        kind, file = form.get("kind"), form.get("file")
        if kind not in KINDS:
            raise FileRejectedError("Choose what the file contains: sales or inventory.")
        if not isinstance(file, UploadFile):
            raise FileRejectedError("Attach a file in the 'file' field.")
        try:
            replaces = UUID(str(form["replaces"])) if form.get("replaces") else None
        except ValueError:
            raise FileRejectedError("'replaces' is not a dataset id.") from None
        dataset = await run_in_threadpool(
            datasets.upload,
            database,
            settings,
            who,
            str(kind),
            file.file,
            file.filename,
            replaces,
            str(form.get("password") or ""),
            form.get("keep_repeats") == "true",
        )
    result = DatasetOut.model_validate(dataset)
    result.warnings = await run_in_threadpool(datasets.warnings_for, database, who, dataset)
    return result


@router.get("")
def list_datasets(
    who: PrincipalDep, database: DatabaseDep, limit: Limit = 50, offset: Offset = 0
) -> list[DatasetOut]:
    return [
        DatasetOut.model_validate(item)
        for item in datasets.list_datasets(database, who, limit, offset)
    ]


@router.get("/{dataset_id}", responses=error_docs(404))
def get_dataset(dataset_id: UUID, who: PrincipalDep, database: DatabaseDep) -> DatasetOut:
    return DatasetOut.model_validate(datasets.get(database, who, dataset_id))


@router.delete("/{dataset_id}", status_code=204, responses=error_docs(404, 409, 429))
def delete_dataset(
    dataset_id: UUID, body: ConfirmPassword, who: PrincipalDep, database: DatabaseDep
) -> None:
    """Remove an upload and its rows. Cannot be undone, so the password is asked again."""
    datasets.delete_dataset(database, who, dataset_id, body.password)


@router.get("/{dataset_id}/errors", responses=error_docs(404))
def dataset_errors(
    dataset_id: UUID, who: PrincipalDep, database: DatabaseDep
) -> list[IngestionErrorOut]:
    """Why a file was rejected. Row and column only, never the values."""
    return [
        IngestionErrorOut.model_validate(item)
        for item in datasets.list_errors(database, who, dataset_id)
    ]
