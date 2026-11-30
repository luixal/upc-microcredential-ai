"""Chat endpoints: one-shot replies and Server-Sent Events streaming."""

import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.config import Settings, get_settings
from app.schemas import AssistantMessage, ChatRequest, ChatResponse
from app.services.llm_client import ChatStream, LLMClient, ModelServerError

router = APIRouter(prefix="/api", tags=["chat"])

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "X-Accel-Buffering": "no",
}


def get_llm_client(settings: Settings = Depends(get_settings)) -> LLMClient:
    """Provide the model server client, replaceable in tests."""
    return LLMClient(settings)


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
        if len(message.content) > settings.max_message_chars:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Message too long: at most "
                    f"{settings.max_message_chars} characters are allowed."
                ),
            )
    return request


def encode_sse_event(payload: dict[str, object]) -> bytes:
    """Encode one payload as a Server-Sent Event."""
    return f"data: {json.dumps(payload)}\n\n".encode()


async def stream_events(stream: ChatStream) -> AsyncIterator[bytes]:
    """Translate upstream deltas into SSE events and always close the stream."""
    try:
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
) -> ChatResponse:
    """Forward a chat request to the model server and return its reply."""
    model = resolve_model(request, settings)

    content = await client.chat_completion(model, request.messages)
    return ChatResponse(model=model, message=AssistantMessage(content=content))


@router.post("/chat/stream")
async def chat_stream(
    request: ChatRequest = Depends(validated_chat_request),
    settings: Settings = Depends(get_settings),
    client: LLMClient = Depends(get_llm_client),
) -> StreamingResponse:
    """Stream the model reply as Server-Sent Events."""
    model = resolve_model(request, settings)

    stream = await client.open_chat_stream(model, request.messages)
    return StreamingResponse(
        stream_events(stream),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )