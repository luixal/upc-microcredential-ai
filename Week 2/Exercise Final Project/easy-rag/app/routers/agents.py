"""Agent endpoints (CRUD). Handlers are sync so FastAPI runs them in a thread pool."""

import logging
import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Response

from app.config import Settings, get_settings
from app.dependencies import get_agent_store, get_vector_store
from app.schemas import AgentDetail, AgentInput, AgentSummary, DocumentInput
from app.services.agents import AgentRecord, AgentStore
from app.services.vectors import VectorStore

router = APIRouter(prefix="/api/agents", tags=["agents"])

logger = logging.getLogger(__name__)


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="Agent not found.")


def _pick(value: object, default: object) -> object:
    return default if value is None else value


def _summary(record: AgentRecord) -> AgentSummary:
    return AgentSummary(
        id=record.id,
        name=record.name,
        document_name=record.document_name,
        document_chars=record.document_chars,
        document_count=record.document_count,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def _chunking_values(body: AgentInput, settings: Settings) -> dict[str, object]:
    """The settings to store: the request's values, or the global defaults."""
    values: dict[str, object] = {
        "chunk_strategy": _pick(body.chunk_strategy, settings.chunk_strategy),
        "chunk_size": _pick(body.chunk_size, settings.chunk_size),
        "chunk_overlap": _pick(body.chunk_overlap, settings.chunk_overlap),
        "chunk_heading_level": _pick(
            body.chunk_heading_level, settings.chunk_heading_level
        ),
        "top_k": _pick(body.top_k, settings.retrieval_top_k),
        "threshold": _pick(body.threshold, settings.retrieval_threshold),
    }
    if int(values["chunk_overlap"]) >= int(values["chunk_size"]):
        raise HTTPException(
            status_code=422,
            detail="chunk_overlap must be smaller than chunk_size.",
        )
    return values


def _stored_values(record: AgentRecord, settings: Settings) -> dict[str, object]:
    """The effective settings of a record; old rows fall back to the defaults."""
    return {
        "chunk_strategy": _pick(record.chunk_strategy, settings.chunk_strategy),
        "chunk_size": _pick(record.chunk_size, settings.chunk_size),
        "chunk_overlap": _pick(record.chunk_overlap, settings.chunk_overlap),
        "chunk_heading_level": _pick(
            record.chunk_heading_level, settings.chunk_heading_level
        ),
        "top_k": _pick(record.top_k, settings.retrieval_top_k),
        "threshold": _pick(record.threshold, settings.retrieval_threshold),
    }


def _detail(record: AgentRecord, settings: Settings) -> AgentDetail:
    return AgentDetail(
        **_summary(record).model_dump(),
        system_prompt=record.system_prompt,
        prompt_template=record.prompt_template,
        embed_model=record.embed_model or settings.embed_model,
        **_stored_values(record, settings),
    )


def _remove_agent_data(data_dir: Path, agent_id: str, vectors: VectorStore) -> None:
    """Remove the collection and the uploaded files; failures are only logged."""
    try:
        vectors.destroy(agent_id)
    except Exception:
        logger.exception(
            "Could not remove the vector collection of agent %s", agent_id
        )

    folder = Path(data_dir) / "static" / "documents" / agent_id
    if not folder.exists():
        return
    try:
        shutil.rmtree(folder)
    except OSError:
        logger.exception("Could not remove the documents of agent %s", agent_id)


@router.get("", response_model=list[AgentSummary])
def list_agents(store: AgentStore = Depends(get_agent_store)) -> list[AgentSummary]:
    """List agents, newest first."""
    return [_summary(record) for record in store.list()]


@router.post("", response_model=AgentDetail, status_code=201)
def create_agent(
    body: AgentInput,
    store: AgentStore = Depends(get_agent_store),
    settings: Settings = Depends(get_settings),
) -> AgentDetail:
    """Create an agent with its retrieval and chunking settings."""
    record = store.create(
        body.name,
        body.system_prompt,
        body.prompt_template,
        embed_model=settings.embed_model,
        **_chunking_values(body, settings),
    )
    return _detail(record, settings)


@router.get("/{agent_id}", response_model=AgentDetail)
def get_agent(
    agent_id: str,
    store: AgentStore = Depends(get_agent_store),
    settings: Settings = Depends(get_settings),
) -> AgentDetail:
    """Return one agent."""
    record = store.get(agent_id)
    if record is None:
        raise _not_found()
    return _detail(record, settings)


@router.put("/{agent_id}", response_model=AgentDetail)
def update_agent(
    agent_id: str,
    body: AgentInput,
    store: AgentStore = Depends(get_agent_store),
    settings: Settings = Depends(get_settings),
) -> AgentDetail:
    """Replace an agent's fields and settings; its documents and model stay."""
    record = store.update(
        agent_id,
        body.name,
        body.system_prompt,
        body.prompt_template,
        **_chunking_values(body, settings),
    )
    if record is None:
        raise _not_found()
    return _detail(record, settings)


@router.delete("/{agent_id}", status_code=204)
def delete_agent(
    agent_id: str,
    store: AgentStore = Depends(get_agent_store),
    vectors: VectorStore = Depends(get_vector_store),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Delete an agent together with its documents, collection and files."""
    if not store.delete(agent_id):
        raise _not_found()
    _remove_agent_data(settings.data_dir, agent_id, vectors)
    return Response(status_code=204)


@router.put("/{agent_id}/document", response_model=AgentSummary)
def set_document(
    agent_id: str,
    body: DocumentInput,
    store: AgentStore = Depends(get_agent_store),
    settings: Settings = Depends(get_settings),
) -> AgentSummary:
    """Store the agent's plain-text document, replacing any previous one."""
    if len(body.text) > settings.max_document_chars:
        raise HTTPException(
            status_code=422,
            detail=(
                "Document too long: at most "
                f"{settings.max_document_chars} characters are allowed."
            ),
        )
    record = store.set_document(agent_id, body.name, body.text)
    if record is None:
        raise _not_found()
    return _summary(record)


@router.delete("/{agent_id}/document", status_code=204)
def delete_document(
    agent_id: str, store: AgentStore = Depends(get_agent_store)
) -> Response:
    """Remove the agent's legacy document."""
    if store.clear_document(agent_id) is None:
        raise _not_found()
    return Response(status_code=204)
