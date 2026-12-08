import json
from collections.abc import Callable

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.routers.chat import get_llm_client
from app.services.llm_client import LLMClient

BASE_URL = "http://models.test/v1"
Handler = Callable[[httpx.Request], httpx.Response]


def build_client(handler: Handler, **settings_overrides: object) -> TestClient:
    """Build the app with a mocked model server transport."""
    settings = Settings(_env_file=None, models_api_url=BASE_URL, **settings_overrides)
    app = create_app(settings)
    app.dependency_overrides[get_llm_client] = lambda: LLMClient(
        settings, transport=httpx.MockTransport(handler)
    )
    return TestClient(app)


def completion_handler(
    content: str = "Hello!",
    captured: list[httpx.Request] | None = None,
) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        if captured is not None:
            captured.append(request)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"role": "assistant", "content": content}}]},
        )

    return handler


def user_message(text: str = "Hello") -> dict[str, str]:
    return {"role": "user", "content": text}


def test_chat_returns_assistant_reply() -> None:
    captured: list[httpx.Request] = []
    client = build_client(completion_handler("Hi there", captured))

    response = client.post(
        "/api/chat",
        json={"model": "test-model", "messages": [user_message()]},
    )

    assert response.status_code == 200
    assert response.json() == {
        "model": "test-model",
        "message": {"role": "assistant", "content": "Hi there"},
        "sources": None,
    }

    request = captured[0]
    assert request.method == "POST"
    assert str(request.url) == f"{BASE_URL}/chat/completions"
    assert "authorization" not in request.headers
    assert json.loads(request.content) == {
        "model": "test-model",
        "messages": [user_message()],
        "stream": False,
    }


def test_api_key_is_sent_only_when_configured() -> None:
    captured: list[httpx.Request] = []
    client = build_client(
        completion_handler(captured=captured),
        models_api_key="secret-key",
    )

    client.post(
        "/api/chat",
        json={"model": "test-model", "messages": [user_message()]},
    )

    assert captured[0].headers["authorization"] == "Bearer secret-key"


def test_default_model_is_used_when_model_is_omitted() -> None:
    captured: list[httpx.Request] = []
    client = build_client(
        completion_handler(captured=captured),
        default_model="default-model",
    )

    response = client.post("/api/chat", json={"messages": [user_message()]})

    assert response.status_code == 200
    assert response.json()["model"] == "default-model"
    assert json.loads(captured[0].content)["model"] == "default-model"


def test_missing_model_returns_400() -> None:
    captured: list[httpx.Request] = []
    client = build_client(completion_handler(captured=captured))

    response = client.post("/api/chat", json={"messages": [user_message()]})

    assert response.status_code == 400
    assert "DEFAULT_MODEL" in response.json()["detail"]
    assert captured == []


@pytest.mark.parametrize(
    "payload",
    [
        {"messages": []},
        {"messages": [{"role": "robot", "content": "Hello"}]},
        {"messages": [{"role": "user", "content": ""}]},
        {},
    ],
)
def test_invalid_payload_returns_422(payload: dict[str, object]) -> None:
    client = build_client(completion_handler(), default_model="test-model")

    response = client.post("/api/chat", json=payload)

    assert response.status_code == 422


def test_unreachable_model_server_returns_502() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    client = build_client(handler, default_model="test-model")

    response = client.post("/api/chat", json={"messages": [user_message()]})

    assert response.status_code == 502
    assert response.json() == {"detail": "Could not reach the model server."}


def test_timeout_returns_504() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    client = build_client(handler, default_model="test-model")

    response = client.post("/api/chat", json={"messages": [user_message()]})

    assert response.status_code == 504
    assert "too long" in response.json()["detail"]


def test_rejected_credentials_return_502_without_leaking_the_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "invalid api key"})

    client = build_client(
        handler,
        default_model="test-model",
        models_api_key="super-secret-key",
    )

    response = client.post("/api/chat", json={"messages": [user_message()]})

    assert response.status_code == 502
    assert response.json() == {"detail": "The model server rejected the credentials."}
    assert "super-secret-key" not in response.text


