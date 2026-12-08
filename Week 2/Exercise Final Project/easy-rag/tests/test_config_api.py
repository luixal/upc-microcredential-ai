from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.prompts import CONTEXT_PLACEHOLDER, USER_INPUT_PLACEHOLDER
from app.services.conversion import SUPPORTED_EXTENSIONS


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
        "default_prompt_template": response.json()["default_prompt_template"],
        "max_document_chars": 50000,
        "max_upload_mb": 20,
        "allowed_extensions": list(SUPPORTED_EXTENSIONS),
        "chunking_defaults": {
            "strategy": "chars",
            "size": 800,
            "overlap": 100,
            "heading_level": 2,
        },
        "retrieval_defaults": {"top_k": 4, "threshold": 0.55},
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
        embeddings_api_key="embed-secret",
        default_model="llama3",
    )

    response = client.get("/api/config")

    assert response.status_code == 200
    assert set(response.json()) == {
        "max_messages",
        "max_message_chars",
        "default_model",
        "default_prompt_template",
        "max_document_chars",
        "max_upload_mb",
        "allowed_extensions",
        "chunking_defaults",
        "retrieval_defaults",
    }
    assert "super-secret-key" not in response.text
    assert "embed-secret" not in response.text
    assert "internal.example" not in response.text


def test_public_config_returns_the_default_prompt_template() -> None:
    client = build_client()

    template = client.get("/api/config").json()["default_prompt_template"]

    assert CONTEXT_PLACEHOLDER in template
    assert USER_INPUT_PLACEHOLDER in template
    assert "do not know" in template


def test_public_config_returns_the_rag_defaults() -> None:
    client = build_client(
        chunk_strategy="sections",
        chunk_size=1200,
        chunk_overlap=200,
        chunk_heading_level=3,
        retrieval_top_k=7,
        retrieval_threshold=0.3,
    )

    config = client.get("/api/config").json()

    assert config["chunking_defaults"] == {
        "strategy": "sections",
        "size": 1200,
        "overlap": 200,
        "heading_level": 3,
    }
    assert config["retrieval_defaults"] == {"top_k": 7, "threshold": 0.3}


def test_public_config_returns_the_upload_limits() -> None:
    client = build_client(max_upload_mb=3)

    config = client.get("/api/config").json()

    assert config["max_upload_mb"] == 3
    assert ".pdf" in config["allowed_extensions"]
    assert ".md" in config["allowed_extensions"]
