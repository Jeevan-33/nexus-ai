"""Documents and who may see them. Analysts and admins upload; `min_role` limits reading."""

from datetime import timedelta
from typing import BinaryIO
from uuid import UUID, uuid4

from sqlalchemy import Select, delete, func, select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import (
    ConflictError,
    FileRejectedError,
    ForbiddenError,
    NotFoundError,
    RateLimitedError,
    ServiceUnavailableError,
)
from app.db.database import Database
from app.models import Document, DocumentChunk
from app.models.base import now
from app.rag import extract, injection, text
from app.rag.ollama import ModelUnavailable, Ollama
from app.security.principal import Principal, Role
from app.services import audit, auth
from app.services.authorization import require
from app.services.datasets import BUSY, BUSY_RETRY_SECONDS, display_name, save_upload

NOT_FOUND = "Document not found."
NO_TEXT = "No text could be extracted. Scanned pages need OCR, which is not supported."


def visible(who: Principal, *columns) -> Select:
    """The one definition of which documents a person may use. Every read goes through it."""
    roles = [role.stored for role in Role if role <= who.role]
    return select(*(columns or (Document,))).where(
        Document.organization_id == who.organization_id, Document.min_role.in_(roles)
    )


def _find(session: Session, who: Principal, document_id: UUID) -> Document:
    # Hidden and missing look the same, so that a title cannot be probed for
    document = session.scalar(visible(who).where(Document.id == document_id))
    if document is None:
        raise NotFoundError(NOT_FOUND)
    return document


def _record(session, who: Principal, action: str, document_id: UUID, **details) -> None:
    audit.record(
        session,
        action,
        organization_id=who.organization_id,
        actor_user_id=who.user_id,
        session_id=who.session_id,
        caller=who.caller,
        target_type="document",
        target_id=document_id,
        details=details,
    )


def _allowed_level(who: Principal, min_role: str) -> None:
    if Role.from_stored(min_role) > who.role:
        raise ForbiddenError("You cannot restrict a document above your own role.")


def upload(
    database: Database,
    settings: Settings,
    models: Ollama,
    who: Principal,
    stream: BinaryIO,
    file_name: str | None,
    title: str,
    min_role: str,
) -> Document:
    require(database, who, Role.ANALYST)
    _allowed_level(who, min_role)
    with database.tenant(who.organization_id) as session:
        recent = session.scalar(
            select(func.count())
            .select_from(Document)
            .where(
                Document.organization_id == who.organization_id,
                Document.created_at >= now() - timedelta(hours=1),
            )
        )
    if (recent or 0) >= settings.uploads_per_hour:
        raise RateLimitedError("Too many uploads. Try again later.", 3600)

    if not database.import_slots.acquire(blocking=False):
        raise RateLimitedError(BUSY, BUSY_RETRY_SECONDS)
    try:
        path, size, checksum = save_upload(stream, settings)
        try:
            with database.tenant(who.organization_id) as session:
                if session.scalar(visible(who).where(Document.checksum == checksum).limit(1)):
                    raise ConflictError("This exact file has already been uploaded.")
            name = display_name(file_name)
            try:
                file_format = extract.detect_format(path, name)
                pages = extract.extract(
                    path,
                    file_format,
                    settings.document_max_pages,
                    settings.document_max_characters,
                    settings.pdf_timeout_seconds,
                )
                chunks = text.split(text.clean(pages), paged=file_format == "pdf")
                if not chunks:
                    raise extract.DocumentProblem(NO_TEXT)
            except extract.DocumentProblem as problem:
                raise FileRejectedError(
                    "The document was not added.", [{"field": "file", "message": str(problem)}]
                ) from None
        finally:
            path.unlink(missing_ok=True)  # The file is never kept
        title = (title or name)[:200]
        try:
            vectors = models.embed([f"{title}\n{chunk.text}" for chunk in chunks])
        except ModelUnavailable as problem:
            raise ServiceUnavailableError(str(problem)) from None
    finally:
        database.import_slots.release()

    document = Document(
        id=uuid4(),
        organization_id=who.organization_id,
        uploaded_by=who.user_id,
        title=title,
        file_name=name,
        file_format=file_format,
        size_bytes=size,
        checksum=checksum,
        min_role=min_role,
        page_count=len(pages),
        chunk_count=len(chunks),
        embedding_model=settings.embedding_model,
        flagged=any(injection.looks_like_instructions(chunk.text) for chunk in chunks),
    )
    with database.tenant(who.organization_id, who.user_id) as session:
        session.add(document)
        session.flush()
        session.add_all(
            DocumentChunk(
                organization_id=who.organization_id,
                document_id=document.id,
                position=chunk.position,
                page_number=chunk.page,
                content=chunk.text,
                embedding=vector,
                embedding_model=settings.embedding_model,
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        )
        _record(session, who, "document.uploaded", document.id, min_role=min_role)
    return document


def list_documents(database: Database, who: Principal, limit: int, offset: int) -> list[Document]:
    require(database, who, Role.VIEWER)
    query = visible(who).order_by(Document.created_at.desc(), Document.id)
    with database.tenant(who.organization_id) as session:
        return list(session.scalars(query.limit(limit).offset(offset)))


def get(database: Database, who: Principal, document_id: UUID) -> Document:
    require(database, who, Role.VIEWER)
    with database.tenant(who.organization_id) as session:
        return _find(session, who, document_id)


def change_access(database: Database, who: Principal, document_id: UUID, min_role: str) -> Document:
    require(database, who, Role.ANALYST)
    _allowed_level(who, min_role)
    with database.tenant(who.organization_id, who.user_id) as session:
        document = _find(session, who, document_id)
        old = document.min_role
        if old != min_role:
            session.execute(
                update(Document).where(Document.id == document.id).values(min_role=min_role)
            )
            _record(
                session,
                who,
                "document.access_changed",
                document.id,
                old_role=old,
                new_role=min_role,
            )
        session.refresh(document)
    return document


def reindex(
    database: Database, settings: Settings, models: Ollama, who: Principal, document_id: UUID
) -> Document:
    """Embed the stored passages again, after the configured embedding model changed."""
    require(database, who, Role.ANALYST)
    with database.tenant(who.organization_id) as session:
        title = _find(session, who, document_id).title
        rows = session.execute(
            select(DocumentChunk.id, DocumentChunk.content)
            .where(
                DocumentChunk.organization_id == who.organization_id,
                DocumentChunk.document_id == document_id,
            )
            .order_by(DocumentChunk.position)
        ).all()
    try:
        vectors = models.embed([f"{title}\n{row.content}" for row in rows])
    except ModelUnavailable as problem:
        raise ServiceUnavailableError(str(problem)) from None
    model = settings.embedding_model
    with database.tenant(who.organization_id, who.user_id) as session:
        document = _find(session, who, document_id)
        for row, vector in zip(rows, vectors, strict=True):
            session.execute(
                update(DocumentChunk)
                .where(DocumentChunk.id == row.id)
                .values(embedding=vector, embedding_model=model)
            )
        session.execute(
            update(Document).where(Document.id == document_id).values(embedding_model=model)
        )
        session.refresh(document)
    return document


def delete_document(database: Database, who: Principal, document_id: UUID, password: str) -> None:
    """Removes the passages and vectors too. This cannot be undone."""
    require(database, who, Role.ANALYST)
    get(database, who, document_id)  # 404 before asking for anything
    auth.confirm_password(database, who, password, "password")
    with database.tenant(who.organization_id, who.user_id) as session:
        _find(session, who, document_id)
        session.execute(delete(Document).where(Document.id == document_id))
        _record(session, who, "document.deleted", document_id)
