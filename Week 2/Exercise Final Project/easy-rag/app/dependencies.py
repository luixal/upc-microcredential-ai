"""Shared FastAPI dependencies."""

import threading
from functools import lru_cache
from pathlib import Path

from fastapi import Depends

from app.config import Settings, get_settings
from app.services.agents import AgentStore
from app.services.llm_client import LLMClient
from app.services.vectors import VectorStore


def get_llm_client(settings: Settings = Depends(get_settings)) -> LLMClient:
    """Provide the model server client, replaceable in tests."""
    return LLMClient(settings)


@lru_cache
def _open_store(data_dir: Path) -> AgentStore:
    return AgentStore(data_dir)


def get_agent_store(settings: Settings = Depends(get_settings)) -> AgentStore:
    """Provide the agent store, opened lazily on first use.

    The database is only created when an agent endpoint is called, so importing
    the app never touches the disk.
    """
    return _open_store(settings.data_dir)

_vector_stores: dict[Path, VectorStore] = {}
_vector_stores_lock = threading.Lock()


def get_vector_store(settings: Settings = Depends(get_settings)) -> VectorStore:
    """Provide one vector store per data folder, created on first use."""
    key = Path(settings.data_dir)
    with _vector_stores_lock:
        store = _vector_stores.get(key)
        if store is None:
            store = VectorStore(settings)
            _vector_stores[key] = store
        return store
