"""SQLite store for agents, their settings and their documents."""

from __future__ import annotations

import sqlite3
import threading
import uuid
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

DATABASE_FILE = "agents.db"
SCHEMA_VERSION = 1

_AGENTS_TABLE = """
CREATE TABLE IF NOT EXISTS agents (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    system_prompt TEXT NOT NULL,
    prompt_template TEXT NOT NULL,
    document_name TEXT,
    document_text TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    chunk_strategy TEXT,
    chunk_size INTEGER,
    chunk_overlap INTEGER,
    chunk_heading_level INTEGER,
    top_k INTEGER,
    threshold REAL,
    embed_model TEXT
)
"""

# Columns added in stage 13, for databases created by stage 12.
_AGENT_COLUMNS_ADDED = {
    "chunk_strategy": "TEXT",
    "chunk_size": "INTEGER",
    "chunk_overlap": "INTEGER",
    "chunk_heading_level": "INTEGER",
    "top_k": "INTEGER",
    "threshold": "REAL",
    "embed_model": "TEXT",
}

_DOCUMENTS_TABLE = """
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    agent_id TEXT NOT NULL,
    filename TEXT NOT NULL,
    title TEXT NOT NULL,
    doc_url TEXT NOT NULL,
    md_url TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    markdown_chars INTEGER NOT NULL,
    chunk_count INTEGER NOT NULL,
    chunking_strategy TEXT NOT NULL,
    chunking_params TEXT NOT NULL,
    embed_model TEXT NOT NULL,
    ingested_at TEXT NOT NULL
)
"""

# The document text is never selected here: only its length is needed. The
# settings can be NULL for agents created before stage 13; the API falls back to
# the global defaults when reading them.
_SELECT_AGENTS = """
SELECT id, name, system_prompt, prompt_template, document_name,
       COALESCE(LENGTH(document_text), 0) AS document_chars,
       created_at, updated_at,
       chunk_strategy, chunk_size, chunk_overlap, chunk_heading_level,
       top_k, threshold, embed_model,
       (SELECT COUNT(*) FROM documents d WHERE d.agent_id = agents.id)
           AS document_count
FROM agents
"""


@dataclass(frozen=True)
class AgentRecord:
    """An agent as stored, without the document text."""

    id: str
    name: str
    system_prompt: str
    prompt_template: str
    document_name: str | None
    document_chars: int
    created_at: str
    updated_at: str
    chunk_strategy: str | None
    chunk_size: int | None
    chunk_overlap: int | None
    chunk_heading_level: int | None
    top_k: int | None
    threshold: float | None
    embed_model: str | None
    document_count: int


@dataclass(frozen=True)
class AgentSource:
    """Everything needed to build a prompt for an agent, document included."""

    system_prompt: str
    prompt_template: str
    document_text: str | None


@dataclass(frozen=True)
class DocumentRecord:
    """One ingested document of an agent."""

    id: str
    agent_id: str
    filename: str
    title: str
    doc_url: str
    md_url: str
    size_bytes: int
    markdown_chars: int
    chunk_count: int
    chunking_strategy: str
    chunking_params: str
    embed_model: str
    ingested_at: str


