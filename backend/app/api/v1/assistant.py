"""Questions about documents, and each person's own conversations."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Query

from app.api.dependencies import DatabaseDep, ModelsDep, PrincipalDep, SettingsDep
from app.api.v1.prefix import PREFIX
from app.schemas.errors import error_docs
from app.schemas.knowledge import (
    AnswerOut,
    AssistantStatus,
    ConversationDetail,
    ConversationOut,
    ModelStatus,
    QuestionIn,
)
from app.services import assistant

router = APIRouter(
    prefix=f"{PREFIX}/assistant", tags=["assistant"], responses=error_docs(401, 403, 422)
)


@router.get("/status")
def status(who: PrincipalDep, models: ModelsDep) -> AssistantStatus:
    """Whether Ollama is reachable and the configured models can be used."""
    embedding, generation = (ModelStatus.model_validate(c) for c in models.status())
    return AssistantStatus(
        ready=embedding.available and generation.available,
        embedding=embedding,
        generation=generation,
    )


@router.post("/warm-up", status_code=202)
def warm_up(who: PrincipalDep, models: ModelsDep, tasks: BackgroundTasks) -> None:
    """Load the models ahead of the first question. The page calls this when it opens."""
    tasks.add_task(models.warm_up)


@router.post("/questions", responses=error_docs(404, 429, 503))
def ask(
    body: QuestionIn,
    who: PrincipalDep,
    database: DatabaseDep,
    settings: SettingsDep,
    models: ModelsDep,
) -> AnswerOut:
    """Answer from the documents you may see, with sources. Starts or continues a conversation."""
    return assistant.ask(
        database, settings, models, who, body.question, body.conversation_id, body.document_ids
    )


@router.get("/conversations")
def list_conversations(
    who: PrincipalDep,
    database: DatabaseDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> list[ConversationOut]:
    found = assistant.list_conversations(database, who, limit, offset)
    return [ConversationOut.model_validate(item) for item in found]


@router.get("/conversations/{conversation_id}", responses=error_docs(404))
def get_conversation(
    conversation_id: UUID, who: PrincipalDep, database: DatabaseDep
) -> ConversationDetail:
    return assistant.get_conversation(database, who, conversation_id)


@router.delete("/conversations/{conversation_id}", status_code=204, responses=error_docs(404))
def delete_conversation(conversation_id: UUID, who: PrincipalDep, database: DatabaseDep) -> None:
    assistant.delete_conversation(database, who, conversation_id)
