from pathlib import Path

import pytest

from pydantic import ValidationError

from app.config import Settings, get_settings

ENV_VARS = (
    "MODELS_API_URL",
    "MODELS_API_KEY",
    "DEFAULT_MODEL",
    "REQUEST_TIMEOUT",
    "EMBED_MODEL",
    "EMBEDDINGS_API_URL",
    "EMBEDDINGS_API_KEY",
    "CHUNK_STRATEGY",
    "CHUNK_SIZE",
    "CHUNK_OVERLAP",
    "CHUNK_HEADING_LEVEL",
    "RETRIEVAL_TOP_K",
    "RETRIEVAL_THRESHOLD",
    "MAX_MESSAGES",
    "MAX_MESSAGE_CHARS",
    "DATA_DIR",
    "MAX_DOCUMENT_CHARS",
    "MAX_UPLOAD_MB",
    "MAX_CHUNKS_PER_DOCUMENT",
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
    assert settings.chunk_strategy == "chars"
    assert settings.chunk_size == 800
    assert settings.chunk_overlap == 100
    assert settings.chunk_heading_level == 2
    assert settings.retrieval_top_k == 4
    assert settings.retrieval_threshold == 0.55
    assert settings.max_messages == 50
    assert settings.max_message_chars == 8000
    assert settings.data_dir == Path("./data")
    assert settings.max_document_chars == 50000
    assert settings.max_upload_mb == 20
    assert settings.max_chunks_per_document == 500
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
    monkeypatch.setenv("CHUNK_STRATEGY", "sections")
    monkeypatch.setenv("CHUNK_SIZE", "1200")
    monkeypatch.setenv("CHUNK_OVERLAP", "200")
    monkeypatch.setenv("CHUNK_HEADING_LEVEL", "3")
    monkeypatch.setenv("RETRIEVAL_TOP_K", "7")
    monkeypatch.setenv("RETRIEVAL_THRESHOLD", "0.3")
    monkeypatch.setenv("MAX_MESSAGES", "3")
    monkeypatch.setenv("MAX_MESSAGE_CHARS", "120")
    monkeypatch.setenv("DATA_DIR", "/srv/easy-rag")
    monkeypatch.setenv("MAX_DOCUMENT_CHARS", "1234")
    monkeypatch.setenv("MAX_UPLOAD_MB", "5")
    monkeypatch.setenv("MAX_CHUNKS_PER_DOCUMENT", "42")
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
    assert settings.chunk_strategy == "sections"
    assert settings.chunk_size == 1200
    assert settings.chunk_overlap == 200
    assert settings.chunk_heading_level == 3
    assert settings.retrieval_top_k == 7
    assert settings.retrieval_threshold == 0.3
    assert settings.max_messages == 3
    assert settings.max_message_chars == 120
    assert settings.data_dir == Path("/srv/easy-rag")
    assert settings.max_document_chars == 1234
    assert settings.max_upload_mb == 5
    assert settings.max_chunks_per_document == 42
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

@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("CHUNK_STRATEGY", "words"),
        ("CHUNK_SIZE", "50"),
        ("CHUNK_OVERLAP", "-1"),
        ("CHUNK_OVERLAP", "800"),
        ("CHUNK_HEADING_LEVEL", "0"),
        ("CHUNK_HEADING_LEVEL", "7"),
        ("RETRIEVAL_TOP_K", "0"),
        ("RETRIEVAL_TOP_K", "21"),
        ("RETRIEVAL_THRESHOLD", "-0.1"),
        ("RETRIEVAL_THRESHOLD", "1.1"),
        ("MAX_UPLOAD_MB", "0"),
        ("MAX_CHUNKS_PER_DOCUMENT", "0"),
    ],
)
def test_invalid_rag_settings_are_rejected(
    clean_env: None, monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_overlap_must_be_smaller_than_size(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CHUNK_SIZE", "500")
    monkeypatch.setenv("CHUNK_OVERLAP", "500")

    with pytest.raises(ValidationError, match="CHUNK_OVERLAP"):
        Settings(_env_file=None)
