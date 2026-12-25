"""Shapes of the document and assistant APIs."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.schemas.common import GivenPassword, RequestModel

MinRole = Literal["viewer", "analyst", "admin"]
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=1000)]


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    file_name: str
    file_format: str
    size_bytes: int
    min_role: MinRole
    page_count: int
    chunk_count: int
    embedding_model: str
    created_at: datetime
    # Holds text that reads like instructions to an AI. Check answers that cite it
    flagged: bool
    # True: it was indexed with another embedding model and is not searched until reindexed
    needs_reindex: bool = False


class AccessChange(RequestModel):
    min_role: MinRole


class DeleteDocument(RequestModel):
    password: GivenPassword


class QuestionIn(RequestModel):
    question: Question
    conversation_id: UUID | None = None
    # Search only these documents. Others stay unsearched even if you can see them
    document_ids: Annotated[list[UUID], Field(min_length=1, max_length=50)] | None = None


class Citation(BaseModel):
    number: int  # The [n] used in the answer
    document_id: UUID
    chunk_id: UUID
    title: str
    page: int | None
    excerpt: str  # The passage as stored, not as the model retold it
    flagged: bool = False  # The passage reads like instructions to an AI


class MessageOut(BaseModel):
    id: UUID
    role: Literal["user", "assistant"]
    content: str
    status: str | None = None
    citations: list[Citation] = []
    created_at: datetime


class AnswerOut(BaseModel):
    conversation_id: UUID
    message: MessageOut
    # Retrieved but not cited, for the reader to check
    related: list[Citation] = []
    warnings: list[str] = []


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]


class ModelStatus(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    available: bool
    problem: str | None


class AssistantStatus(BaseModel):
    ready: bool
    embedding: ModelStatus
    generation: ModelStatus
