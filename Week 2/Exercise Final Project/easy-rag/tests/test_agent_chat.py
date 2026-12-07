import json
import logging
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.dependencies import get_llm_client
from app.main import create_app
from app.services.llm_client import LLMClient

BASE_URL = "http://models.test/v1"
Handler = Callable[[httpx.Request], httpx.Response]

TEMPLATE = "Context:\n{context}\n\nQuestion: {user_input}"
DOCUMENT = "Robotland builds friendly robots. The CEO is Ada."
SYSTEM_PROMPT = "You answer questions about the robot company."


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
    tmp_path: Path, handler: Handler, **settings_overrides: object
) -> TestClient:
    settings = Settings(
        _env_file=None,
        models_api_url=BASE_URL,
        default_model="test-model",
        data_dir=tmp_path,
        **settings_overrides,
    )
    app = create_app(settings)
    app.dependency_overrides[get_llm_client] = lambda: LLMClient(
        settings, transport=httpx.MockTransport(handler)
    )
    return TestClient(app)


def make_agent(client: TestClient, *, with_document: bool = True) -> str:
    agent_id = client.post(
        "/api/agents",
        json={
            "name": "Robot expert",
            "system_prompt": SYSTEM_PROMPT,
            "prompt_template": TEMPLATE,
        },
    ).json()["id"]
    if with_document:
        client.put(
            f"/api/agents/{agent_id}/document",
            json={"name": "robots.txt", "text": DOCUMENT},
        )
    return str(agent_id)


def parse_events(body: str) -> list[dict[str, object]]:
    return [
        json.loads(line.removeprefix("data:").strip())
        for line in body.splitlines()
        if line.startswith("data:")
    ]


def user_message(text: str) -> dict[str, str]:
    return {"role": "user", "content": text}


def test_stream_sends_the_filled_prompt_upstream(tmp_path: Path) -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return sse(request)

    client = build_client(tmp_path, handler)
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
    assert upstream[3] == {
        "role": "user",
        "content": f"Context:\n{DOCUMENT}\n\nQuestion: Who is the CEO?",
    }
    assert json.dumps(upstream).count(DOCUMENT) == 1


def test_prompt_event_comes_first_and_matches_the_upstream_request(
    tmp_path: Path,
) -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return sse(request)

    client = build_client(tmp_path, handler)
    agent_id = make_agent(client)

    response = client.post(
        "/api/chat/stream",
        json={"agent_id": agent_id, "messages": [user_message("Who is the CEO?")]},
    )

    events = parse_events(response.text)
    assert [event["type"] for event in events] == ["prompt", "delta", "usage", "done"]
    prompt = events[0]
    assert prompt["messages"] == json.loads(captured[0].content)["messages"]
    final = prompt["messages"][-1]["content"]
    context = prompt["context"]
    assert final[context["start"] : context["end"]] == DOCUMENT


def test_prompt_event_is_absent_without_agent(tmp_path: Path) -> None:
    client = build_client(tmp_path, sse)

    response = client.post(
        "/api/chat/stream", json={"messages": [user_message("Hello")]}
    )

    types = [event["type"] for event in parse_events(response.text)]
    assert types == ["delta", "usage", "done"]


def test_non_streaming_chat_also_fills_the_template(tmp_path: Path) -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return completion(request)

    client = build_client(tmp_path, handler)
    agent_id = make_agent(client)

    response = client.post(
        "/api/chat",
        json={"agent_id": agent_id, "messages": [user_message("Who is the CEO?")]},
    )

    assert response.status_code == 200
    assert response.json()["message"]["content"] == "Ada."
    upstream = json.loads(captured[0].content)["messages"]
    assert upstream[0]["role"] == "system"
    assert DOCUMENT in upstream[-1]["content"]


def test_the_document_is_sent_again_on_every_turn(tmp_path: Path) -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return sse(request)

    client = build_client(tmp_path, handler)
    agent_id = make_agent(client)

    client.post(
        "/api/chat/stream",
        json={"agent_id": agent_id, "messages": [user_message("One")]},
    )
    client.post(
        "/api/chat/stream",
        json={
            "agent_id": agent_id,
            "messages": [
                user_message("One"),
                {"role": "assistant", "content": "Answer"},
                user_message("Two"),
            ],
        },
    )

    for request in captured:
        assert json.dumps(json.loads(request.content)["messages"]).count(DOCUMENT) == 1


@pytest.mark.parametrize("path", ["/api/chat", "/api/chat/stream"])
def test_unknown_agent_returns_404(tmp_path: Path, path: str) -> None:
    client = build_client(tmp_path, completion)

    response = client.post(
        path, json={"agent_id": "missing", "messages": [user_message("Hi")]}
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Agent not found."}


@pytest.mark.parametrize("path", ["/api/chat", "/api/chat/stream"])
def test_agent_without_document_returns_409(tmp_path: Path, path: str) -> None:
    client = build_client(tmp_path, completion)
    agent_id = make_agent(client, with_document=False)

    response = client.post(
        path, json={"agent_id": agent_id, "messages": [user_message("Hi")]}
    )

    assert response.status_code == 409
    assert response.json() == {"detail": "This agent has no document yet."}


@pytest.mark.parametrize("path", ["/api/chat", "/api/chat/stream"])
def test_images_with_an_agent_return_422(tmp_path: Path, path: str) -> None:
    client = build_client(tmp_path, completion)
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
    client = build_client(tmp_path, completion)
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


def test_size_limits_apply_to_raw_messages_not_to_the_document(
    tmp_path: Path,
) -> None:
    client = build_client(tmp_path, sse, max_message_chars=20)
    agent_id = make_agent(client)

    allowed = client.post(
        "/api/chat/stream",
        json={"agent_id": agent_id, "messages": [user_message("Who is the CEO?")]},
    )
    rejected = client.post(
        "/api/chat/stream",
        json={"agent_id": agent_id, "messages": [user_message("x" * 21)]},
    )

    assert len(DOCUMENT) > 20
    assert allowed.status_code == 200
    assert rejected.status_code == 422


def test_unreachable_server_before_streaming_is_still_a_json_error(
    tmp_path: Path,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    client = build_client(tmp_path, handler)
    agent_id = make_agent(client)

    response = client.post(
        "/api/chat/stream",
        json={"agent_id": agent_id, "messages": [user_message("Hi")]},
    )

    assert response.status_code == 502
    assert response.json() == {"detail": "Could not reach the model server."}


def test_api_key_never_appears_in_events_or_logs(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    client = build_client(tmp_path, sse, models_api_key="super-secret-key")
    agent_id = make_agent(client)

    response = client.post(
        "/api/chat/stream",
        json={"agent_id": agent_id, "messages": [user_message("Who is the CEO?")]},
    )

    assert response.status_code == 200
    assert "super-secret-key" not in response.text
    assert "super-secret-key" not in caplog.text
    assert DOCUMENT not in caplog.text


def test_chat_without_agent_does_not_touch_the_database(tmp_path: Path) -> None:
    client = build_client(tmp_path, sse)

    response = client.post(
        "/api/chat/stream", json={"messages": [user_message("Hello")]}
    )

    assert response.status_code == 200
    assert not (tmp_path / "agents.db").exists()
