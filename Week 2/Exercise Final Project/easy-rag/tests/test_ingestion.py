import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.dependencies import get_vector_store
from app.main import create_app
from app.services.embeddings import EmbeddingError
from app.services.vectors import VectorStore
from fakes import FakeEmbedder

AGENT = {
    "name": "Docs",
    "system_prompt": "Answer from the documents.",
    "prompt_template": "Context:\n{context}\n\nQuestion: {user_input}",
}


class FailingEmbedder:
    """An embedder that always fails, to test error handling."""

    def embed(self, model: str, texts: list[str]) -> list[list[float]]:
        raise EmbeddingError(502, "Could not reach the embeddings server.")


def build_client(
    tmp_path: Path, embedder=None, **settings_overrides: object
) -> tuple[TestClient, VectorStore, Settings]:
    settings = Settings(
        _env_file=None, data_dir=tmp_path, **settings_overrides
    )
    vectors = VectorStore(settings, embedder or FakeEmbedder())
    app = create_app(settings)
    app.dependency_overrides[get_vector_store] = lambda: vectors
    return TestClient(app), vectors, settings


def create_agent(client: TestClient, **overrides: object) -> dict[str, object]:
    response = client.post("/api/agents", json={**AGENT, **overrides})
    assert response.status_code == 201
    return response.json()


def upload(
    client: TestClient,
    agent_id: str,
    name: str = "notes.md",
    content: bytes = b"# Notes\n\nBody.",
    content_type: str = "text/markdown",
):
    return client.post(
        f"/api/agents/{agent_id}/documents",
        files={"file": (name, content, content_type)},
    )


def test_upload_ingests_and_serves_the_document(tmp_path: Path) -> None:
    client, vectors, _ = build_client(tmp_path)
    agent = create_agent(client)
    content = (
        b"# Robotland\n\nThe Pallet Pup reaches 2.4 m/s on smooth floors.\n\n"
        b"Another paragraph about the company."
    )

    response = upload(client, str(agent["id"]), "robotland.md", content)

    assert response.status_code == 201, response.text
    document = response.json()
    assert document["filename"] == "robotland.md"
    assert document["title"] == "Robotland"
    assert document["chunk_count"] >= 1
    assert document["chunking_strategy"] == "chars"
    assert document["chunking_params"] == "size=800,overlap=100"
    assert document["doc_url"].startswith(f"/static/documents/{agent['id']}/")
    assert document["md_url"].endswith(".md")

    folder = tmp_path / "static" / "documents" / str(agent["id"]) / document["id"]
    assert (folder / "original" / "robotland.md").read_bytes() == content
    assert (folder / "robotland.md").is_file()
    assert client.get(document["doc_url"]).status_code == 200
    assert client.get(document["md_url"]).status_code == 200

    collection = vectors.open_collection(str(agent["id"]), "nomic-embed-text")
    assert vectors.count(collection) == document["chunk_count"]
    hit = vectors.search(collection, "Pallet Pup speed", top_k=1)[0]
    assert hit.metadata["source"] == document["id"]
    assert hit.metadata["doc_url"] == document["doc_url"]
    assert hit.metadata["title"] == "Robotland"
    assert hit.metadata["chunk_number"] == 0
    assert hit.metadata["chunking_strategy"] == "chars"

    assert client.get(f"/api/agents/{agent['id']}").json()["document_count"] == 1
    listed = client.get(f"/api/agents/{agent['id']}/documents").json()
    assert [entry["id"] for entry in listed] == [document["id"]]


def test_upload_uses_the_agent_chunking_settings(tmp_path: Path) -> None:
    client, vectors, _ = build_client(tmp_path)
    agent = create_agent(client, chunk_size=100, chunk_overlap=10)
    content = b"word " * 80  # 400 characters

    document = upload(client, str(agent["id"]), "long.txt", content).json()

    assert document["chunk_count"] > 1
    assert document["chunking_params"] == "size=100,overlap=10"
    collection = vectors.open_collection(str(agent["id"]), "nomic-embed-text")
    assert vectors.count(collection) == document["chunk_count"]


def test_sections_strategy_uses_the_heading_level(tmp_path: Path) -> None:
    client, _, _ = build_client(tmp_path)
    agent = create_agent(
        client, chunk_strategy="sections", chunk_heading_level=2
    )
    content = b"# One\n\nA\n\n## Two\n\nB\n\n## Three\n\nC"

    document = upload(client, str(agent["id"]), "sections.md", content).json()

    assert document["chunk_count"] == 3
    assert document["chunking_params"] == "heading_level=2"


