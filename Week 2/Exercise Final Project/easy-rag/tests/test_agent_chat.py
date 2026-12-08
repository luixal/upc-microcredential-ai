import json
import logging
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.dependencies import get_llm_client, get_vector_store
from app.main import create_app
from app.services.embeddings import EmbeddingError
from app.services.llm_client import LLMClient
from app.services.retrieval import REFUSAL_TEXT
from app.services.vectors import VectorStore
from fakes import FakeEmbedder

BASE_URL = "http://models.test/v1"
Handler = Callable[[httpx.Request], httpx.Response]

SYSTEM_PROMPT = "You answer questions about the robot company."
TEMPLATE = "Context:\n{context}\n\nQuestion: {user_input}"
ROBOT_DOC = (
    "# Robotland\n\nRobotland builds friendly robots. "
    "The CEO is Ada Lovelace."
)
RECIPE_DOC = "# Pancakes\n\nPancakes need flour, milk and eggs."


class SwitchableEmbedder(FakeEmbedder):
    """A fake embedder that can start failing on demand."""

    def __init__(self) -> None:
        super().__init__()
        self.fail = False

    def embed(self, model: str, texts: list[str]) -> list[list[float]]:
        if self.fail:
            raise EmbeddingError(502, "Could not reach the embeddings server.")
        return super().embed(model, texts)


def completion(request: httpx.Request) -> httpx.Response:
    return httpx.Response(
        200,
        json={"choices": [{"message": {"role": "assistant", "content": "Ada."}}]},
    )


def sse(request: httpx.Request) -> httpx.Response:
    chunks = (
        b'data: {"choices":[{"delta":{"content":"Ada"}}]}\n\n'
        b'data: {"choices":[],"usage":{"prompt_tokens":40,"completion_tokens":1}}\n\n'
        b"data: [DONE]\n\n"
    )
    return httpx.Response(
        200, headers={"content-type": "text/event-stream"}, content=chunks
    )


def build_client(
    tmp_path: Path,
    handler: Handler,
    embedder=None,
    **settings_overrides: object,
) -> tuple[TestClient, VectorStore, Settings]:
    settings = Settings(
        _env_file=None,
        models_api_url=BASE_URL,
        default_model="test-model",
        data_dir=tmp_path,
        **settings_overrides,
    )
    vectors = VectorStore(settings, embedder or FakeEmbedder())
    app = create_app(settings)
    app.dependency_overrides[get_llm_client] = lambda: LLMClient(
        settings, transport=httpx.MockTransport(handler)
    )
    app.dependency_overrides[get_vector_store] = lambda: vectors
    return TestClient(app), vectors, settings


def make_agent(
    client: TestClient,
    *,
    documents: list[tuple[str, str]] | None = None,
    **overrides: object,
) -> str:
    body = {
        "name": "Robot expert",
        "system_prompt": SYSTEM_PROMPT,
        "prompt_template": TEMPLATE,
        "threshold": 0.3,
        **overrides,
    }
    agent_id = str(client.post("/api/agents", json=body).json()["id"])
    if documents is None:
        documents = [("robotland.md", ROBOT_DOC)]
    for name, text in documents:
        response = client.post(
            f"/api/agents/{agent_id}/documents",
            files={"file": (name, text.encode(), "text/markdown")},
        )
        assert response.status_code == 201, response.text
    return agent_id


def user_message(text: str) -> dict[str, str]:
    return {"role": "user", "content": text}


def parse_events(body: str) -> list[dict[str, object]]:
    return [
        json.loads(line.removeprefix("data:").strip())
        for line in body.splitlines()
        if line.startswith("data:")
    ]


