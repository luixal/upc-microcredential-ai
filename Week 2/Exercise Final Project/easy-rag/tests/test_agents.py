import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.dependencies import get_vector_store
from app.main import create_app
from app.prompts import DEFAULT_PROMPT_TEMPLATE
from app.services.agents import DATABASE_FILE, AgentStore
from app.services.vectors import VectorStore
from fakes import FakeEmbedder

VALID_AGENT = {
    "name": "Robot expert",
    "system_prompt": "You answer questions about the robot company.",
    "prompt_template": DEFAULT_PROMPT_TEMPLATE,
}


def build_client(data_dir: Path) -> TestClient:
    settings = Settings(_env_file=None, data_dir=data_dir)
    return TestClient(create_app(settings))


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    return build_client(tmp_path)


def create_agent(client: TestClient, **overrides: object) -> dict[str, object]:
    response = client.post("/api/agents", json={**VALID_AGENT, **overrides})
    assert response.status_code == 201
    return response.json()


def set_document(data_dir: Path, agent_id: str, name: str, text: str) -> None:
    """Simulate a document upload (the endpoint arrives in stage 09)."""
    with sqlite3.connect(data_dir / DATABASE_FILE) as connection:
        connection.execute(
            "UPDATE agents SET document_name = ?, document_text = ? WHERE id = ?",
            (name, text, agent_id),
        )


def test_create_returns_the_agent_without_document(client: TestClient) -> None:
    agent = create_agent(client)

    assert agent["name"] == "Robot expert"
    assert agent["system_prompt"] == VALID_AGENT["system_prompt"]
    assert agent["prompt_template"] == DEFAULT_PROMPT_TEMPLATE
    assert agent["document_name"] is None
    assert agent["document_chars"] == 0
    assert len(str(agent["id"])) == 32
    assert agent["created_at"] == agent["updated_at"]


def test_get_returns_the_created_agent(client: TestClient) -> None:
    created = create_agent(client)

    response = client.get(f"/api/agents/{created['id']}")

    assert response.status_code == 200
    assert response.json() == created


def test_list_is_newest_first_and_has_no_prompts(client: TestClient) -> None:
    first = create_agent(client, name="First")
    second = create_agent(client, name="Second")

    response = client.get("/api/agents")

    assert response.status_code == 200
    agents = response.json()
    assert [agent["id"] for agent in agents] == [second["id"], first["id"]]
    assert set(agents[0]) == {
        "id",
        "name",
        "document_name",
        "document_chars",
        "document_count",
        "created_at",
        "updated_at",
    }


def test_list_is_empty_without_agents(client: TestClient) -> None:
    assert client.get("/api/agents").json() == []


def test_update_replaces_the_fields(client: TestClient) -> None:
    created = create_agent(client)
    changed = {
        "name": "Renamed",
        "system_prompt": "New rules.",
        "prompt_template": "Doc: {context}\nQ: {user_input}",
    }

    response = client.put(f"/api/agents/{created['id']}", json=changed)

    assert response.status_code == 200
    updated = response.json()
    assert {key: updated[key] for key in changed} == changed
    assert updated["id"] == created["id"]
    assert updated["created_at"] == created["created_at"]
    assert updated["updated_at"] >= created["updated_at"]
    assert client.get(f"/api/agents/{created['id']}").json() == updated


def test_update_keeps_the_document(tmp_path: Path) -> None:
    client = build_client(tmp_path)
    created = create_agent(client)
    set_document(tmp_path, str(created["id"]), "notes.txt", "Robots are great.")

    response = client.put(
        f"/api/agents/{created['id']}", json={**VALID_AGENT, "name": "Renamed"}
    )

    assert response.status_code == 200
    assert response.json()["document_name"] == "notes.txt"
    assert response.json()["document_chars"] == len("Robots are great.")
    with sqlite3.connect(tmp_path / DATABASE_FILE) as connection:
        row = connection.execute("SELECT document_text FROM agents").fetchone()
    assert row == ("Robots are great.",)


def test_delete_removes_the_agent(client: TestClient) -> None:
    created = create_agent(client)

    response = client.delete(f"/api/agents/{created['id']}")

    assert response.status_code == 204
    assert response.content == b""
    assert client.get(f"/api/agents/{created['id']}").status_code == 404
    assert client.get("/api/agents").json() == []


@pytest.mark.parametrize("method", ["get", "put", "delete"])
def test_unknown_agent_returns_404(client: TestClient, method: str) -> None:
    kwargs = {"json": VALID_AGENT} if method == "put" else {}

    response = client.request(method, "/api/agents/does-not-exist", **kwargs)

    assert response.status_code == 404
    assert response.json() == {"detail": "Agent not found."}


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("name", ""),
        ("name", "   "),
        ("name", "x" * 101),
        ("system_prompt", ""),
        ("system_prompt", "  \n "),
        ("system_prompt", "x" * 4001),
        ("prompt_template", ""),
        ("prompt_template", "x" * 8001),
    ],
)
def test_invalid_fields_return_422(
    client: TestClient, field: str, value: str
) -> None:
    response = client.post("/api/agents", json={**VALID_AGENT, field: value})

    assert response.status_code == 422
    assert client.get("/api/agents").json() == []


