"""Ingest an uploaded document into an agent's collection."""

import logging
import re
import shutil
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path

from app.config import Settings
from app.services.agents import AgentRecord, AgentStore, DocumentRecord
from app.services.chunking import chunk_markdown
from app.services.conversion import (
    SUPPORTED_EXTENSIONS,
    ConversionError,
    convert_to_markdown,
)
from app.services.vectors import VectorStore, VectorStoreError

logger = logging.getLogger(__name__)

_TITLE = re.compile(r"^#\s+(.*)$")
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


class IngestionError(Exception):
    """An ingestion failure already mapped to an HTTP status and a message."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _agent_lock(agent_id: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(agent_id, threading.Lock())


def _safe_filename(filename: str, suffix: str) -> str:
    stem = Path(filename).stem if filename else ""
    stem = _UNSAFE.sub("_", stem).strip("._")[:120] or "document"
    return f"{stem}{suffix}"


def _title(markdown: str, fallback: str) -> str:
    for line in markdown.splitlines():
        match = _TITLE.match(line.strip())
        if match:
            return match.group(1).strip() or fallback
    return fallback


def _chunking_params(strategy: str, size: int, overlap: int, level: int) -> str:
    if strategy == "sections":
        return f"heading_level={level}"
    return f"size={size},overlap={overlap}"


def _remove(folder: Path) -> None:
    shutil.rmtree(folder, ignore_errors=True)


def ingest_document(
    settings: Settings,
    store: AgentStore,
    vectors: VectorStore,
    agent: AgentRecord,
    filename: str,
    content: bytes,
) -> DocumentRecord:
    """Convert, chunk and store one uploaded file for ``agent``.

    Raises:
        IngestionError: with an HTTP status and an English message.
    """
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        allowed = ", ".join(SUPPORTED_EXTENSIONS)
        raise IngestionError(
            415, f"Unsupported file type '{suffix or filename}'. Allowed: {allowed}."
        )
    if not content:
        raise IngestionError(422, "The file is empty.")
    limit = settings.max_upload_mb * 1024 * 1024
    if len(content) > limit:
        raise IngestionError(
            413, f"The file is too large (max {settings.max_upload_mb} MB)."
        )

    strategy = agent.chunk_strategy or settings.chunk_strategy
    size = (
        agent.chunk_size
        if agent.chunk_size is not None
        else settings.chunk_size
    )
    overlap = (
        agent.chunk_overlap
        if agent.chunk_overlap is not None
        else settings.chunk_overlap
    )
    level = (
        agent.chunk_heading_level
        if agent.chunk_heading_level is not None
        else settings.chunk_heading_level
    )
    embed_model = agent.embed_model or settings.embed_model
    params = _chunking_params(strategy, size, overlap, level)

    safe_name = _safe_filename(filename, suffix)
    document_id = uuid.uuid4().hex
    folder = (
        Path(settings.data_dir) / "static" / "documents" / agent.id / document_id
    )
    original = folder / "original" / safe_name
    markdown_name = f"{Path(safe_name).stem}.md"
    markdown_path = folder / markdown_name
    ingested_at = datetime.now(UTC).isoformat(timespec="milliseconds")

    try:
        original.parent.mkdir(parents=True, exist_ok=True)
        original.write_bytes(content)
        markdown = convert_to_markdown(original)
        markdown_path.write_text(markdown, encoding="utf-8")
        title = _title(markdown, safe_name)
        chunks = chunk_markdown(markdown, strategy, size, overlap, level)
        if len(chunks) > settings.max_chunks_per_document:
            raise IngestionError(
                422,
                "The document produces too many chunks "
                f"(max {settings.max_chunks_per_document}). "
                "Increase the chunk size or split the document.",
            )
    except ConversionError as exc:
        _remove(folder)
        raise IngestionError(422, str(exc)) from exc
    except IngestionError:
        _remove(folder)
        raise
    except ValueError as exc:  # invalid chunking parameters
        _remove(folder)
        raise IngestionError(422, str(exc)) from exc
    except OSError as exc:
        _remove(folder)
        raise IngestionError(500, "The file could not be stored on the server.") from exc

    doc_url = f"/static/documents/{agent.id}/{document_id}/original/{safe_name}"
    md_url = f"/static/documents/{agent.id}/{document_id}/{markdown_name}"
    metadata = {
        "source": document_id,
        "doc_url": doc_url,
        "md_url": md_url,
        "title": title,
        "filename": safe_name,
        "chunking_strategy": strategy,
        "chunking_params": params,
        "ingested_at": ingested_at,
    }

    with _agent_lock(agent.id):
        collection = vectors.open_collection(agent.id, embed_model)
        try:
            # Embed the whole document first: an embeddings failure must not
            # leave half of its chunks in a collection we cannot delete from.
            vectors.embed_texts(
                agent.id, embed_model, [chunk.text for chunk in chunks]
            )
            for number, chunk in enumerate(chunks):
                vectors.add_chunk(
                    collection,
                    chunk.text,
                    {**metadata, "chunk_number": number},
                )
        except VectorStoreError as exc:
            _remove(folder)
            raise IngestionError(
                502, "The document could not be stored in the vector store."
            ) from exc
        except Exception:
            _remove(folder)
            raise
        finally:
            vectors.clear_embeddings(agent.id)

    try:
        return store.add_document(
            agent.id,
            filename=safe_name,
            title=title,
            doc_url=doc_url,
            md_url=md_url,
            size_bytes=len(content),
            markdown_chars=len(markdown),
            chunk_count=len(chunks),
            chunking_strategy=strategy,
            chunking_params=params,
            embed_model=embed_model,
            document_id=document_id,
        )
    except Exception as exc:
        raise IngestionError(
            500, "The document was stored but could not be registered."
        ) from exc


def remove_document(
    settings: Settings,
    store: AgentStore,
    vectors: VectorStore,
    agent: AgentRecord,
    document_id: str,
) -> DocumentRecord | None:
    """Delete one document row, its folder and its chunks.

    The row goes first: if the vector deletion fails, the remaining chunks are
    orphans that retrieval already ignores. The folder is removed best effort.
    Returns None when the document does not belong to the agent.
    """
    with _agent_lock(agent.id):
        document = store.get_document(agent.id, document_id)
        if document is None or not store.delete_document(agent.id, document_id):
            return None

        folder = (
            Path(settings.data_dir)
            / "static"
            / "documents"
            / agent.id
            / document_id
        )
        _remove(folder)

        embed_model = agent.embed_model or settings.embed_model
        try:
            vectors.delete_source(agent.id, embed_model, document_id)
        except VectorStoreError:
            logger.exception(
                "Could not remove the chunks of document %s", document_id
            )
        return document
