"""Agent endpoints (CRUD). Handlers are sync so FastAPI runs them in a thread pool."""

from fastapi import APIRouter, Depends, HTTPException, Response

from app.dependencies import get_agent_store
from app.schemas import AgentDetail, AgentInput, AgentSummary
from app.services.agents import AgentRecord, AgentStore

router = APIRouter(prefix="/api/agents", tags=["agents"])


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="Agent not found.")


def _summary(record: AgentRecord) -> AgentSummary:
    return AgentSummary(
        id=record.id,
        name=record.name,
        document_name=record.document_name,
        document_chars=record.document_chars,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def _detail(record: AgentRecord) -> AgentDetail:
    return AgentDetail(
        **_summary(record).model_dump(),
        system_prompt=record.system_prompt,
        prompt_template=record.prompt_template,
    )


@router.get("", response_model=list[AgentSummary])
def list_agents(store: AgentStore = Depends(get_agent_store)) -> list[AgentSummary]:
    """List agents, newest first."""
    return [_summary(record) for record in store.list()]


@router.post("", response_model=AgentDetail, status_code=201)
def create_agent(
    body: AgentInput, store: AgentStore = Depends(get_agent_store)
) -> AgentDetail:
    """Create an agent."""
    record = store.create(body.name, body.system_prompt, body.prompt_template)
    return _detail(record)


@router.get("/{agent_id}", response_model=AgentDetail)
def get_agent(
    agent_id: str, store: AgentStore = Depends(get_agent_store)
) -> AgentDetail:
    """Return one agent."""
    record = store.get(agent_id)
    if record is None:
        raise _not_found()
    return _detail(record)


@router.put("/{agent_id}", response_model=AgentDetail)
def update_agent(
    agent_id: str,
    body: AgentInput,
    store: AgentStore = Depends(get_agent_store),
) -> AgentDetail:
    """Replace an agent's name, system prompt and template; the document stays."""
    record = store.update(
        agent_id, body.name, body.system_prompt, body.prompt_template
    )
    if record is None:
        raise _not_found()
    return _detail(record)


@router.delete("/{agent_id}", status_code=204)
def delete_agent(
    agent_id: str, store: AgentStore = Depends(get_agent_store)
) -> Response:
    """Delete an agent."""
    if not store.delete(agent_id):
        raise _not_found()
    return Response(status_code=204)