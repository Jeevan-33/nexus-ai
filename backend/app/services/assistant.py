"""Answering questions from the documents a person may see, with sources and history."""

import re
import threading
import time
from collections import defaultdict, deque
from uuid import UUID, uuid4

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import NotFoundError, RateLimitedError, ServiceUnavailableError
from app.core.logging import logger
from app.db.database import Database
from app.models import Conversation, Document, DocumentChunk, Message
from app.models.base import now
from app.rag import injection, prompt
from app.rag.ollama import ModelUnavailable, Ollama
from app.security.principal import Principal, Role
from app.services.authorization import require
from app.services.documents import visible

HIDDEN = "This answer used a document that was deleted or that you can no longer access."
# A short question, or one that points back, is also searched together with the previous one
POINTS_BACK = re.compile(r"(?i)\b(it|its|they|them|their|that|this|those|these|he|she|same)\b")
SHORT_WORDS = 5
EXCERPT_CHARACTERS = 1200
BUSY = "The assistant is busy with another question. Try again shortly."

_asked: dict[UUID, deque[float]] = defaultdict(deque)
_asked_lock = threading.Lock()


def _count_question(who: Principal, limit: int) -> None:
    """In memory, so that deleting a conversation does not reset it. Per server process."""
    with _asked_lock:
        times = _asked[who.user_id]
        while times and times[0] < time.monotonic() - 3600:
            times.popleft()
        if len(times) >= limit:
            raise RateLimitedError("Too many questions. Try again later.", 3600)
        times.append(time.monotonic())


# ---- conversations --------------------------------------------------------------------------


def _conversation(session: Session, who: Principal, conversation_id: UUID) -> Conversation:
    found = session.scalar(
        select(Conversation).where(
            Conversation.organization_id == who.organization_id,
            Conversation.user_id == who.user_id,
            Conversation.id == conversation_id,
        )
    )
    if found is None:
        raise NotFoundError("Conversation not found.")
    return found


def _messages(session: Session, who: Principal, conversation_id: UUID) -> list[dict]:
    """Messages as this person may see them now. Access is checked again on every read."""
    rows = list(
        session.scalars(
            select(Message)
            .where(
                Message.organization_id == who.organization_id,
                Message.conversation_id == conversation_id,
            )
            # "user" before "assistant" if the two have the same time
            .order_by(Message.created_at, Message.role.desc())
        )
    )
    used = {UUID(d) for row in rows for d in row.document_ids}
    allowed = set()
    if used:
        allowed = {
            str(i) for i in session.scalars(visible(who, Document.id).where(Document.id.in_(used)))
        }
    result = []
    for row in rows:
        hidden = not set(row.document_ids) <= allowed
        result.append(
            {
                "id": row.id,
                "role": row.role,
                "content": HIDDEN if hidden else row.content,
                "status": "hidden" if hidden else row.status,
                "citations": [] if hidden else row.citations,
                "document_ids": [] if hidden else row.document_ids,
                "created_at": row.created_at,
            }
        )
    return result


def list_conversations(
    database: Database, who: Principal, limit: int, offset: int
) -> list[Conversation]:
    require(database, who, Role.VIEWER)
    query = (
        select(Conversation)
        .where(
            Conversation.organization_id == who.organization_id,
            Conversation.user_id == who.user_id,
        )
        .order_by(Conversation.updated_at.desc(), Conversation.id)
        .limit(limit)
        .offset(offset)
    )
    with database.tenant(who.organization_id, who.user_id) as session:
        return list(session.scalars(query))


def get_conversation(database: Database, who: Principal, conversation_id: UUID) -> dict:
    require(database, who, Role.VIEWER)
    with database.tenant(who.organization_id, who.user_id) as session:
        found = _conversation(session, who, conversation_id)
        return {
            "id": found.id,
            "title": found.title,
            "created_at": found.created_at,
            "updated_at": found.updated_at,
            "messages": _messages(session, who, conversation_id),
        }


def delete_conversation(database: Database, who: Principal, conversation_id: UUID) -> None:
    require(database, who, Role.VIEWER)
    with database.tenant(who.organization_id, who.user_id) as session:
        _conversation(session, who, conversation_id)
        session.execute(delete(Conversation).where(Conversation.id == conversation_id))


# ---- retrieval ------------------------------------------------------------------------------


def search(
    session: Session,
    settings: Settings,
    who: Principal,
    vector: list[float],
    document_ids: list[UUID] | None = None,
) -> list[dict]:
    """The nearest passages among those this person may see, closest first.

    Permissions are part of the query, so passages they cannot see are never ranked,
    counted or returned. Row-Level Security limits it to the organization as well.
    """
    distance = DocumentChunk.embedding.cosine_distance(vector)
    query = (
        visible(
            who,
            DocumentChunk.id,
            DocumentChunk.document_id,
            DocumentChunk.page_number,
            DocumentChunk.content,
            Document.title,
            distance.label("distance"),
        )
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(
            DocumentChunk.organization_id == who.organization_id,
            # Vectors from different models cannot be compared
            DocumentChunk.embedding_model == settings.embedding_model,
        )
        .order_by(distance, DocumentChunk.id)
        .limit(settings.retrieval_top_k)
    )
    if document_ids:
        query = query.where(Document.id.in_(document_ids))
    return [
        {
            "chunk_id": row.id,
            "document_id": row.document_id,
            "title": row.title,
            "page": row.page_number,
            "text": row.content,
            "score": 1 - float(row.distance),
        }
        for row in session.execute(query)
    ]


