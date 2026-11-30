import json
import logging
from collections.abc import Callable

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.routers.chat import get_llm_client
from app.services.llm_client import (
    LLMClient,
    Usage,
    delta_from_payload,
    sse_payload,
    usage_from_data,
)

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


def user_message(text: str = "Hello") -> dict[str, str]:
    return {"role": "user", "content": text}


def sse_chunk(content: str) -> bytes:
    payload = {"choices": [{"delta": {"content": content}}]}
    return f"data: {json.dumps(payload)}\n\n".encode()


def stream_handler(
    chunks: list[bytes],
    captured: list[httpx.Request] | None = None,
) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        if captured is not None:
            captured.append(request)
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=b"".join(chunks),
        )

    return handler


def parse_events(body: str) -> list[dict[str, object]]:
    events = []
    for line in body.splitlines():
        if line.startswith("data:"):
            events.append(json.loads(line.removeprefix("data:").strip()))
    return events


def test_stream_forwards_deltas_and_done() -> None:
    chunks = [
        sse_chunk("Hel"),
        b'data: {"choices":[{"delta":{"cont',
        b'ent":"lo"}}]}\n\n',
        b": keep-alive\n\n",
        b'data: {"choices":[{"delta":{"content":""}}]}\n\n',
        b"data: [DONE]\n\n",
        sse_chunk("ignored"),
    ]
    client = build_client(stream_handler(chunks), default_model="test-model")

    response = client.post("/api/chat/stream", json={"messages": [user_message()]})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["x-accel-buffering"] == "no"
    assert parse_events(response.text) == [
        {"type": "delta", "content": "Hel"},
        {"type": "delta", "content": "lo"},
        {"type": "done"},
    ]
    assert "[DONE]" not in response.text
    assert "keep-alive" not in response.text


def test_stream_uses_default_model_and_requests_streaming() -> None:
    captured: list[httpx.Request] = []
    client = build_client(
        stream_handler([b"data: [DONE]\n\n"], captured),
        default_model="default-model",
    )

    client.post("/api/chat/stream", json={"messages": [user_message()]})

    body = json.loads(captured[0].content)
    assert body["model"] == "default-model"
    assert body["stream"] is True
    assert body["stream_options"] == {"include_usage": True}


@pytest.mark.parametrize(
    ("status", "detail"),
    [
        (401, "rejected the credentials"),
        (403, "rejected the credentials"),
        (500, "HTTP 500"),
    ],
)
def test_upstream_errors_before_streaming_are_json(status: int, detail: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"error": "nope"})

    client = build_client(
        handler,
        default_model="test-model",
        models_api_key="super-secret-key",
    )

    response = client.post("/api/chat/stream", json={"messages": [user_message()]})

    assert response.status_code == 502
    assert detail in response.json()["detail"]
    assert response.headers["content-type"].startswith("application/json")
    assert "super-secret-key" not in response.text


def test_unreachable_server_before_streaming_returns_502() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    client = build_client(handler, default_model="test-model")

    response = client.post("/api/chat/stream", json={"messages": [user_message()]})

    assert response.status_code == 502
    assert response.json() == {"detail": "Could not reach the model server."}


def test_stream_invalid_body_returns_422() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("the model server must not be called")

    client = build_client(handler, default_model="test-model")

    response = client.post("/api/chat/stream", json={"messages": []})

    assert response.status_code == 422


def test_stream_missing_model_returns_400() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("the model server must not be called")

    client = build_client(handler)

    response = client.post("/api/chat/stream", json={"messages": [user_message()]})

    assert response.status_code == 400
    assert "DEFAULT_MODEL" in response.json()["detail"]


class FailingStream(httpx.AsyncByteStream):
    """A stream that yields some chunks and then fails."""

    def __init__(self, chunks: list[bytes], error: Exception) -> None:
        self._chunks = chunks
        self._error = error

    async def __aiter__(self):  # type: ignore[override]
        for chunk in self._chunks:
            yield chunk
        raise self._error


def test_midstream_failure_emits_error_event() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            stream=FailingStream(
                [sse_chunk("Par")],
                httpx.ReadError("connection lost", request=request),
            ),
        )

    client = build_client(handler, default_model="test-model")

    response = client.post("/api/chat/stream", json={"messages": [user_message()]})

    assert response.status_code == 200
    events = parse_events(response.text)
    assert events[0] == {"type": "delta", "content": "Par"}
    assert events[-1]["type"] == "error"
    assert "lost" in str(events[-1]["detail"])
    assert all(event["type"] != "done" for event in events)


