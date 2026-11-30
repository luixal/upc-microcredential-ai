from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def build_client(**settings_overrides: object) -> TestClient:
    settings = Settings(_env_file=None, **settings_overrides)
    return TestClient(create_app(settings))


def test_public_config_returns_the_limits() -> None:
    client = build_client(max_messages=7, max_message_chars=123)

    response = client.get("/api/config")

    assert response.status_code == 200
    assert response.json() == {
        "max_messages": 7,
        "max_message_chars": 123,
        "default_model": None,
    }


def test_public_config_returns_the_default_model() -> None:
    client = build_client(default_model="llama3")

    response = client.get("/api/config")

    assert response.status_code == 200
    assert response.json()["default_model"] == "llama3"


def test_public_config_never_exposes_secrets() -> None:
    client = build_client(
        models_api_key="super-secret-key",
        models_api_url="http://internal.example/v1",
        default_model="llama3",
    )

    response = client.get("/api/config")

    assert response.status_code == 200
    assert set(response.json()) == {
        "max_messages",
        "max_message_chars",
        "default_model",
    }
    assert "super-secret-key" not in response.text
    assert "internal.example" not in response.text