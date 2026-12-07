"""Chat endpoints: one-shot replies and Server-Sent Events streaming."""

import json
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from app.config import Settings, get_settings
from app.dependencies import get_agent_store, get_llm_client
from app.schemas import AssistantMessage, ChatMessage, ChatRequest, ChatResponse
from app.services.agents import AgentStore
from app.services.llm_client import ChatStream, LLMClient, ModelServerError
from app.services.prompting import PromptError, build_agent_messages

router = APIRouter(prefix="/api", tags=["chat"])

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "X-Accel-Buffering": "no",
}


@dataclass(frozen=True)
class PreparedChat:
    """What is actually sent upstream, and the ``prompt`` event for agent chats."""

    messages: Sequence[ChatMessage]
    prompt_event: dict[str, object] | None = None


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


async def prepare_chat(request: ChatRequest, store: AgentStore) -> PreparedChat:
    """Return the messages to send upstream.

    Without ``agent_id`` the client's messages are sent unchanged. With one, the
    agent's system prompt and its template filled with the document are used.
    """
    if request.agent_id is None:
        return PreparedChat(messages=request.messages)

    source = await run_in_threadpool(store.get_source, request.agent_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Agent not found.")

    try:
        prompt = build_agent_messages(source, request.messages)
    except PromptError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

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
    )


def encode_sse_event(payload: dict[str, object]) -> bytes:
    """Encode one payload as a Server-Sent Event."""
    return f"data: {json.dumps(payload)}\n\n".encode()


async def stream_events(
    stream: ChatStream, prompt_event: dict[str, object] | None = None
) -> AsyncIterator[bytes]:
    """Translate upstream deltas into SSE events and always close the stream."""
    try:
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


@router.post("/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest = Depends(validated_chat_request),
    settings: Settings = Depends(get_settings),
    client: LLMClient = Depends(get_llm_client),
    store: AgentStore = Depends(get_agent_store),
) -> ChatResponse:
    """Forward a chat request to the model server and return its reply."""
    model = resolve_model(request, settings)
    prepared = await prepare_chat(request, store)

    content = await client.chat_completion(model, prepared.messages)
    return ChatResponse(model=model, message=AssistantMessage(content=content))


@router.post("/chat/stream")
async def chat_stream(
    request: ChatRequest = Depends(validated_chat_request),
    settings: Settings = Depends(get_settings),
    client: LLMClient = Depends(get_llm_client),
    store: AgentStore = Depends(get_agent_store),
) -> StreamingResponse:
    """Stream the model reply as Server-Sent Events."""
    model = resolve_model(request, settings)
    prepared = await prepare_chat(request, store)

    stream = await client.open_chat_stream(model, prepared.messages)
    return StreamingResponse(
        stream_events(stream, prepared.prompt_event),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )