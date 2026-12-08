"""Pydantic models for the public API."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator

from app.prompts import CONTEXT_PLACEHOLDER, USER_INPUT_PLACEHOLDER

Role = Literal["system", "user", "assistant"]


class TextPart(BaseModel):
    """A text fragment inside a multimodal message."""

    type: Literal["text"]
    text: str = Field(min_length=1)


class ImageUrl(BaseModel):
    """The URL of an image part (usually a base64 data URL)."""

    url: str = Field(min_length=1)


class ImagePart(BaseModel):
    """An image fragment in OpenAI's chat content format."""

    type: Literal["image_url"]
    image_url: ImageUrl


ContentPart = Annotated[TextPart | ImagePart, Field(discriminator="type")]


class ChatMessage(BaseModel):
    """A single message in OpenAI chat format, text or multimodal."""

    role: Role
    content: str | list[ContentPart]

    @field_validator("content")
    @classmethod
    def _content_is_not_empty(
        cls, value: str | list[ContentPart]
    ) -> str | list[ContentPart]:
        if not value:
            raise ValueError("content must not be empty")
        return value

    @property
    def text(self) -> str:
        """The plain text of the message, ignoring image parts."""
        if isinstance(self.content, str):
            return self.content
        return "\n".join(
            part.text for part in self.content if isinstance(part, TextPart)
        )


class ChatRequest(BaseModel):
    """Body of ``POST /api/chat``."""

    model: str | None = None
    messages: list[ChatMessage] = Field(min_length=1)
    agent_id: str | None = None


class AssistantMessage(BaseModel):
    """The assistant reply contained in a chat response."""

    role: Literal["assistant"] = "assistant"
    content: str


class ChatResponse(BaseModel):
    """Body of a successful ``POST /api/chat`` response."""

    model: str
    message: AssistantMessage
    sources: dict[str, object] | None = None


class AgentInput(BaseModel):
    """Body of ``POST /api/agents`` and ``PUT /api/agents/{id}``."""

    name: str = Field(min_length=1, max_length=100)
    system_prompt: str = Field(min_length=1, max_length=4000)
    prompt_template: str = Field(min_length=1, max_length=8000)

    # Retrieval and chunking settings. Omitted values take the global defaults,
    # except on stream settings where None means "not provided".
    chunk_strategy: Literal["chars", "sections"] | None = None
    chunk_size: int | None = Field(default=None, ge=100)
    chunk_overlap: int | None = Field(default=None, ge=0)
    chunk_heading_level: int | None = Field(default=None, ge=1, le=6)
    top_k: int | None = Field(default=None, ge=1, le=20)
    threshold: float | None = Field(default=None, ge=0, le=1)

    @field_validator("name", "system_prompt")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value.strip()

    @field_validator("prompt_template")
    @classmethod
    def _has_placeholders(cls, value: str) -> str:
        for placeholder in (CONTEXT_PLACEHOLDER, USER_INPUT_PLACEHOLDER):
            if placeholder not in value:
                raise ValueError(
                    f"the prompt template must contain {placeholder}"
                )
        return value


class DocumentInput(BaseModel):
    """Body of ``PUT /api/agents/{id}/document``. Only plain text is accepted."""

    name: str = Field(min_length=1, max_length=255)
    text: str = Field(min_length=1)

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value.strip()

    @field_validator("text")
    @classmethod
    def _text_is_plain(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("the document must not be empty")
        if "\x00" in value:
            raise ValueError("the document must be plain text")
        return value


class AgentSummary(BaseModel):
    """An agent without its prompts. The document text is never exposed."""

    id: str
    name: str
    document_name: str | None
    document_chars: int
    document_count: int
    created_at: str
    updated_at: str


class AgentDetail(AgentSummary):
    """An agent with its prompts, retrieval settings and embedding model."""

    system_prompt: str
    prompt_template: str
    chunk_strategy: Literal["chars", "sections"]
    chunk_size: int
    chunk_overlap: int
    chunk_heading_level: int
    top_k: int
    threshold: float
    embed_model: str


class DocumentSummary(BaseModel):
    """One ingested document of an agent."""

    id: str
    filename: str
    title: str
    doc_url: str
    md_url: str
    size_bytes: int
    chunk_count: int
    chunking_strategy: str
    chunking_params: str
    ingested_at: str