def test_api_key_never_appears_in_events_or_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "invalid api key"})

    client = build_client(
        handler,
        default_model="test-model",
        models_api_key="super-secret-key",
    )

    response = client.post("/api/chat/stream", json={"messages": [user_message()]})

    assert "super-secret-key" not in response.text
    assert "super-secret-key" not in caplog.text


def test_sse_payload_ignores_noise() -> None:
    assert sse_payload("") is None
    assert sse_payload(": ping") is None
    assert sse_payload("event: message") is None
    assert sse_payload("data: hello") == "hello"
    assert sse_payload("data:[DONE]") == "[DONE]"


def test_delta_from_payload() -> None:
    assert delta_from_payload('{"choices":[{"delta":{"content":"hi"}}]}') == "hi"
    assert delta_from_payload('{"choices":[{"delta":{"role":"assistant"}}]}') is None
    assert delta_from_payload('{"choices":[{"delta":{"content":""}}]}') is None
    assert delta_from_payload('{"choices":[]}') is None
    with pytest.raises(ValueError):
        delta_from_payload("not json")


def test_stream_forwards_the_full_history_in_order() -> None:
    captured: list[httpx.Request] = []
    client = build_client(
        stream_handler([b"data: [DONE]\n\n"], captured),
        default_model="test-model",
    )
    messages = [
        {"role": "user", "content": "My name is Ana."},
        {"role": "assistant", "content": "Nice to meet you, Ana."},
        {"role": "user", "content": "What is my name?"},
    ]

    response = client.post("/api/chat/stream", json={"messages": messages})

    assert response.status_code == 200
    assert json.loads(captured[0].content)["messages"] == messages


def test_stream_too_many_messages_returns_422() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("the model server must not be called")

    client = build_client(handler, default_model="test-model", max_messages=1)

    response = client.post(
        "/api/chat/stream",
        json={"messages": [user_message("one"), user_message("two")]},
    )

    assert response.status_code == 422
    assert "Too many messages" in response.json()["detail"]


def test_stream_reports_usage_before_done() -> None:
    chunks = [
        sse_chunk("Hi"),
        b'data: {"choices":[],"usage":{"prompt_tokens":7,'
        b'"completion_tokens":2}}\n\n',
        b"data: [DONE]\n\n",
    ]
    client = build_client(stream_handler(chunks), default_model="test-model")

    response = client.post("/api/chat/stream", json={"messages": [user_message()]})

    assert response.status_code == 200
    assert parse_events(response.text) == [
        {"type": "delta", "content": "Hi"},
        {"type": "usage", "prompt_tokens": 7, "completion_tokens": 2},
        {"type": "done"},
    ]


def test_stream_retries_without_stream_options_on_400() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        if "stream_options" in json.loads(request.content):
            return httpx.Response(400, json={"error": "unknown field"})
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=b"data: [DONE]\n\n",
        )

    client = build_client(handler, default_model="test-model")

    response = client.post("/api/chat/stream", json={"messages": [user_message()]})

    assert response.status_code == 200
    assert len(captured) == 2
    assert "stream_options" in json.loads(captured[0].content)
    assert "stream_options" not in json.loads(captured[1].content)
    assert parse_events(response.text) == [{"type": "done"}]


def test_stream_400_on_both_attempts_returns_502() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": "bad request"})

    client = build_client(handler, default_model="test-model")

    response = client.post("/api/chat/stream", json={"messages": [user_message()]})

    assert response.status_code == 502
    assert "HTTP 400" in response.json()["detail"]


def test_usage_from_data() -> None:
    assert usage_from_data(
        {"usage": {"prompt_tokens": 3, "completion_tokens": 4}}
    ) == Usage(prompt_tokens=3, completion_tokens=4)
    assert usage_from_data({"usage": {"prompt_tokens": "3"}}) is None
    assert usage_from_data({"choices": []}) is None
    assert usage_from_data({"usage": {"prompt_tokens": -1, "completion_tokens": 2}}) is None
    assert usage_from_data("not a dict") is None