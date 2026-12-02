"""Public configuration for the web UI."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.config import Settings, get_settings
from app.prompts import DEFAULT_PROMPT_TEMPLATE

router = APIRouter(prefix="/api", tags=["config"])


class PublicConfig(BaseModel):
    """Non-secret settings the frontend needs."""

    max_messages: int
    max_message_chars: int
    default_model: str | None
    default_prompt_template: str
    max_document_chars: int


@router.get("/config", response_model=PublicConfig)
async def config(settings: Settings = Depends(get_settings)) -> PublicConfig:
    """Return the request limits used by the UI. Never expose secrets here."""
    return PublicConfig(
        max_messages=settings.max_messages,
        max_message_chars=settings.max_message_chars,
        default_model=settings.default_model,
        default_prompt_template=DEFAULT_PROMPT_TEMPLATE,
        max_document_chars=settings.max_document_chars,
    )