@pytest.mark.parametrize(
    ("template", "missing"),
    [
        ("Only {user_input}", "{context}"),
        ("Only {context}", "{user_input}"),
        ("No placeholders at all", "{context}"),
    ],
)
def test_template_must_contain_both_placeholders(
    client: TestClient, template: str, missing: str
) -> None:
    response = client.post(
        "/api/agents", json={**VALID_AGENT, "prompt_template": template}
    )

    assert response.status_code == 422
    assert missing in response.text


def test_update_validates_the_template_too(client: TestClient) -> None:
    created = create_agent(client)

    response = client.put(
        f"/api/agents/{created['id']}",
        json={**VALID_AGENT, "prompt_template": "{context} only"},
    )

    assert response.status_code == 422
    assert "{user_input}" in response.text
    assert client.get(f"/api/agents/{created['id']}").json() == created


def test_names_are_trimmed(client: TestClient) -> None:
    agent = create_agent(client, name="  Padded  ")

    assert agent["name"] == "Padded"


def test_missing_fields_return_422(client: TestClient) -> None:
    response = client.post("/api/agents", json={"name": "Incomplete"})

    assert response.status_code == 422


def test_document_text_is_never_returned(tmp_path: Path) -> None:
    client = build_client(tmp_path)
    created = create_agent(client)
    secret_text = "The president of Robotland is Ada."
    set_document(tmp_path, str(created["id"]), "notes.txt", secret_text)

    responses = [
        client.get("/api/agents"),
        client.get(f"/api/agents/{created['id']}"),
        client.put(f"/api/agents/{created['id']}", json=VALID_AGENT),
    ]

    for response in responses:
        assert response.status_code == 200
        assert secret_text not in response.text
        assert "document_text" not in response.text
    summary = client.get("/api/agents").json()[0]
    assert summary["document_name"] == "notes.txt"
    assert summary["document_chars"] == len(secret_text)


def test_agents_persist_across_store_instances(tmp_path: Path) -> None:
    first_store = AgentStore(tmp_path)
    created = first_store.create("Persistent", "System.", DEFAULT_PROMPT_TEMPLATE)

    second_store = AgentStore(tmp_path)

    assert second_store.get(created.id) == created
    assert [agent.id for agent in second_store.list()] == [created.id]


def test_store_creates_the_data_folder_on_first_use(tmp_path: Path) -> None:
    data_dir = tmp_path / "nested" / "data"

    store = AgentStore(data_dir)
    assert not data_dir.exists()

    assert store.list() == []
    assert (data_dir / DATABASE_FILE).is_file()


def test_sql_injection_attempts_are_stored_as_text(client: TestClient) -> None:
    name = "x'); DROP TABLE agents;--"

    created = create_agent(client, name=name)

    assert client.get(f"/api/agents/{created['id']}").json()["name"] == name
    assert len(client.get("/api/agents").json()) == 1


def test_importing_the_app_does_not_create_the_database(tmp_path: Path) -> None:
    build_client(tmp_path)

    assert not (tmp_path / DATABASE_FILE).exists()

DEFAULT_RAG = {
    "chunk_strategy": "chars",
    "chunk_size": 800,
    "chunk_overlap": 100,
    "chunk_heading_level": 2,
    "top_k": 4,
    "threshold": 0.55,
    "embed_model": "nomic-embed-text",
}


def test_create_stores_the_default_rag_settings(client: TestClient) -> None:
    agent = create_agent(client)

    assert {key: agent[key] for key in DEFAULT_RAG} == DEFAULT_RAG


def test_create_stores_custom_rag_settings(client: TestClient) -> None:
    custom = {
        "chunk_strategy": "sections",
        "chunk_size": 1200,
        "chunk_overlap": 200,
        "chunk_heading_level": 3,
        "top_k": 7,
        "threshold": 0.3,
    }

    agent = create_agent(client, **custom)

    assert {key: agent[key] for key in custom} == custom


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("chunk_strategy", "words"),
        ("chunk_size", 50),
        ("chunk_overlap", -1),
        ("chunk_overlap", 800),
        ("chunk_heading_level", 0),
        ("chunk_heading_level", 7),
        ("top_k", 0),
        ("top_k", 21),
        ("threshold", -0.1),
        ("threshold", 1.1),
    ],
)
def test_invalid_rag_settings_return_422(
    client: TestClient, field: str, value: object
) -> None:
    response = client.post("/api/agents", json={**VALID_AGENT, field: value})

    assert response.status_code == 422
    assert client.get("/api/agents").json() == []


def test_overlap_must_be_smaller_than_the_size(client: TestClient) -> None:
    response = client.post(
        "/api/agents",
        json={**VALID_AGENT, "chunk_size": 400, "chunk_overlap": 400},
    )

    assert response.status_code == 422
    assert "chunk_overlap" in response.text


