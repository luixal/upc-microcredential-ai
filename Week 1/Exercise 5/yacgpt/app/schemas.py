"""Pydantic models for the public API."""

from typing import Literal

from pydantic import BaseModel, Field

Role = Literal["system", "user", "assistant"]


class ChatMessage(BaseModel):
    """A single message in OpenAI chat format."""

    role: Role
    content: str = Field(min_length=1)


class ChatRequest(BaseModel):
    """Body of ``POST /api/chat``."""

    model: str | None = None
    messages: list[ChatMessage] = Field(min_length=1)


class AssistantMessage(BaseModel):
    """The assistant reply contained in a chat response."""

    role: Literal["assistant"] = "assistant"
    content: str


class ChatResponse(BaseModel):
    """Body of a successful ``POST /api/chat`` response."""

    model: str
    message: AssistantMessage