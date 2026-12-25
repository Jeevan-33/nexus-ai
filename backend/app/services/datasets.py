"""Uploading and listing datasets. Analysts and admins upload, everyone can look."""

import hashlib
import re
import tempfile
from datetime import timedelta
from pathlib import Path
from typing import BinaryIO
from uuid import UUID

from sqlalchemy import delete, exists, func, select, text, update
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.core.exceptions import (
    ConflictError,
    FileRejectedError,
    NotFoundError,
    PayloadTooLargeError,
    RateLimitedError,
)
from app.core.logging import logger
from app.db.database import Database
from app.ingestion import pipeline
from app.ingestion.extract import FileProblem, detect_format
from app.ingestion.load import Loader
from app.ingestion.validate import RowProblem
from app.models import Dataset, IngestionError, InventorySnapshot, Product, SalesRecord
from app.models.base import now
from app.security.principal import Principal, Role
from app.services import audit, auth
from app.services.authorization import require

COPY_BLOCK = 1024 * 1024
UPLOAD_WINDOW = timedelta(hours=1)
# An import takes seconds. One still "processing" after this was cut off by a crash or restart
STALE_AFTER = timedelta(minutes=15)
INTERRUPTED = "The import was interrupted. Upload the file again."
SHOWN_PROBLEMS = 20  # In the error reply. All stored problems are listed by /errors
DUPLICATE_FILE = "This exact file has already been uploaded."
BUSY = "The server is busy importing other files. Try again shortly."
BUSY_RETRY_SECONDS = 30
NOT_REPLACEABLE = "That upload can no longer be replaced."


def display_name(raw: str | None) -> str:
    """A name to show people. It is never used as a path, but is still cleaned."""
    name = re.split(r"[\\/]", raw or "")[-1]
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip()[:255]
    return name or "upload"


def save_upload(stream: BinaryIO, settings: Settings) -> tuple[Path, int, str]:
    """Copy the upload to a private temporary file, counting bytes and hashing as it goes."""
    digest, size = hashlib.sha256(), 0
    with tempfile.NamedTemporaryFile(
        dir=settings.upload_temp_dir, prefix="nexus-", suffix=".upload", delete=False
    ) as target:
        path = Path(target.name)
        try:
            while block := stream.read(COPY_BLOCK):
                size += len(block)
                if size > settings.upload_max_bytes:
                    raise PayloadTooLargeError(
                        f"The file is larger than {settings.upload_max_bytes // (1024 * 1024)} MB."
                    )
                digest.update(block)
                target.write(block)
        except BaseException:
            target.close()
            path.unlink(missing_ok=True)
            raise
    return path, size, digest.hexdigest()


def _check_rate(database: Database, who: Principal, settings: Settings) -> None:
    with database.tenant(who.organization_id) as session:
        recent = session.scalar(
            select(func.count())
            .select_from(Dataset)
            .where(
                Dataset.organization_id == who.organization_id,
                Dataset.created_at >= now() - UPLOAD_WINDOW,
            )
        )
    if (recent or 0) >= settings.uploads_per_hour:
        raise RateLimitedError(
            "Too many uploads. Try again later.", int(UPLOAD_WINDOW.total_seconds())
        )


def upload(
    database: Database,
    settings: Settings,
    who: Principal,
    kind: str,
    stream: BinaryIO,
    file_name: str | None,
    replaces: UUID | None = None,
    password: str = "",
    keep_repeats: bool = False,
) -> Dataset:
    require(database, who, Role.ANALYST)
    _check_rate(database, who, settings)
    if replaces:
        old = get(database, who, replaces)
        if old.kind != kind or old.status != "completed":
            raise ConflictError(NOT_REPLACEABLE)
        auth.confirm_password(database, who, password, "password")

    if not database.import_slots.acquire(blocking=False):
        raise RateLimitedError(BUSY, BUSY_RETRY_SECONDS)
    try:
        path, size, checksum = save_upload(stream, settings)
        try:
            return _process(
                database, settings, who, kind, path, size, checksum, file_name,
                replaces, keep_repeats,
            )  # fmt: skip
        finally:
            path.unlink(missing_ok=True)  # The file is never kept. Only the rows are
    finally:
        database.import_slots.release()


