from pathlib import Path

import pytest

from app.config import Settings, get_settings

ENV_VARS = (
    "MODELS_API_URL",
    "MODELS_API_KEY",
    "DEFAULT_MODEL",
    "REQUEST_TIMEOUT",
    "EMBED_MODEL",
    "EMBEDDINGS_API_URL",
    "EMBEDDINGS_API_KEY",
    "MAX_MESSAGES",
    "MAX_MESSAGE_CHARS",
    "DATA_DIR",
    "MAX_DOCUMENT_CHARS",
    "HOST",
    "PORT",
    "LOG_LEVEL",
)


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Drop every setting from the environment so tests stay hermetic."""
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)


def test_defaults() -> None:
    settings = Settings(_env_file=None)

    assert settings.models_api_url == "http://localhost:11434/v1"
    assert settings.models_api_key.get_secret_value() == ""
    assert settings.default_model is None
    assert settings.request_timeout == 120.0
    assert settings.embed_model == "nomic-embed-text"
    assert settings.embeddings_api_url == ""
    assert settings.embeddings_api_key.get_secret_value() == ""
    assert settings.max_messages == 50
    assert settings.max_message_chars == 8000
    assert settings.data_dir == Path("./data")
    assert settings.max_document_chars == 50000
    assert settings.host == "0.0.0.0"
    assert settings.port == 8000
    assert settings.log_level == "info"


def test_values_are_overridden_by_environment(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MODELS_API_URL", "http://models:8080/v1")
    monkeypatch.setenv("MODELS_API_KEY", "secret-key")
    monkeypatch.setenv("DEFAULT_MODEL", "llama3")
    monkeypatch.setenv("REQUEST_TIMEOUT", "5.5")
    monkeypatch.setenv("EMBED_MODEL", "other-embed")
    monkeypatch.setenv("EMBEDDINGS_API_URL", "http://embed:8080/v1")
    monkeypatch.setenv("EMBEDDINGS_API_KEY", "embed-key")
    monkeypatch.setenv("MAX_MESSAGES", "3")
    monkeypatch.setenv("MAX_MESSAGE_CHARS", "120")
    monkeypatch.setenv("DATA_DIR", "/srv/easy-rag")
    monkeypatch.setenv("MAX_DOCUMENT_CHARS", "1234")
    monkeypatch.setenv("HOST", "127.0.0.1")
    monkeypatch.setenv("PORT", "9000")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")

    settings = Settings(_env_file=None)

    assert settings.models_api_url == "http://models:8080/v1"
    assert settings.models_api_key.get_secret_value() == "secret-key"
    assert settings.default_model == "llama3"
    assert settings.request_timeout == 5.5
    assert settings.embed_model == "other-embed"
    assert settings.embeddings_api_url == "http://embed:8080/v1"
    assert settings.embeddings_api_key.get_secret_value() == "embed-key"
    assert settings.max_messages == 3
    assert settings.max_message_chars == 120
    assert settings.data_dir == Path("/srv/easy-rag")
    assert settings.max_document_chars == 1234
    assert settings.host == "127.0.0.1"
    assert settings.port == 9000
    assert settings.log_level == "debug"


def test_empty_default_model_is_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEFAULT_MODEL", "")

    assert Settings(_env_file=None).default_model is None


def test_api_key_is_not_exposed_in_repr() -> None:
    settings = Settings(_env_file=None, models_api_key="super-secret")

    assert "super-secret" not in repr(settings)


def test_get_settings_is_cached() -> None:
    get_settings.cache_clear()

    assert get_settings() is get_settings()