def test_same_filename_can_be_uploaded_twice(tmp_path: Path) -> None:
    client, _, _ = build_client(tmp_path)
    agent = create_agent(client)

    first = upload(client, str(agent["id"]), "notes.md").json()
    second = upload(client, str(agent["id"]), "notes.md").json()

    assert first["id"] != second["id"]
    assert len(client.get(f"/api/agents/{agent['id']}/documents").json()) == 2


def test_filenames_are_sanitised(tmp_path: Path) -> None:
    client, _, _ = build_client(tmp_path)
    agent = create_agent(client)

    document = upload(
        client, str(agent["id"]), "../../evil name.md", b"# T\n\nBody."
    ).json()

    assert document["filename"] == "evil_name.md"
    assert not (tmp_path / "evil_name.md").exists()
    assert document["doc_url"].startswith(f"/static/documents/{agent['id']}/")


def test_text_files_use_the_filename_as_title(tmp_path: Path) -> None:
    client, _, _ = build_client(tmp_path)
    agent = create_agent(client)

    document = upload(
        client, str(agent["id"]), "notes.txt", b"Plain body."
    ).json()

    assert document["title"] == "notes.txt"
    assert document["md_url"].endswith("/notes.md")


def test_unsupported_type_returns_415(tmp_path: Path) -> None:
    client, _, _ = build_client(tmp_path)
    agent = create_agent(client)

    response = upload(client, str(agent["id"]), "virus.exe", b"MZ")

    assert response.status_code == 415
    assert ".pdf" in response.json()["detail"]


def test_too_large_file_returns_413(tmp_path: Path) -> None:
    client, _, _ = build_client(tmp_path, max_upload_mb=1)
    agent = create_agent(client)

    response = upload(
        client, str(agent["id"]), "big.txt", b"a" * (1024 * 1024 + 1)
    )

    assert response.status_code == 413
    assert "max 1 MB" in response.json()["detail"]


def test_empty_files_return_422(tmp_path: Path) -> None:
    client, _, _ = build_client(tmp_path)
    agent = create_agent(client)

    assert upload(client, str(agent["id"]), "empty.md", b"").status_code == 422
    assert upload(client, str(agent["id"]), "blank.md", b"   ").status_code == 422
    assert client.get(f"/api/agents/{agent['id']}/documents").json() == []


def test_too_many_chunks_return_422_and_clean_up(tmp_path: Path) -> None:
    client, _, _ = build_client(tmp_path, max_chunks_per_document=1)
    agent = create_agent(client, chunk_size=100, chunk_overlap=10)

    response = upload(client, str(agent["id"]), "long.txt", b"x" * 300)

    assert response.status_code == 422
    assert "too many chunks" in response.json()["detail"].lower()
    assert client.get(f"/api/agents/{agent['id']}/documents").json() == []
    agent_folder = tmp_path / "static" / "documents" / str(agent["id"])
    assert not agent_folder.exists() or not any(agent_folder.iterdir())


def test_unknown_agent_returns_404(tmp_path: Path) -> None:
    client, _, _ = build_client(tmp_path)

    assert upload(client, "missing", "notes.md").status_code == 404
    assert client.get("/api/agents/missing/documents").status_code == 404


def test_embeddings_failure_leaves_nothing_behind(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    client, vectors, _ = build_client(
        tmp_path, embedder=FailingEmbedder(), embeddings_api_key="super-secret"
    )
    agent = create_agent(client)

    response = upload(client, str(agent["id"]), "notes.md")

    assert response.status_code == 502
    assert "embeddings" in response.json()["detail"]
    assert "super-secret" not in response.text
    assert "super-secret" not in caplog.text
    assert client.get(f"/api/agents/{agent['id']}/documents").json() == []
    assert client.get(f"/api/agents/{agent['id']}").json()["document_count"] == 0
    agent_folder = tmp_path / "static" / "documents" / str(agent["id"])
    assert not agent_folder.exists() or not any(agent_folder.iterdir())
    collection = vectors.open_collection(str(agent["id"]), "nomic-embed-text")
    assert vectors.count(collection) == 0