def test_stream_sends_the_retrieved_context_upstream(tmp_path: Path) -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return sse(request)

    client, _, _ = build_client(tmp_path, handler)
    agent_id = make_agent(client)
    history = [
        user_message("Hello"),
        {"role": "assistant", "content": "Hi, ask me about robots."},
        user_message("Who is the CEO?"),
    ]

    response = client.post(
        "/api/chat/stream", json={"agent_id": agent_id, "messages": history}
    )

    assert response.status_code == 200
    upstream = json.loads(captured[0].content)["messages"]
    assert upstream[0] == {"role": "system", "content": SYSTEM_PROMPT}
    assert upstream[1] == history[0]
    assert upstream[2] == history[1]
    final = upstream[3]["content"]
    assert 'Source: "Robotland"' in final
    assert "Robotland builds friendly robots." in final
    assert final.endswith("Question: Who is the CEO?")
    assert json.dumps(upstream).count("Robotland builds friendly robots.") == 1


def test_sources_event_comes_first_and_prompt_matches_upstream(
    tmp_path: Path,
) -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return sse(request)

    client, _, _ = build_client(tmp_path, handler)
    agent_id = make_agent(client)

    response = client.post(
        "/api/chat/stream",
        json={"agent_id": agent_id, "messages": [user_message("Who is the CEO?")]},
    )

    events = parse_events(response.text)
    assert [event["type"] for event in events] == [
        "sources",
        "prompt",
        "delta",
        "usage",
        "done",
    ]

    sources = events[0]
    assert sources["refused"] is False
    assert sources["top_k"] == 4
    assert sources["threshold"] == 0.3
    assert len(sources["chunks"]) == 1
    chunk = sources["chunks"][0]
    assert chunk["title"] == "Robotland"
    assert chunk["chunk_number"] == 0
    assert chunk["doc_url"].startswith(f"/static/documents/{agent_id}/")
    assert chunk["md_url"].endswith(".md")
    assert chunk["similarity"] > 0
    assert "Robotland builds friendly robots." in chunk["text"]
    assert sources["closest"]["title"] == "Robotland"

    prompt = events[1]
    assert prompt["messages"] == json.loads(captured[0].content)["messages"]
    final = prompt["messages"][-1]["content"]
    context = prompt["context"]
    assert "Source: \"Robotland\"" in final[context["start"] : context["end"]]


def test_prompt_event_is_absent_without_agent(tmp_path: Path) -> None:
    client, _, _ = build_client(tmp_path, sse)

    response = client.post(
        "/api/chat/stream", json={"messages": [user_message("Hello")]}
    )

    types = [event["type"] for event in parse_events(response.text)]
    assert types == ["delta", "usage", "done"]


