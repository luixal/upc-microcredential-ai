"""Chat endpoint."""

from fastapi import APIRouter, Depends, HTTPException

from app.config import Settings, get_settings
from app.schemas import AssistantMessage, ChatRequest, ChatResponse
from app.services.llm_client import LLMClient

router = APIRouter(prefix="/api", tags=["chat"])


def get_llm_client(settings: Settings = Depends(get_settings)) -> LLMClient:
    """Provide the model server client, replaceable in tests."""
    return LLMClient(settings)


@router.post("/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    settings: Settings = Depends(get_settings),
    client: LLMClient = Depends(get_llm_client),
) -> ChatResponse:
    """Forward a chat request to the model server and return its reply."""
    model = request.model or settings.default_model
    if not model:
        raise HTTPException(
            status_code=400,
            detail="No model specified: send 'model' or set DEFAULT_MODEL.",
        )

    content = await client.chat_completion(model, request.messages)
    return ChatResponse(model=model, message=AssistantMessage(content=content))