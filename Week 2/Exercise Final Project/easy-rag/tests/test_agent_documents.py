from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.prompts import DEFAULT_PROMPT_TEMPLATE

AGENT = {
    "name": "Robot expert",
    "system_prompt": "You answer questions about the robot company.",
    "prompt_template": DEFAULT_PROMPT_TEMPLATE,
}
DOCUMENT = {"name": "robots.txt", "text": "Robotland builds friendly robots."}


def build_client(tmp_path: Path, **settings: object) -> TestClient:
    config = Settings(_env_file=None, data_dir=tmp_path, **settings)
    return TestClient(create_app(config))


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    return build_client(tmp_path)


@pytest.fixture
def agent_id(client: TestClient) -> str:
    return str(client.post("/api/agents", json=AGENT).json()["id"])


def test_upload_stores_the_document(client: TestClient, agent_id: str) -> None:
    response = client.put(f"/api/agents/{agent_id}/document", json=DOCUMENT)

    assert response.status_code == 200
    summary = response.json()
    assert summary["id"] == agent_id
    assert summary["document_name"] == "robots.txt"
    assert summary["document_chars"] == len(DOCUMENT["text"])
    assert DOCUMENT["text"] not in response.text
    assert client.get(f"/api/agents/{agent_id}").json()["document_name"] == "robots.txt"


def test_upload_replaces_the_previous_document(
    client: TestClient, agent_id: str
) -> None:
    client.put(f"/api/agents/{agent_id}/document", json=DOCUMENT)

    response = client.put(
        f"/api/agents/{agent_id}/document", json={"name": "new.md", "text": "Short."}
    )

    assert response.status_code == 200
    assert response.json()["document_name"] == "new.md"
    assert response.json()["document_chars"] == len("Short.")


def test_document_text_is_kept_verbatim(client: TestClient, agent_id: str) -> None:
    text = "  Line one\n\n  {context} and {user_input}  \n"

    response = client.put(
        f"/api/agents/{agent_id}/document", json={"name": "raw.txt", "text": text}
    )

    assert response.json()["document_chars"] == len(text)


def test_delete_removes_the_document(client: TestClient, agent_id: str) -> None:
    client.put(f"/api/agents/{agent_id}/document", json=DOCUMENT)

    response = client.delete(f"/api/agents/{agent_id}/document")

    assert response.status_code == 204
    detail = client.get(f"/api/agents/{agent_id}").json()
    assert detail["document_name"] is None
    assert detail["document_chars"] == 0


def test_agent_update_keeps_the_document(client: TestClient, agent_id: str) -> None:
    client.put(f"/api/agents/{agent_id}/document", json=DOCUMENT)

    response = client.put(f"/api/agents/{agent_id}", json={**AGENT, "name": "Renamed"})

    assert response.json()["document_name"] == "robots.txt"


@pytest.mark.parametrize("method", ["put", "delete"])
def test_unknown_agent_returns_404(client: TestClient, method: str) -> None:
    kwargs = {"json": DOCUMENT} if method == "put" else {}

    response = client.request(method, "/api/agents/nope/document", **kwargs)

    assert response.status_code == 404
    assert response.json() == {"detail": "Agent not found."}


@pytest.mark.parametrize(
    "body",
    [
        {"name": "a.txt", "text": ""},
        {"name": "a.txt", "text": "  \n\t "},
        {"name": "a.txt", "text": "binary\x00data"},
        {"name": "", "text": "Some text"},
        {"name": "   ", "text": "Some text"},
        {"name": "x" * 256, "text": "Some text"},
        {"text": "Some text"},
    ],
)
def test_invalid_documents_return_422(
    client: TestClient, agent_id: str, body: dict[str, str]
) -> None:
    response = client.put(f"/api/agents/{agent_id}/document", json=body)

    assert response.status_code == 422
    assert client.get(f"/api/agents/{agent_id}").json()["document_name"] is None


def test_document_over_the_limit_returns_422(tmp_path: Path) -> None:
    client = build_client(tmp_path, max_document_chars=10)
    agent_id = client.post("/api/agents", json=AGENT).json()["id"]

    too_long = client.put(
        f"/api/agents/{agent_id}/document", json={"name": "a.txt", "text": "x" * 11}
    )
    exact = client.put(
        f"/api/agents/{agent_id}/document", json={"name": "a.txt", "text": "x" * 10}
    )

    assert too_long.status_code == 422
    assert too_long.json() == {
        "detail": "Document too long: at most 10 characters are allowed."
    }
    assert exact.status_code == 200