def delete_dataset(database: Database, who: Principal, dataset_id: UUID, password: str) -> None:
    """Remove an upload and every row it brought. This cannot be undone."""
    require(database, who, Role.ANALYST)
    get(database, who, dataset_id)  # 404 before asking for anything
    auth.confirm_password(database, who, password, "password")
    with database.tenant(who.organization_id, who.user_id) as session:
        _lock_organization(session, who)
        dataset = _find(session, who, dataset_id)
        if dataset is None:
            raise NotFoundError("Dataset not found.")
        if dataset.status == "processing":
            raise ConflictError("That upload is still being imported.")
        _remove(session, who, dataset_id)
        _audit(session, who, "dataset.deleted", dataset_id, dataset.kind)


def _lock_organization(session, who: Principal) -> None:
    """One change to an organization's data at a time, until the transaction ends.

    Without it, a delete could remove a product that a running import is about to use.
    """
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"datasets:{who.organization_id}"},
    )


def _find(session, who: Principal, dataset_id: UUID) -> Dataset | None:
    return session.scalar(
        select(Dataset).where(
            Dataset.organization_id == who.organization_id, Dataset.id == dataset_id
        )
    )


def _remove(session, who: Principal, dataset_id: UUID) -> None:
    """The dataset's rows go with it. So do products that nothing refers to any more."""
    session.execute(
        delete(Dataset).where(
            Dataset.organization_id == who.organization_id, Dataset.id == dataset_id
        )
    )
    session.execute(
        delete(Product).where(
            Product.organization_id == who.organization_id,
            Product.supplier_id.is_(None),
            ~exists().where(SalesRecord.product_id == Product.id),
            ~exists().where(InventorySnapshot.product_id == Product.id),
        )
    )


def _process(
    database: Database,
    settings: Settings,
    who: Principal,
    kind: str,
    path: Path,
    size: int,
    checksum: str,
    file_name: str | None,
    replaces: UUID | None,
    keep_repeats: bool,
) -> Dataset:
    try:
        if size == 0:
            raise FileProblem("The file is empty.")
        file_format = detect_format(path)
    except FileProblem as problem:
        # Same shape as every other rejection. There is no dataset record to point to yet
        raise FileRejectedError(
            "The file was not imported. Nothing was saved.",
            [{"field": "file", "message": str(problem)}],
        ) from None

    dataset = Dataset(
        organization_id=who.organization_id,
        uploaded_by=who.user_id,
        kind=kind,
        status="processing",
        file_name=display_name(file_name),
        file_format=file_format,
        size_bytes=size,
        checksum=checksum,
    )
    try:
        with database.tenant(who.organization_id, who.user_id) as session:
            _close_interrupted(session, who, checksum)
            taken = session.scalar(
                select(func.count())
                .select_from(Dataset)
                .where(
                    Dataset.organization_id == who.organization_id,
                    Dataset.checksum == checksum,
                    Dataset.status != "rejected",
                )
            )
            if taken:
                raise ConflictError(DUPLICATE_FILE)
            session.add(dataset)
    except IntegrityError:
        raise ConflictError(DUPLICATE_FILE) from None

    try:
        with database.tenant(who.organization_id, who.user_id) as session:
            _lock_organization(session, who)
            if replaces:
                # In the same transaction as the import: a rejected file keeps the old data
                if _find(session, who, replaces) is None:
                    raise ConflictError(NOT_REPLACEABLE)
                _remove(session, who, replaces)
            loader = Loader(session, who.organization_id, dataset.id, kind)
            outcome = pipeline.run(
                path,
                file_format,
                kind,
                loader,
                settings.upload_max_rows,
                settings.upload_max_columns,
                keep_repeats,
            )
            session.execute(
                update(Dataset)
                .where(Dataset.id == dataset.id)
                .values(
                    status="completed",
                    rows_total=outcome.rows_total,
                    rows_imported=outcome.rows_imported,
                    rows_duplicate=outcome.rows_duplicate,
                    date_from=outcome.date_from,
                    date_to=outcome.date_to,
                    completed_at=now(),
                )
            )
            action = "dataset.replaced" if replaces else "dataset.imported"
            _audit(session, who, action, dataset.id, kind)
    except pipeline.Rejected as rejected:
        problems, rows_total = rejected.problems, rejected.rows_total
    except ConflictError:
        _record_rejection(
            database, who, dataset.id, kind, [RowProblem(None, None, NOT_REPLACEABLE)], 0
        )
        raise
    except Exception:
        # A bug or a database error must not leave the dataset "processing" or leak details
        logger.exception("import_failed")
        problems = [RowProblem(None, None, "The file could not be imported.")]
        rows_total = 0
    else:
        return get(database, who, dataset.id)

    _record_rejection(database, who, dataset.id, kind, problems, rows_total)
    raise FileRejectedError(
        "The file was not imported. Nothing was saved.",
        [
            *(
                {
                    "field": f"row {p.row}" if p.row else "file",
                    "message": p.message,
                }
                for p in problems[:SHOWN_PROBLEMS]
            ),
            {"field": "dataset", "message": str(dataset.id)},
        ],
    )


