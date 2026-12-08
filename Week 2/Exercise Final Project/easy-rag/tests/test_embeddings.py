import json
import logging
from collections.abc import Callable

import httpx
import pytest

from app.config import Settings
from app.services.embeddings import EmbeddingError, EmbeddingsClient

BASE_URL = "http://models.test/v1"
Handler = Callable[[httpx.Request], httpx.Response]


def build_client(handler: Handler, **overrides: object) -> EmbeddingsClient:
    settings = Settings(
        _env_file=None, models_api_url=BASE_URL, **overrides
    )
    return EmbeddingsClient(settings, transport=httpx.MockTransport(handler))


def make_handler(
    captured: list[httpx.Request] | None = None,
) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        if captured is not None:
            captured.append(request)
        inputs = json.loads(request.content)["input"]
        rows = [
            {"index": index, "embedding": [float(index), 1.0]}
            for index in range(len(inputs))
        ]
        # Deliberately out of order: the client must sort by index.
        return httpx.Response(200, json={"data": list(reversed(rows))})

    return handler


def test_embeds_and_returns_vectors_in_order() -> None:
    captured: list[httpx.Request] = []
    client = build_client(make_handler(captured))

    vectors = client.embed("nomic-embed-text", ["first", "second"])

    assert vectors == [[0.0, 1.0], [1.0, 1.0]]
    request = captured[0]
    assert str(request.url) == f"{BASE_URL}/embeddings"
    assert request.method == "POST"
    assert "authorization" not in request.headers
    body = json.loads(request.content)
    assert body == {"model": "nomic-embed-text", "input": ["first", "second"]}


def test_no_request_for_empty_texts() -> None:
    captured: list[httpx.Request] = []
    client = build_client(make_handler(captured))

    assert client.embed("nomic-embed-text", []) == []
    assert captured == []


def test_uses_the_chat_key_and_url_by_default() -> None:
    captured: list[httpx.Request] = []
    client = build_client(make_handler(captured), models_api_key="chat-key")

    client.embed("nomic-embed-text", ["text"])

    assert captured[0].headers["authorization"] == "Bearer chat-key"
    assert str(captured[0].url) == f"{BASE_URL}/embeddings"


def test_embeddings_settings_override_chat_settings() -> None:
    captured: list[httpx.Request] = []
    client = build_client(
        make_handler(captured),
        models_api_key="chat-key",
        embeddings_api_url="http://embed.test/v1/",
        embeddings_api_key="embed-key",
    )

    client.embed("other-model", ["text"])

    assert str(captured[0].url) == "http://embed.test/v1/embeddings"
    assert captured[0].headers["authorization"] == "Bearer embed-key"
    assert json.loads(captured[0].content)["model"] == "other-model"


def test_unreachable_server() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    client = build_client(handler)

    with pytest.raises(EmbeddingError) as error:
        client.embed("model", ["text"])

    assert error.value.status_code == 502
    assert error.value.detail == "Could not reach the embeddings server."


def test_timeout() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    client = build_client(handler)

    with pytest.raises(EmbeddingError) as error:
        client.embed("model", ["text"])

    assert error.value.status_code == 504


def test_rejected_credentials_do_not_leak_the_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "bad key"})

    client = build_client(handler, embeddings_api_key="super-secret")

    with pytest.raises(EmbeddingError) as error:
        client.embed("model", ["text"])

    assert error.value.status_code == 502
    assert error.value.detail == "The embeddings server rejected the credentials."
    assert "super-secret" not in str(error.value)


def test_missing_model_has_a_clear_message() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": "model not found"})

    client = build_client(handler)

    with pytest.raises(EmbeddingError) as error:
        client.embed("ghost-embed", ["text"])

    assert error.value.status_code == 502
    assert "ghost-embed" in error.value.detail
    assert "not available" in error.value.detail


def test_upstream_error_includes_the_status() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "boom"})

    client = build_client(handler)

    with pytest.raises(EmbeddingError) as error:
        client.embed("model", ["text"])

    assert error.value.status_code == 502
    assert "HTTP 500" in error.value.detail


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"data": []},
        {"data": [{"index": 0}]},
        {"data": [{"index": 0, "embedding": []}]},
        {"data": [{"index": 0, "embedding": ["a", "b"]}]},
        {"data": "nope"},
    ],
)
def test_unexpected_payloads_are_rejected(payload: dict[str, object]) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    client = build_client(handler)

    with pytest.raises(EmbeddingError) as error:
        client.embed("model", ["text"])

    assert error.value.status_code == 502
    assert error.value.detail == (
        "The embeddings server returned an unexpected response."
    )


def test_vector_count_must_match_the_texts() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [1.0]}]})

    client = build_client(handler)

    with pytest.raises(EmbeddingError) as error:
        client.embed("model", ["one", "two"])

    assert error.value.status_code == 502


def test_key_is_not_logged(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "boom"})

    client = build_client(handler, embeddings_api_key="super-secret")
    with pytest.raises(EmbeddingError):
        client.embed("model", ["text"])

    assert "super-secret" not in caplog.text
