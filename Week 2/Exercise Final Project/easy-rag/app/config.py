"""Application settings.

This is the only module allowed to read the environment (NFR-1). Every setting
is documented in ``.env.example`` and in ``docs/requirements.md``.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LogLevel = Literal["debug", "info", "warning", "error", "critical"]


class Settings(BaseSettings):
    """Runtime configuration, loaded from environment variables and ``.env``."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Model server (unused until stage 02).
    models_api_url: str = "http://localhost:11434/v1"
    models_api_key: SecretStr = SecretStr("")
    default_model: str | None = None
    request_timeout: float = Field(default=120.0, gt=0)

    # Embeddings for retrieval (an OpenAI-compatible /embeddings endpoint).
    # An empty URL or key falls back to the chat model server settings.
    embed_model: str = "nomic-embed-text"
    embeddings_api_url: str = ""
    embeddings_api_key: SecretStr = SecretStr("")

    # Request limits.
    max_messages: int = Field(default=50, ge=1)
    max_message_chars: int = Field(default=8000, ge=1)

    # Persistent data (SQLite database with the agents).
    data_dir: Path = Path("./data")
    max_document_chars: int = Field(default=50000, ge=1)

    # HTTP server.
    host: str = "0.0.0.0"
    port: int = Field(default=8000, ge=1, le=65535)

    # Logging.
    log_level: LogLevel = "info"

    @field_validator("default_model", mode="before")
    @classmethod
    def _empty_model_is_none(cls, value: object) -> object:
        """Treat an empty ``DEFAULT_MODEL`` as "no model selected"."""
        return value or None

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalize_log_level(cls, value: object) -> object:
        return value.lower() if isinstance(value, str) else value


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings instance, built once on first use."""
    return Settings()