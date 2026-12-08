"""Shared test setup.

The vendored ``collections_manager`` library calls ``load_dotenv()`` when it is
imported, which happens during test collection. That would leak a developer's
``.env`` into ``os.environ`` and make tests depend on local configuration, so
every app setting is removed before each test. ``Settings(_env_file=None)``
already ignores the file itself; this keeps environment variables out too.
"""

import pytest

APP_ENV_VARS = (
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
    "MAX_DOCUMENT_CHARS",
    "MAX_UPLOAD_MB",
    "MAX_CHUNKS_PER_DOCUMENT",
    "DATA_DIR",
    "HOST",
    "PORT",
    "LOG_LEVEL",
)


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in APP_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