def _close_interrupted(session, who: Principal, checksum: str) -> None:
    """Free a file whose earlier import never finished. Its rows were rolled back."""
    stale = session.scalars(
        update(Dataset)
        .where(
            Dataset.organization_id == who.organization_id,
            Dataset.checksum == checksum,
            Dataset.status == "processing",
            Dataset.created_at < now() - STALE_AFTER,
        )
        .values(status="rejected")
        .returning(Dataset.id)
    ).all()
    session.add_all(
        IngestionError(
            organization_id=who.organization_id, dataset_id=dataset_id, message=INTERRUPTED
        )
        for dataset_id in stale
    )


def warnings_for(database: Database, who: Principal, dataset: Dataset) -> list[str]:
    """Things worth a person's attention about a file that was imported."""
    if dataset.kind != "sales":
        return []  # For stock, the later upload simply wins
    with database.tenant(who.organization_id) as session:
        overlapping = session.scalar(
            select(func.count())
            .select_from(Dataset)
            .where(
                Dataset.organization_id == who.organization_id,
                Dataset.id != dataset.id,
                Dataset.kind == "sales",
                Dataset.status == "completed",
                Dataset.date_from <= dataset.date_to,
                Dataset.date_to >= dataset.date_from,
            )
        )
    if not overlapping:
        return []
    return [
        f"{overlapping} earlier sales upload(s) cover some of the same dates. If they hold the "
        "same sales, those are now counted twice."
    ]


def _audit(session, who: Principal, action: str, dataset_id: UUID, kind: str) -> None:
    audit.record(
        session,
        action,
        organization_id=who.organization_id,
        actor_user_id=who.user_id,
        session_id=who.session_id,
        caller=who.caller,
        target_type="dataset",
        target_id=dataset_id,
        details={"kind": kind},
    )


def _record_rejection(
    database: Database,
    who: Principal,
    dataset_id: UUID,
    kind: str,
    problems: list[RowProblem],
    rows_total: int,
) -> None:
    with database.tenant(who.organization_id, who.user_id) as session:
        session.execute(
            update(Dataset)
            .where(Dataset.id == dataset_id)
            .values(status="rejected", rows_total=rows_total)
        )
        session.add_all(
            IngestionError(
                organization_id=who.organization_id,
                dataset_id=dataset_id,
                row_number=problem.row,
                column_name=problem.column,
                message=problem.message[:200],
            )
            for problem in problems
        )
        _audit(session, who, "dataset.rejected", dataset_id, kind)


def list_datasets(database: Database, who: Principal, limit: int, offset: int) -> list[Dataset]:
    require(database, who, Role.VIEWER)
    with database.tenant(who.organization_id) as session:
        return list(
            session.scalars(
                select(Dataset)
                .where(Dataset.organization_id == who.organization_id)
                .order_by(Dataset.created_at.desc(), Dataset.id)
                .limit(limit)
                .offset(offset)
            )
        )


def get(database: Database, who: Principal, dataset_id: UUID) -> Dataset:
    require(database, who, Role.VIEWER)
    with database.tenant(who.organization_id) as session:
        dataset = session.scalar(
            select(Dataset).where(
                Dataset.organization_id == who.organization_id, Dataset.id == dataset_id
            )
        )
    if dataset is None:
        raise NotFoundError("Dataset not found.")
    return dataset


def list_errors(database: Database, who: Principal, dataset_id: UUID) -> list[IngestionError]:
    get(database, who, dataset_id)  # 404 for another organization's dataset
    with database.tenant(who.organization_id) as session:
        return list(
            session.scalars(
                select(IngestionError)
                .where(
                    IngestionError.organization_id == who.organization_id,
                    IngestionError.dataset_id == dataset_id,
                )
                .order_by(IngestionError.row_number.nulls_first(), IngestionError.id)
            )
        )
