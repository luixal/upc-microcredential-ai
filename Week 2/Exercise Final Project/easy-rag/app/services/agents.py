"""SQLite store for agents (name, system prompt, prompt template, document)."""

import sqlite3
import threading
import uuid
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

DATABASE_FILE = "agents.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS agents (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    system_prompt TEXT NOT NULL,
    prompt_template TEXT NOT NULL,
    document_name TEXT,
    document_text TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
)
"""

# The document text is never selected here: only its length is needed.
_SELECT_AGENTS = """
SELECT id, name, system_prompt, prompt_template, document_name,
       COALESCE(LENGTH(document_text), 0) AS document_chars,
       created_at, updated_at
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


@dataclass(frozen=True)
class AgentSource:
    """Everything needed to build a prompt for an agent, document included."""

    system_prompt: str
    prompt_template: str
    document_text: str | None


class AgentStore:
    """Persistence for agents.

    Every operation opens its own short-lived connection, so the store can be
    used from FastAPI's thread pool without sharing connections. The data
    folder and the table are created on first use, so building a store (or
    importing the app) never touches the disk.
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
                connection.execute(_SCHEMA)
            self._ready = True

    @staticmethod
    def _now() -> str:
        return datetime.now(UTC).isoformat(timespec="milliseconds")

    @staticmethod
    def _record(row: sqlite3.Row) -> AgentRecord:
        return AgentRecord(**dict(row))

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
        """Return the prompts and the document text used to chat with an agent."""
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT system_prompt, prompt_template, document_text"
                " FROM agents WHERE id = ?",
                (agent_id,),
            ).fetchone()
        return AgentSource(**dict(row)) if row else None

    def create(
        self, name: str, system_prompt: str, prompt_template: str
    ) -> AgentRecord:
        """Create an agent without a document."""
        agent_id = uuid.uuid4().hex
        now = self._now()
        with closing(self._connect()) as connection, connection:
            connection.execute(
                "INSERT INTO agents (id, name, system_prompt, prompt_template,"
                " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (agent_id, name, system_prompt, prompt_template, now, now),
            )
        created = self.get(agent_id)
        assert created is not None
        return created

    def update(
        self, agent_id: str, name: str, system_prompt: str, prompt_template: str
    ) -> AgentRecord | None:
        """Replace name, system prompt and template; the document is kept."""
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                "UPDATE agents SET name = ?, system_prompt = ?, prompt_template = ?,"
                " updated_at = ? WHERE id = ?",
                (name, system_prompt, prompt_template, self._now(), agent_id),
            )
            if cursor.rowcount == 0:
                return None
        return self.get(agent_id)

    def set_document(
        self, agent_id: str, name: str, text: str
    ) -> AgentRecord | None:
        """Store the agent's document, replacing any previous one."""
        return self._write_document(agent_id, name, text)

    def clear_document(self, agent_id: str) -> AgentRecord | None:
        """Remove the agent's document."""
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

    def delete(self, agent_id: str) -> bool:
        """Delete an agent. Returns False when it does not exist."""
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                "DELETE FROM agents WHERE id = ?", (agent_id,)
            )
            return cursor.rowcount > 0