class AgentStore:
    """Persistence for agents.

    Every operation opens its own short-lived connection, so the store can be
    used from FastAPI's thread pool without sharing connections. The data
    folder, the tables and the schema migration are applied on first use, so
    building a store (or importing the app) never touches the disk.
    """

    def __init__(self, data_dir: Path) -> None:
        self._path = Path(data_dir) / DATABASE_FILE
        self._ready = False
        self._lock = threading.Lock()

    def _connect(self) -> sqlite3.Connection:
        self._ensure_ready()
        return self._open()

    def _open(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self._path)
        connection.row_factory = sqlite3.Row
        return connection

    def _ensure_ready(self) -> None:
        if self._ready:
            return
        with self._lock:
            if self._ready:
                return
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with closing(self._open()) as connection, connection:
                connection.execute(_AGENTS_TABLE)
                columns = {
                    row["name"]
                    for row in connection.execute("PRAGMA table_info(agents)")
                }
                for name, kind in _AGENT_COLUMNS_ADDED.items():
                    if name not in columns:
                        connection.execute(
                            f"ALTER TABLE agents ADD COLUMN {name} {kind}"
                        )
                connection.execute(_DOCUMENTS_TABLE)
                version = connection.execute("PRAGMA user_version").fetchone()[0]
                if version < SCHEMA_VERSION:
                    connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            self._ready = True

    @staticmethod
    def _now() -> str:
        return datetime.now(UTC).isoformat(timespec="milliseconds")

    @staticmethod
    def _record(row: sqlite3.Row) -> AgentRecord:
        return AgentRecord(**dict(row))

    @staticmethod
    def _document(row: sqlite3.Row) -> DocumentRecord:
        return DocumentRecord(**dict(row))

    def list(self) -> list[AgentRecord]:
        """Return all agents, newest first."""
        with closing(self._connect()) as connection:
            rows = connection.execute(
                _SELECT_AGENTS + " ORDER BY created_at DESC, rowid DESC"
            ).fetchall()
        return [self._record(row) for row in rows]

    def get(self, agent_id: str) -> AgentRecord | None:
        """Return one agent, or None when it does not exist."""
        with closing(self._connect()) as connection:
            row = connection.execute(
                _SELECT_AGENTS + " WHERE id = ?", (agent_id,)
            ).fetchone()
        return self._record(row) if row else None

    def get_source(self, agent_id: str) -> AgentSource | None:
        """Return the prompts and the legacy document text of an agent."""
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT system_prompt, prompt_template, document_text"
                " FROM agents WHERE id = ?",
                (agent_id,),
            ).fetchone()
        return AgentSource(**dict(row)) if row else None

    def create(
        self,
        name: str,
        system_prompt: str,
        prompt_template: str,
        *,
        chunk_strategy: str | None = None,
        chunk_size: int | None = None,
        chunk_overlap: int | None = None,
        chunk_heading_level: int | None = None,
        top_k: int | None = None,
        threshold: float | None = None,
        embed_model: str | None = None,
    ) -> AgentRecord:
        """Create an agent without documents."""
        agent_id = uuid.uuid4().hex
        now = self._now()
        with closing(self._connect()) as connection, connection:
            connection.execute(
                "INSERT INTO agents (id, name, system_prompt, prompt_template,"
                " created_at, updated_at, chunk_strategy, chunk_size,"
                " chunk_overlap, chunk_heading_level, top_k, threshold,"
                " embed_model) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    agent_id,
                    name,
                    system_prompt,
                    prompt_template,
                    now,
                    now,
                    chunk_strategy,
                    chunk_size,
                    chunk_overlap,
                    chunk_heading_level,
                    top_k,
                    threshold,
                    embed_model,
                ),
            )
        created = self.get(agent_id)
        assert created is not None
        return created

    def update(
        self,
        agent_id: str,
        name: str,
        system_prompt: str,
        prompt_template: str,
        *,
        chunk_strategy: str | None = None,
        chunk_size: int | None = None,
        chunk_overlap: int | None = None,
        chunk_heading_level: int | None = None,
        top_k: int | None = None,
        threshold: float | None = None,
    ) -> AgentRecord | None:
        """Replace the agent's fields and settings; the document and embed model stay."""
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                "UPDATE agents SET name = ?, system_prompt = ?, prompt_template = ?,"
                " chunk_strategy = ?, chunk_size = ?, chunk_overlap = ?,"
                " chunk_heading_level = ?, top_k = ?, threshold = ?, updated_at = ?"
                " WHERE id = ?",
                (
                    name,
                    system_prompt,
                    prompt_template,
                    chunk_strategy,
                    chunk_size,
                    chunk_overlap,
                    chunk_heading_level,
                    top_k,
                    threshold,
                    self._now(),
                    agent_id,
                ),
            )
            if cursor.rowcount == 0:
                return None
        return self.get(agent_id)

    def set_document(
        self, agent_id: str, name: str, text: str
    ) -> AgentRecord | None:
        """Store the legacy single document, replacing any previous one."""
        return self._write_document(agent_id, name, text)

    def clear_document(self, agent_id: str) -> AgentRecord | None:
        """Remove the legacy single document."""
        return self._write_document(agent_id, None, None)

    def _write_document(
        self, agent_id: str, name: str | None, text: str | None
    ) -> AgentRecord | None:
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                "UPDATE agents SET document_name = ?, document_text = ?,"
                " updated_at = ? WHERE id = ?",
                (name, text, self._now(), agent_id),
            )
            if cursor.rowcount == 0:
                return None
        return self.get(agent_id)

    def add_document(
        self,
        agent_id: str,
        *,
        filename: str,
        title: str,
        doc_url: str,
        md_url: str,
        size_bytes: int,
        markdown_chars: int,
        chunk_count: int,
        chunking_strategy: str,
        chunking_params: str,
        embed_model: str,
        document_id: str | None = None,
    ) -> DocumentRecord:
        """Record an ingested document under its ingestion id when given."""
        document = DocumentRecord(
            id=document_id or uuid.uuid4().hex,
            agent_id=agent_id,
            filename=filename,
            title=title,
            doc_url=doc_url,
            md_url=md_url,
            size_bytes=size_bytes,
            markdown_chars=markdown_chars,
            chunk_count=chunk_count,
            chunking_strategy=chunking_strategy,
            chunking_params=chunking_params,
            embed_model=embed_model,
            ingested_at=self._now(),
        )
        with closing(self._connect()) as connection, connection:
            connection.execute(
                "INSERT INTO documents (id, agent_id, filename, title, doc_url,"
                " md_url, size_bytes, markdown_chars, chunk_count,"
                " chunking_strategy, chunking_params, embed_model, ingested_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    document.id,
                    document.agent_id,
                    document.filename,
                    document.title,
                    document.doc_url,
                    document.md_url,
                    document.size_bytes,
                    document.markdown_chars,
                    document.chunk_count,
                    document.chunking_strategy,
                    document.chunking_params,
                    document.embed_model,
                    document.ingested_at,
                ),
            )
        return document

    def list_documents(self, agent_id: str) -> list[DocumentRecord]:
        """Return the agent's documents, newest first."""
        with closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT * FROM documents WHERE agent_id = ?"
                " ORDER BY ingested_at DESC, rowid DESC",
                (agent_id,),
            ).fetchall()
        return [self._document(row) for row in rows]

    def count_documents(self, agent_id: str) -> int:
        """Number of documents ingested for an agent."""
        with closing(self._connect()) as connection:
            return int(
                connection.execute(
                    "SELECT COUNT(*) FROM documents WHERE agent_id = ?",
                    (agent_id,),
                ).fetchone()[0]
            )

    def delete(self, agent_id: str) -> bool:
        """Delete an agent and its document rows. Returns False when unknown."""
        with closing(self._connect()) as connection, connection:
            connection.execute(
                "DELETE FROM documents WHERE agent_id = ?", (agent_id,)
            )
            cursor = connection.execute(
                "DELETE FROM agents WHERE id = ?", (agent_id,)
            )
            return cursor.rowcount > 0
