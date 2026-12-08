"""Chat endpoints: one-shot replies and Server-Sent Events streaming."""

import json
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from app.config import Settings, get_settings
from app.dependencies import get_agent_store, get_llm_client, get_vector_store
from app.schemas import AssistantMessage, ChatMessage, ChatRequest, ChatResponse
from app.services.agents import AgentStore
from app.services.llm_client import ChatStream, LLMClient, ModelServerError
from app.services.prompting import (
    PromptError,
    build_agent_messages,
    validate_agent_messages,
)
from app.services.retrieval import (
    REFUSAL_TEXT,
    format_context,
    retrieve,
    sources_event,
)
from app.services.vectors import VectorStore

router = APIRouter(prefix="/api", tags=["chat"])

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "X-Accel-Buffering": "no",
}


@dataclass(frozen=True)
class PreparedChat:
    """What is sent upstream, or the refusal when nothing is relevant enough."""

    messages: Sequence[ChatMessage]
    prompt_event: dict[str, object] | None = None
    sources_event: dict[str, object] | None = None
    refusal_text: str | None = None


def resolve_model(request: ChatRequest, settings: Settings) -> str:
    """Use the requested model, falling back to ``DEFAULT_MODEL``."""
    model = request.model or settings.default_model
    if not model:
        raise HTTPException(
            status_code=400,
            detail="No model specified: send 'model' or set DEFAULT_MODEL.",
        )
    return model


def validated_chat_request(
    request: ChatRequest,
    settings: Settings = Depends(get_settings),
) -> ChatRequest:
    """Apply the configurable size limits after schema validation."""
    if len(request.messages) > settings.max_messages:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Too many messages: at most {settings.max_messages} "
                "are allowed per request."
            ),
        )
    for message in request.messages:
        if len(message.text) > settings.max_message_chars:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Message too long: at most "
                    f"{settings.max_message_chars} characters are allowed."
                ),
            )
    return request


async def prepare_chat(
    request: ChatRequest,
    settings: Settings,
    store: AgentStore,
    vectors: VectorStore,
) -> PreparedChat:
    """Return what to send upstream.

    Without ``agent_id`` the client's messages are sent unchanged. With one, the
    question is retrieved from the agent's documents and the last user message is
    replaced by the template filled with the retrieved chunks; when nothing is
    relevant enough, no model call is made and the assistant refuses.
    """
    if request.agent_id is None:
        return PreparedChat(messages=request.messages)

    agent = await run_in_threadpool(store.get, request.agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found.")

    try:
        validate_agent_messages(request.messages)
    except PromptError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    if await run_in_threadpool(store.count_documents, agent.id) == 0:
        raise HTTPException(
            status_code=409, detail="This agent has no documents yet."
        )

    result = await run_in_threadpool(
        retrieve, settings, vectors, store, agent, request.messages[-1].text
    )
    sources = sources_event(result)
    if result.refused:
        return PreparedChat(
            messages=[], sources_event=sources, refusal_text=REFUSAL_TEXT
        )

    prompt = build_agent_messages(
        agent.system_prompt,
        agent.prompt_template,
        format_context(result.chunks),
        request.messages,
    )
    context = (
        {"start": prompt.context_range[0], "end": prompt.context_range[1]}
        if prompt.context_range
        else None
    )
    return PreparedChat(
        messages=prompt.messages,
        prompt_event={
            "type": "prompt",
            "messages": [message.model_dump() for message in prompt.messages],
            "context": context,
        },
        sources_event=sources,
    )


def encode_sse_event(payload: dict[str, object]) -> bytes:
    """Encode one payload as a Server-Sent Event."""
    return f"data: {json.dumps(payload)}\n\n".encode()


async def stream_events(
    stream: ChatStream,
    prompt_event: dict[str, object] | None = None,
    sources_event: dict[str, object] | None = None,
) -> AsyncIterator[bytes]:
    """Translate upstream deltas into SSE events and always close the stream."""
    try:
        if sources_event is not None:
            yield encode_sse_event(sources_event)
        if prompt_event is not None:
            yield encode_sse_event(prompt_event)
        async for delta in stream:
            yield encode_sse_event({"type": "delta", "content": delta})
        if stream.usage is not None:
            yield encode_sse_event(
                {
                    "type": "usage",
                    "prompt_tokens": stream.usage.prompt_tokens,
                    "completion_tokens": stream.usage.completion_tokens,
                }
            )
        yield encode_sse_event({"type": "done"})
    except ModelServerError as exc:
        # The response has already started: report the failure as an event.
        yield encode_sse_event({"type": "error", "detail": exc.detail})
    finally:
        await stream.aclose()


async def refusal_events(
    sources: dict[str, object] | None, text: str
) -> AsyncIterator[bytes]:
    """Stream a refusal: the sources event, the text and done, no model call."""
    if sources is not None:
        yield encode_sse_event(sources)
    yield encode_sse_event({"type": "delta", "content": text})
    yield encode_sse_event({"type": "done"})


@router.post("/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest = Depends(validated_chat_request),
    settings: Settings = Depends(get_settings),
    client: LLMClient = Depends(get_llm_client),
    store: AgentStore = Depends(get_agent_store),
    vectors: VectorStore = Depends(get_vector_store),
) -> ChatResponse:
    """Forward a chat request to the model server and return its reply."""
    model = resolve_model(request, settings)
    prepared = await prepare_chat(request, settings, store, vectors)

    if prepared.refusal_text is not None:
        return ChatResponse(
            model=model,
            message=AssistantMessage(content=prepared.refusal_text),
            sources=prepared.sources_event,
        )

    content = await client.chat_completion(model, prepared.messages)
    return ChatResponse(
        model=model,
        message=AssistantMessage(content=content),
        sources=prepared.sources_event,
    )


@router.post("/chat/stream")
async def chat_stream(
    request: ChatRequest = Depends(validated_chat_request),
    settings: Settings = Depends(get_settings),
    client: LLMClient = Depends(get_llm_client),
    store: AgentStore = Depends(get_agent_store),
    vectors: VectorStore = Depends(get_vector_store),
) -> StreamingResponse:
    """Stream the model reply as Server-Sent Events."""
    model = resolve_model(request, settings)
    prepared = await prepare_chat(request, settings, store, vectors)

    if prepared.refusal_text is not None:
        return StreamingResponse(
            refusal_events(prepared.sources_event, prepared.refusal_text),
            media_type="text/event-stream",
            headers=SSE_HEADERS,
        )

    stream = await client.open_chat_stream(model, prepared.messages)
    return StreamingResponse(
        stream_events(stream, prepared.prompt_event, prepared.sources_event),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )