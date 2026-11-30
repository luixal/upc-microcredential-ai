"""Shared FastAPI dependencies."""

from fastapi import Depends

from app.config import Settings, get_settings
from app.services.llm_client import LLMClient


def get_llm_client(settings: Settings = Depends(get_settings)) -> LLMClient:
    """Provide the model server client, replaceable in tests."""
    return LLMClient(settings)