def test_non_streaming_chat_includes_sources(tmp_path: Path) -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return completion(request)

    client, _, _ = build_client(tmp_path, handler)
    agent_id = make_agent(client)

    response = client.post(
        "/api/chat",
        json={"agent_id": agent_id, "messages": [user_message("Who is the CEO?")]},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["message"]["content"] == "Ada."
    assert body["sources"]["refused"] is False
    assert body["sources"]["chunks"][0]["title"] == "Robotland"
    upstream = json.loads(captured[0].content)["messages"]
    assert 'Source: "Robotland"' in upstream[-1]["content"]


def test_plain_chat_has_no_sources(tmp_path: Path) -> None:
    client, _, _ = build_client(tmp_path, completion)

    body = client.post(
        "/api/chat", json={"messages": [user_message("Hello")]}
    ).json()

    assert body["sources"] is None


def test_below_threshold_question_is_refused(tmp_path: Path) -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return sse(request)

    client, _, _ = build_client(tmp_path, handler)
    agent_id = make_agent(client)

    response = client.post(
        "/api/chat/stream",
        json={
            "agent_id": agent_id,
            "messages": [user_message("Give me a pancake recipe")],
        },
    )

    events = parse_events(response.text)
    assert [event["type"] for event in events] == ["sources", "delta", "done"]
    assert events[0]["refused"] is True
    assert events[0]["chunks"] == []
    assert events[0]["closest"] is not None
    assert events[1]["content"] == REFUSAL_TEXT
    assert captured == []


def test_refusal_without_streaming_returns_the_same_text(tmp_path: Path) -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return completion(request)

    client, _, _ = build_client(tmp_path, handler)
    agent_id = make_agent(client)

    response = client.post(
        "/api/chat",
        json={"agent_id": agent_id, "messages": [user_message("A recipe, please")]},
    )

    assert response.status_code == 200
    assert response.json()["message"]["content"] == REFUSAL_TEXT
    assert response.json()["sources"]["refused"] is True
    assert captured == []


def test_only_the_matching_document_is_used(tmp_path: Path) -> None:
    client, _, _ = build_client(tmp_path, sse)
    agent_id = make_agent(
        client,
        documents=[("robotland.md", ROBOT_DOC), ("recipes.md", RECIPE_DOC)],
    )

    response = client.post(
        "/api/chat/stream",
        json={
            "agent_id": agent_id,
            "messages": [user_message("Robotland CEO Ada Lovelace")],
        },
    )

    sources = parse_events(response.text)[0]
    assert sources["refused"] is False
    assert sources["chunks"]
    assert {chunk["title"] for chunk in sources["chunks"]} == {"Robotland"}


def test_top_k_comes_from_the_agent(tmp_path: Path) -> None:
    long_doc = "# Robots\n\n" + ("robots move fast. " * 60)
    client, vectors, _ = build_client(tmp_path, sse)
    agent_id = make_agent(
        client,
        documents=[("robots.md", long_doc)],
        chunk_size=100,
        chunk_overlap=10,
        threshold=0.0,
        top_k=1,
    )

    response = client.post(
        "/api/chat/stream",
        json={
            "agent_id": agent_id,
            "messages": [user_message("robots move fast")],
        },
    )

    sources = parse_events(response.text)[0]
    assert sources["top_k"] == 1
    assert len(sources["chunks"]) == 1
    collection = vectors.open_collection(agent_id, "nomic-embed-text")
    assert vectors.count(collection) > 1


def test_threshold_comes_from_the_agent(tmp_path: Path) -> None:
    client, _, _ = build_client(tmp_path, sse)
    strict = make_agent(client, threshold=0.99)
    lenient = make_agent(client, threshold=0.0)

    strict_events = parse_events(
        client.post(
            "/api/chat/stream",
            json={"agent_id": strict, "messages": [user_message("Who is the CEO?")]},
        ).text
    )
    lenient_events = parse_events(
        client.post(
            "/api/chat/stream",
            json={"agent_id": lenient, "messages": [user_message("Who is the CEO?")]},
        ).text
    )

    assert strict_events[0]["refused"] is True
    assert lenient_events[0]["refused"] is False


def test_orphan_chunks_are_ignored(tmp_path: Path) -> None:
    client, vectors, _ = build_client(tmp_path, sse)
    agent_id = make_agent(client, threshold=0.0)
    collection = vectors.open_collection(agent_id, "nomic-embed-text")
    vectors.add_chunk(
        collection,
        "SECRET ORPHAN TEXT about pancakes",
        {"source": "orphan", "chunk_number": 0, "title": "Orphan"},
    )

    response = client.post(
        "/api/chat/stream",
        json={
            "agent_id": agent_id,
            "messages": [user_message("SECRET ORPHAN TEXT about pancakes")],
        },
    )

    sources = parse_events(response.text)[0]
    titles = [chunk["title"] for chunk in sources["chunks"]]
    assert "Orphan" not in titles
    assert sources["closest"]["title"] != "Orphan"
    assert all(chunk["document_id"] != "orphan" for chunk in sources["chunks"])


def test_embeddings_failure_before_streaming_is_json(tmp_path: Path) -> None:
    embedder = SwitchableEmbedder()
    client, _, _ = build_client(tmp_path, sse, embedder=embedder)
    agent_id = make_agent(client)
    embedder.fail = True

    response = client.post(
        "/api/chat/stream",
        json={"agent_id": agent_id, "messages": [user_message("Who is the CEO?")]},
    )

    assert response.status_code == 502
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == {"detail": "Could not reach the embeddings server."}


def test_agent_without_documents_returns_409(tmp_path: Path) -> None:
    client, _, _ = build_client(tmp_path, sse)
    agent_id = make_agent(client, documents=[])

    for path in ("/api/chat", "/api/chat/stream"):
        response = client.post(
            path,
            json={"agent_id": agent_id, "messages": [user_message("Hi")]},
        )
        assert response.status_code == 409
        assert response.json() == {"detail": "This agent has no documents yet."}


@pytest.mark.parametrize("path", ["/api/chat", "/api/chat/stream"])
def test_unknown_agent_returns_404(tmp_path: Path, path: str) -> None:
    client, _, _ = build_client(tmp_path, sse)

    response = client.post(
        path, json={"agent_id": "missing", "messages": [user_message("Hi")]}
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Agent not found."}


@pytest.mark.parametrize("path", ["/api/chat", "/api/chat/stream"])
def test_images_with_an_agent_return_422(tmp_path: Path, path: str) -> None:
    client, _, _ = build_client(tmp_path, sse)
    agent_id = make_agent(client)
    message = {
        "role": "user",
        "content": [
            {"type": "text", "text": "What is this?"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
        ],
    }

    response = client.post(path, json={"agent_id": agent_id, "messages": [message]})

    assert response.status_code == 422
    assert response.json() == {"detail": "Images are not supported with agents yet."}


def test_last_message_must_be_from_the_user(tmp_path: Path) -> None:
    client, _, _ = build_client(tmp_path, sse)
    agent_id = make_agent(client)

    response = client.post(
        "/api/chat/stream",
        json={
            "agent_id": agent_id,
            "messages": [
                user_message("Hi"),
                {"role": "assistant", "content": "Hello"},
            ],
        },
    )

    assert response.status_code == 422


def test_size_limits_apply_to_the_raw_question(tmp_path: Path) -> None:
    client, _, _ = build_client(tmp_path, sse, max_message_chars=20)
    agent_id = make_agent(client)

    allowed = client.post(
        "/api/chat/stream",
        json={"agent_id": agent_id, "messages": [user_message("Who is the CEO?")]},
    )
    rejected = client.post(
        "/api/chat/stream",
        json={"agent_id": agent_id, "messages": [user_message("x" * 21)]},
    )

    assert allowed.status_code == 200
    assert rejected.status_code == 422


def test_unreachable_server_before_streaming_is_still_a_json_error(
    tmp_path: Path,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    client, _, _ = build_client(tmp_path, handler)
    agent_id = make_agent(client)

    response = client.post(
        "/api/chat/stream",
        json={"agent_id": agent_id, "messages": [user_message("Who is the CEO?")]},
    )

    assert response.status_code == 502
    assert response.json() == {"detail": "Could not reach the model server."}


def test_api_key_never_appears_in_events_or_logs(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    client, _, _ = build_client(tmp_path, sse, models_api_key="super-secret-key")
    agent_id = make_agent(client)

    response = client.post(
        "/api/chat/stream",
        json={"agent_id": agent_id, "messages": [user_message("Who is the CEO?")]},
    )

    assert response.status_code == 200
    assert "super-secret-key" not in response.text
    assert "super-secret-key" not in caplog.text
    assert "Robotland builds friendly robots." not in caplog.text


def test_chat_without_agent_does_not_touch_the_database(tmp_path: Path) -> None:
    client, _, _ = build_client(tmp_path, sse)

    response = client.post(
        "/api/chat/stream", json={"messages": [user_message("Hello")]}
    )

    assert response.status_code == 200
    assert not (tmp_path / "agents.db").exists()