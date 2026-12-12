"""Adapter around the course's collections-manager library.

This is the only module that imports ``collections_manager`` (and therefore
ChromaDB). The rest of the application talks to the small API below, so the
storage engine can be replaced by rewriting this file.
"""

import logging
import shutil
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import collections_manager
from chromadb.api.shared_system_client import SharedSystemClient

from app.config import Settings
from app.services.embeddings import EmbeddingsClient

logger = logging.getLogger(__name__)

COLLECTIONS_DIRNAME = "collections"


class Embedder(Protocol):
    """Anything that can turn texts into vectors, in the same order."""

    def embed(self, model: str, texts: Sequence[str]) -> list[list[float]]: ...


class VectorStoreError(Exception):
    """A chunk could not be stored."""


@dataclass(frozen=True)
class ChunkHit:
    """One retrieved chunk with its metadata and its similarity."""

    text: str
    metadata: dict[str, object]
    similarity: float


class VectorStore:
    """One persistent cosine collection per agent, opened lazily and cached.

    ChromaDB clients are not thread-safe, so opening a collection is serialised
    with a lock; the inserts, searches and counts of one agent are serialised by
    the ingestion stage (stage 14).
    """

    def __init__(
        self, settings: Settings, embedder: Embedder | None = None
    ) -> None:
        self._settings = settings
        self._embedder = embedder or EmbeddingsClient(settings)
        self._collections: dict[str, collections_manager.Collection] = {}
        self._lock = threading.Lock()
        # Texts embedded in advance, keyed by (agent_id, model), so an ingestion
        # can embed one batch before inserting and inserts do not embed again.
        self._precomputed: dict[tuple[str, str], dict[str, list[float]]] = {}

    def _directory(self, agent_id: str) -> Path:
        return Path(self._settings.data_dir) / COLLECTIONS_DIRNAME / agent_id

    def _embedding_function(self, agent_id: str, model: str):
        def embed(texts: Sequence[str]) -> list[list[float]]:
            cache = self._precomputed.setdefault((agent_id, model), {})
            missing = [text for text in texts if text not in cache]
            if missing:
                vectors = self._embedder.embed(model, missing)
                cache.update(zip(missing, vectors))
            return [cache[text] for text in texts]

        return embed

    def embed_texts(
        self, agent_id: str, model: str, texts: Sequence[str]
    ) -> list[list[float]]:
        """Embed texts in one batch and keep them for the next inserts."""
        vectors = self._embedder.embed(model, texts)
        cache = self._precomputed.setdefault((agent_id, model), {})
        cache.update(zip(texts, vectors))
        return vectors

    def clear_embeddings(self, agent_id: str) -> None:
        """Forget the texts precomputed for an agent."""
        for key in [key for key in self._precomputed if key[0] == agent_id]:
            del self._precomputed[key]

    def open_collection(
        self, agent_id: str, embed_model: str
    ) -> collections_manager.Collection:
        """Create or re-open the agent's collection, embedding with its model."""
        with self._lock:
            collection = self._collections.get(agent_id)
            if collection is None:
                directory = self._directory(agent_id)
                directory.mkdir(parents=True, exist_ok=True)
                collection = collections_manager.create_collection(
                    name=f"agent-{agent_id}",
                    description=f"Documents for agent {agent_id}",
                    metric="cosine",
                    persist_path=str(directory),
                    embedding_function=self._embedding_function(
                        agent_id, embed_model
                    ),
                )
                self._collections[agent_id] = collection
            return collection

    def add_chunk(
        self, collection: collections_manager.Collection, text: str, metadata: dict
    ) -> str:
        """Store one chunk. Raises VectorStoreError when the insert fails."""
        result = collections_manager.insert(collection, text, metadata)
        if not result.get("ok"):
            raise VectorStoreError(
                f"Could not store the chunk: {result.get('error')}"
            )
        return str(result["id"])

    def delete_source(
        self, agent_id: str, embed_model: str, source: str
    ) -> None:
        """Delete every chunk whose ``source`` is ``source``.

        The vendored collections-manager has no delete operation, so this
        adapter reaches for the Chroma collection it wraps. Access is contained
        here, the only module allowed to know about Chroma.
        """
        collection = self.open_collection(agent_id, embed_model)
        try:
            collection._chroma.delete(where={"source": source})
        except Exception as exc:
            raise VectorStoreError(
                "Could not delete the document chunks."
            ) from exc

    def search(
        self,
        collection: collections_manager.Collection,
        text: str,
        top_k: int,
        threshold: float | None = None,
    ) -> list[ChunkHit]:
        """Return the nearest chunks, nearest first, filtered by threshold."""
        rows = collections_manager.query(
            collection, text, top_k=top_k, threshold=threshold
        )
        return [
            ChunkHit(
                text=str(row["chunk"]),
                metadata=dict(row["metadata"]),
                similarity=float(row.get("similarity", 0.0)),
            )
            for row in rows
        ]

    def count(self, collection: collections_manager.Collection) -> int:
        """Number of chunks in the collection."""
        return int(collection.count())

    def destroy(self, agent_id: str) -> None:
        """Forget the agent's collection and remove its folder.

        Removing the folder of an open collection fails on some systems; that
        is logged and the leftover files are harmless.
        """
        with self._lock:
            self._collections.pop(agent_id, None)
        self.clear_embeddings(agent_id)
        # Chroma caches systems by path, so a re-created folder would come back
        # with the old chunks. Dropping the cache makes the next open start fresh.
        SharedSystemClient.clear_system_cache()
        directory = self._directory(agent_id)
        if directory.exists():
            try:
                shutil.rmtree(directory)
            except OSError:
                logger.exception("Could not remove the collection folder %s", directory)