def test_update_replaces_the_rag_settings_and_keeps_the_model(
    client: TestClient,
) -> None:
    created = create_agent(client)
    changed = {
        "chunk_strategy": "sections",
        "chunk_size": 1000,
        "chunk_overlap": 50,
        "chunk_heading_level": 3,
        "top_k": 2,
        "threshold": 0.7,
    }

    response = client.put(
        f"/api/agents/{created['id']}", json={**VALID_AGENT, **changed}
    )

    assert response.status_code == 200
    updated = response.json()
    assert {key: updated[key] for key in changed} == changed
    assert updated["embed_model"] == created["embed_model"]


def test_update_without_settings_restores_the_defaults(
    client: TestClient,
) -> None:
    created = create_agent(client, chunk_strategy="sections", top_k=9)

    response = client.put(f"/api/agents/{created['id']}", json=VALID_AGENT)

    assert response.json()["chunk_strategy"] == "chars"
    assert response.json()["top_k"] == 4


def test_document_count_is_reported(tmp_path: Path) -> None:
    client = build_client(tmp_path)
    created = create_agent(client)
    store = AgentStore(tmp_path)
    store.add_document(
        str(created["id"]),
        filename="notes.md",
        title="Notes",
        doc_url="/static/documents/x/original/notes.md",
        md_url="/static/documents/x/notes.md",
        size_bytes=10,
        markdown_chars=9,
        chunk_count=2,
        chunking_strategy="chars",
        chunking_params="size=800,overlap=100",
        embed_model="nomic-embed-text",
    )

    detail = client.get(f"/api/agents/{created['id']}").json()
    summary = client.get("/api/agents").json()[0]

    assert detail["document_count"] == 1
    assert summary["document_count"] == 1


def test_delete_removes_the_collection_and_the_files(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, data_dir=tmp_path)
    vectors = VectorStore(settings, FakeEmbedder())
    app = create_app(settings)
    app.dependency_overrides[get_vector_store] = lambda: vectors
    client = TestClient(app)
    created = client.post("/api/agents", json=VALID_AGENT).json()
    agent_id = str(created["id"])

    collection = vectors.open_collection(agent_id, "fake-embed")
    vectors.add_chunk(collection, "Some text.", {"source": "doc", "chunk_number": 0})
    documents = tmp_path / "static" / "documents" / agent_id
    documents.mkdir(parents=True)
    (documents / "notes.md").write_text("Some text.")
    store = AgentStore(tmp_path)
    store.add_document(
        agent_id,
        filename="notes.md",
        title="Notes",
        doc_url="/static/documents/x/original/notes.md",
        md_url="/static/documents/x/notes.md",
        size_bytes=10,
        markdown_chars=9,
        chunk_count=1,
        chunking_strategy="chars",
        chunking_params="size=800,overlap=100",
        embed_model="fake-embed",
    )

    response = client.delete(f"/api/agents/{agent_id}")

    assert response.status_code == 204
    assert not (tmp_path / "collections" / agent_id).exists()
    assert not documents.exists()
    assert store.list() == []
    assert store.count_documents(agent_id) == 0


def test_delete_without_collection_or_files_is_fine(client: TestClient) -> None:
    created = create_agent(client)

    assert client.delete(f"/api/agents/{created['id']}").status_code == 204
    assert client.get("/api/agents").json() == []


def make_stage_12_database(path: Path) -> None:
    with sqlite3.connect(path) as connection:
        connection.execute(
            "CREATE TABLE agents ("
            "id TEXT PRIMARY KEY, name TEXT NOT NULL, system_prompt TEXT NOT NULL,"
            " prompt_template TEXT NOT NULL, document_name TEXT, document_text TEXT,"
            " created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO agents VALUES ('old-agent', 'Old agent', 'System.',"
            " 'Template {context} {user_input}', NULL, NULL,"
            " '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"
        )
        connection.execute("PRAGMA user_version = 0")


def test_migration_upgrades_a_stage_12_database(tmp_path: Path) -> None:
    make_stage_12_database(tmp_path / DATABASE_FILE)

    store = AgentStore(tmp_path)
    record = store.get("old-agent")

    assert record is not None
    assert record.name == "Old agent"
    assert record.chunk_strategy is None
    assert record.document_count == 0
    with sqlite3.connect(tmp_path / DATABASE_FILE) as connection:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        columns = {row[1] for row in connection.execute("PRAGMA table_info(agents)")}
    assert version == 1
    assert set(DEFAULT_RAG) - {"embed_model"} <= columns
    assert "embed_model" in columns

    AgentStore(tmp_path).list()


def test_legacy_agent_gets_the_defaults_from_the_api(tmp_path: Path) -> None:
    make_stage_12_database(tmp_path / DATABASE_FILE)
    client = build_client(tmp_path)

    response = client.get("/api/agents/old-agent")

    assert response.status_code == 200
    detail = response.json()
    assert {key: detail[key] for key in DEFAULT_RAG} == DEFAULT_RAG
    assert detail["document_count"] == 0
