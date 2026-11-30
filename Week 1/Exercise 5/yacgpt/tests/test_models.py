from collections.abc import Callable
import json

import httpx
from fastapi.testclient import TestClient

from app.config import Settings
from app.dependencies import get_llm_client
from app.main import create_app
from app.services.llm_client import LLMClient

BASE_URL = "http://models.test/v1"
Handler = Callable[[httpx.Request], httpx.Response]


def build_client(handler: Handler, **settings_overrides: object) -> TestClient:
    base_url = settings_overrides.pop("models_api_url", BASE_URL)
    settings = Settings(
        _env_file=None, models_api_url=base_url, **settings_overrides
    )
    app = create_app(settings)
    app.dependency_overrides[get_llm_client] = lambda: LLMClient(
        settings, transport=httpx.MockTransport(handler)
    )
    return TestClient(app)


def catalogue_handler(
    models: list[dict[str, str]],
    running: list[dict[str, str]] | None = None,
    capabilities: dict[str, list[str]] | None = None,
    captured: list[httpx.Request] | None = None,
) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        if captured is not None:
            captured.append(request)
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"object": "list", "data": models})
        if request.url.path == "/api/ps":
            if running is None:
                return httpx.Response(404, json={"error": "not found"})
            return httpx.Response(200, json={"models": running})
        if request.url.path == "/api/show":
            if capabilities is None:
                return httpx.Response(404, json={"error": "not found"})
            model = json.loads(request.content).get("model")
            caps = capabilities.get(model)
            if caps is None:
                return httpx.Response(404, json={"error": "unknown model"})
            return httpx.Response(200, json={"capabilities": caps})
        return httpx.Response(404, json={"error": "not found"})

    return handler


def test_lists_models_with_running_flags() -> None:
    captured: list[httpx.Request] = []
    client = build_client(
        catalogue_handler(
            [{"id": "llama3"}, {"id": "qwen2"}],
            running=[{"name": "llama3", "model": "llama3"}],
            capabilities={
                "llama3": ["completion", "vision"],
                "qwen2": ["completion"],
            },
            captured=captured,
        ),
        models_api_key="secret-key",
    )

    response = client.get("/api/models")

    assert response.status_code == 200
    assert response.json() == {
        "models": [
            {"id": "llama3", "running": True, "supports_images": True},
            {"id": "qwen2", "running": False, "supports_images": False},
        ]
    }
    paths = [request.url.path for request in captured]
    assert paths[:2] == ["/v1/models", "/api/ps"]
    assert paths.count("/api/show") == 2
    assert captured[0].headers["authorization"] == "Bearer secret-key"
    assert all("authorization" not in request.headers for request in captured[1:])


def test_running_detection_is_best_effort() -> None:
    client = build_client(
        catalogue_handler([{"id": "llama3"}], running=None),
    )

    response = client.get("/api/models")

    assert response.status_code == 200
    assert response.json() == {
        "models": [{"id": "llama3", "running": False, "supports_images": None}]
    }


def test_running_endpoint_is_not_called_for_non_v1_bases() -> None:
    captured: list[httpx.Request] = []
    client = build_client(
        catalogue_handler([{"id": "llama3"}], captured=captured),
        models_api_url="http://models.test/api",
    )

    response = client.get("/api/models")

    assert response.status_code == 200
    assert response.json() == {
        "models": [{"id": "llama3", "running": False, "supports_images": None}]
    }
    assert [request.url.path for request in captured] == ["/api/models"]


def test_skips_entries_without_an_id() -> None:
    client = build_client(
        catalogue_handler(
            [{"id": "llama3"}, {"foo": "bar"}, {"id": ""}]  # type: ignore[list-item]
        ),
    )

    response = client.get("/api/models")

    assert response.status_code == 200
    assert response.json() == {
        "models": [{"id": "llama3", "running": False, "supports_images": None}]
    }


def test_models_upstream_error_returns_502() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "bad key"})

    client = build_client(handler, models_api_key="super-secret-key")

    response = client.get("/api/models")

    assert response.status_code == 502
    assert response.json() == {"detail": "The model server rejected the credentials."}
    assert "super-secret-key" not in response.text


def test_models_unreachable_returns_502() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    client = build_client(handler)

    response = client.get("/api/models")

    assert response.status_code == 502
    assert response.json() == {"detail": "Could not reach the model server."}


def test_models_invalid_payload_returns_502() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": "not-a-list"})

    client = build_client(handler)

    response = client.get("/api/models")

    assert response.status_code == 502
    assert "unexpected response" in response.json()["detail"]


def test_image_support_is_best_effort() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "llama3"}]})
        return httpx.Response(500, json={"error": "boom"})

    client = build_client(handler)

    response = client.get("/api/models")

    assert response.status_code == 200
    assert response.json()["models"][0]["supports_images"] is None