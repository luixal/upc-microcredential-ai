"""Public configuration for the web UI."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.config import Settings, get_settings
from app.prompts import DEFAULT_PROMPT_TEMPLATE
from app.services.conversion import SUPPORTED_EXTENSIONS

router = APIRouter(prefix="/api", tags=["config"])


class ChunkingDefaults(BaseModel):
    """Global chunking defaults for new agents."""

    strategy: str
    size: int
    overlap: int
    heading_level: int


class RetrievalDefaults(BaseModel):
    """Global retrieval defaults for new agents."""

    top_k: int
    threshold: float


class PublicConfig(BaseModel):
    """Non-secret settings the frontend needs."""

    max_messages: int
    max_message_chars: int
    default_model: str | None
    default_prompt_template: str
    max_document_chars: int
    max_upload_mb: int
    allowed_extensions: list[str]
    chunking_defaults: ChunkingDefaults
    retrieval_defaults: RetrievalDefaults


@router.get("/config", response_model=PublicConfig)
async def config(settings: Settings = Depends(get_settings)) -> PublicConfig:
    """Return the request limits used by the UI. Never expose secrets here."""
    return PublicConfig(
        max_messages=settings.max_messages,
        max_message_chars=settings.max_message_chars,
        default_model=settings.default_model,
        default_prompt_template=DEFAULT_PROMPT_TEMPLATE,
        max_document_chars=settings.max_document_chars,
        max_upload_mb=settings.max_upload_mb,
        allowed_extensions=list(SUPPORTED_EXTENSIONS),
        chunking_defaults=ChunkingDefaults(
            strategy=settings.chunk_strategy,
            size=settings.chunk_size,
            overlap=settings.chunk_overlap,
            heading_level=settings.chunk_heading_level,
        ),
        retrieval_defaults=RetrievalDefaults(
            top_k=settings.retrieval_top_k,
            threshold=settings.retrieval_threshold,
        ),
    )