def retrieve(
    database: Database,
    settings: Settings,
    models: Ollama,
    who: Principal,
    question: str,
    previous: str | None,
    document_ids: list[UUID] | None,
) -> list[dict]:
    queries = [question]
    if previous and (POINTS_BACK.search(question) or len(question.split()) <= SHORT_WORDS):
        queries.append(f"{previous} {question}")
    vectors = [models.embed([q], query=True)[0] for q in queries]
    best: dict[UUID, dict] = {}
    with database.tenant(who.organization_id) as session:
        for vector in vectors:
            for hit in search(session, settings, who, vector, document_ids):
                if hit["score"] > best.get(hit["chunk_id"], {"score": -2})["score"]:
                    best[hit["chunk_id"]] = hit
    ranked = sorted(best.values(), key=lambda h: (-h["score"], str(h["chunk_id"])))
    close = [h for h in ranked if h["score"] >= settings.retrieval_min_similarity]
    return close[: settings.retrieval_top_k]


# ---- answering ------------------------------------------------------------------------------


def _citation(number: int, hit: dict) -> dict:
    return {
        "number": number,
        "document_id": str(hit["document_id"]),
        "chunk_id": str(hit["chunk_id"]),
        "title": hit["title"],
        "page": hit["page"],
        "excerpt": hit["text"][:EXCERPT_CHARACTERS],
        "flagged": injection.looks_like_instructions(hit["text"]),
    }


def ask(
    database: Database,
    settings: Settings,
    models: Ollama,
    who: Principal,
    question: str,
    conversation_id: UUID | None,
    document_ids: list[UUID] | None,
) -> dict:
    require(database, who, Role.VIEWER)
    history: list[dict] = []
    if conversation_id:
        with database.tenant(who.organization_id, who.user_id) as session:
            _conversation(session, who, conversation_id)
            history = _messages(session, who, conversation_id)
    _count_question(who, settings.questions_per_hour)

    if not database.generation_slots.acquire(blocking=False):
        raise RateLimitedError(BUSY, 15)
    asked_at, started = now(), time.monotonic()
    try:
        # A hidden answer is left out, so it cannot shape a later one
        usable = [m for m in history if m["status"] != "hidden"]
        previous = next((m["content"] for m in reversed(usable) if m["role"] == "user"), None)
        hits = retrieve(database, settings, models, who, question, previous, document_ids)
        answer, used = prompt.Answer("not_found", prompt.NOT_FOUND, [], []), 0
        passages = [prompt.Passage(h["title"], h["page"], h["text"]) for h in hits]
        if passages:  # With nothing relevant, the model is not asked: it might invent
            messages, used = prompt.build(
                question,
                passages,
                [(m["role"], m["content"]) for m in usable],
                settings.llm_context_tokens - settings.llm_answer_tokens,
            )
            reply = models.chat(messages, prompt.ANSWER_SCHEMA)
            answer = prompt.read(reply, passages[:used], question)
    except ModelUnavailable as problem:
        raise ServiceUnavailableError(str(problem)) from None
    finally:
        database.generation_slots.release()

    latency = int((time.monotonic() - started) * 1000)
    hits = hits[:used]
    citations = [_citation(n, hits[n - 1]) for n in answer.sources]
    related = [_citation(n, h) for n, h in enumerate(hits, 1) if n not in answer.sources]
    # What the passages and the earlier messages came from
    sources = {str(h["document_id"]) for h in hits}
    if used:
        sources |= {d for m in usable for d in m["document_ids"]}

    reply_message = Message(
        id=uuid4(),
        organization_id=who.organization_id,
        role="assistant",
        content=answer.text,
        status=answer.status,
        citations=citations,
        document_ids=sorted(sources),
        model=settings.llm_model if used else None,
        latency_ms=latency,
        created_at=now(),
    )
    with database.tenant(who.organization_id, who.user_id) as session:
        if conversation_id:
            _conversation(session, who, conversation_id)
            session.execute(
                update(Conversation)
                .where(Conversation.id == conversation_id)
                .values(updated_at=now())
            )
        else:
            conversation = Conversation(
                organization_id=who.organization_id,
                user_id=who.user_id,
                title=question[:200],
            )
            session.add(conversation)
            session.flush()
            conversation_id = conversation.id
        reply_message.conversation_id = conversation_id
        session.add_all(
            [
                Message(
                    organization_id=who.organization_id,
                    conversation_id=conversation_id,
                    role="user",
                    content=question,
                    created_at=asked_at,
                ),
                reply_message,
            ]
        )
    # Never the question or the answer: only what is needed to watch reliability
    logger.info("assistant_answer", extra={"status": answer.status, "duration_ms": latency})

    warnings = []
    # Also when it was only read, not cited: it may still have steered the answer
    suspect = sorted({h["title"] for h in hits if injection.looks_like_instructions(h["text"])})
    if suspect:
        warnings.append(
            "Text that looks like instructions to the AI was found in: "
            f"{', '.join(suspect)}. Check this answer against its sources."
        )
    if answer.unverified_numbers:
        warnings.append(
            "These figures are not in the cited passages, so check them: "
            + ", ".join(answer.unverified_numbers[:10])
        )
    return {
        "conversation_id": conversation_id,
        "message": {
            "id": reply_message.id,
            "role": "assistant",
            "content": reply_message.content,
            "status": answer.status,
            "citations": citations,
            "created_at": reply_message.created_at,
        },
        "related": related,
        "warnings": warnings,
    }