def test_upstream_server_error_returns_502_with_status() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "boom"})

    client = build_client(
        handler,
        default_model="test-model",
        models_api_key="super-secret-key",
    )

    response = client.post("/api/chat", json={"messages": [user_message()]})

    assert response.status_code == 502
    assert "HTTP 500" in response.json()["detail"]
    assert "super-secret-key" not in response.text


def test_unexpected_upstream_body_returns_502() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"unexpected": True})

    client = build_client(handler, default_model="test-model")

    response = client.post("/api/chat", json={"messages": [user_message()]})

    assert response.status_code == 502
    assert "unexpected response" in response.json()["detail"]


def test_full_history_is_forwarded_in_order() -> None:
    captured: list[httpx.Request] = []
    client = build_client(completion_handler(captured=captured), default_model="m")
    messages = [
        {"role": "user", "content": "My name is Ana."},
        {"role": "assistant", "content": "Nice to meet you, Ana."},
        {"role": "user", "content": "What is my name?"},
    ]

    response = client.post("/api/chat", json={"messages": messages})

    assert response.status_code == 200
    assert json.loads(captured[0].content)["messages"] == messages


def test_too_many_messages_returns_422() -> None:
    captured: list[httpx.Request] = []
    client = build_client(
        completion_handler(captured=captured),
        default_model="test-model",
        max_messages=2,
    )

    response = client.post(
        "/api/chat",
        json={
            "messages": [
                user_message("one"),
                user_message("two"),
                user_message("three"),
            ]
        },
    )

    assert response.status_code == 422
    assert "Too many messages" in response.json()["detail"]
    assert captured == []


def test_message_over_the_char_limit_returns_422() -> None:
    captured: list[httpx.Request] = []
    client = build_client(
        completion_handler(captured=captured),
        default_model="test-model",
        max_message_chars=5,
    )

    response = client.post(
        "/api/chat", json={"messages": [user_message("123456")]}
    )

    assert response.status_code == 422
    assert "Message too long" in response.json()["detail"]
    assert captured == []


def test_limits_are_inclusive() -> None:
    client = build_client(
        completion_handler(),
        default_model="test-model",
        max_messages=2,
        max_message_chars=5,
    )

    response = client.post(
        "/api/chat",
        json={"messages": [user_message("12345"), user_message("abcde")]},
    )

    assert response.status_code == 200


def test_multimodal_message_is_forwarded() -> None:
    captured: list[httpx.Request] = []
    client = build_client(completion_handler(captured=captured), default_model="m")
    content = [
        {"type": "text", "text": "What is in this image?"},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
    ]

    response = client.post(
        "/api/chat",
        json={"messages": [{"role": "user", "content": content}]},
    )

    assert response.status_code == 200
    assert json.loads(captured[0].content)["messages"][0]["content"] == content


def test_image_parts_do_not_count_toward_the_char_limit() -> None:
    client = build_client(
        completion_handler(),
        default_model="test-model",
        max_message_chars=5,
    )
    image = "data:image/png;base64," + "A" * 5000

    response = client.post(
        "/api/chat",
        json={
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "hello"},
                        {"type": "image_url", "image_url": {"url": image}},
                    ],
                }
            ]
        },
    )

    assert response.status_code == 200


def test_text_in_multimodal_message_respects_the_char_limit() -> None:
    client = build_client(
        completion_handler(),
        default_model="test-model",
        max_message_chars=5,
    )

    response = client.post(
        "/api/chat",
        json={
            "messages": [
                {
                    "role": "user",
                    "content": [{"type": "text", "text": "123456"}],
                }
            ]
        },
    )

    assert response.status_code == 422
    assert "Message too long" in response.json()["detail"]


@pytest.mark.parametrize(
    "content",
    [
        [],
        [{"type": "text", "text": ""}],
        [{"type": "audio", "url": "https://example.test/a.mp3"}],
    ],
)
def test_invalid_multimodal_content_returns_422(
    content: list[dict[str, str]],
) -> None:
    client = build_client(completion_handler(), default_model="test-model")

    response = client.post(
        "/api/chat",
        json={"messages": [{"role": "user", "content": content}]},
    )

    assert response.status_code == 422