"""Minimal synchronous client for OpenAI-compatible embeddings endpoints."""

import logging
from collections.abc import Sequence

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)


class EmbeddingError(Exception):
    """An embeddings failure already mapped to an HTTP status and a message."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class EmbeddingsClient:
    """Embed texts with an OpenAI-compatible ``/embeddings`` endpoint.

    ``transport`` exists so tests can inject ``httpx.MockTransport``.
    """

    def __init__(
        self, settings: Settings, transport: httpx.BaseTransport | None = None
    ) -> None:
        self._settings = settings
        self._transport = transport

    @property
    def _url(self) -> str:
        base = self._settings.embeddings_api_url or self._settings.models_api_url
        return f"{base.rstrip('/')}/embeddings"

    def _headers(self) -> dict[str, str]:
        key = (
            self._settings.embeddings_api_key.get_secret_value()
            or self._settings.models_api_key.get_secret_value()
        )
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        return headers

    def embed(self, model: str, texts: Sequence[str]) -> list[list[float]]:
        """Return one vector per text, in the same order as ``texts``.

        Raises:
            EmbeddingError: with an HTTP status and a user-facing message.
        """
        if not texts:
            return []

        try:
            with httpx.Client(
                timeout=self._settings.request_timeout,
                transport=self._transport,
            ) as client:
                response = client.post(
                    self._url,
                    json={"model": model, "input": list(texts)},
                    headers=self._headers(),
                )
        except httpx.TimeoutException as exc:
            raise EmbeddingError(
                504, "The embeddings server took too long to respond."
            ) from exc
        except httpx.HTTPError as exc:
            raise EmbeddingError(
                502, "Could not reach the embeddings server."
            ) from exc

        if not response.is_success:
            logger.warning("Embeddings server returned HTTP %s", response.status_code)
            if response.status_code in (401, 403):
                raise EmbeddingError(
                    502, "The embeddings server rejected the credentials."
                )
            if response.status_code == 404:
                raise EmbeddingError(
                    502,
                    f"The embedding model '{model}' is not available on the server.",
                )
            raise EmbeddingError(
                502,
                "The embeddings server returned an error "
                f"(HTTP {response.status_code}).",
            )

        try:
            rows = sorted(response.json()["data"], key=lambda row: row["index"])
            vectors = [row["embedding"] for row in rows]
            if not all(
                isinstance(vector, list)
                and vector
                and all(isinstance(value, (int, float)) for value in vector)
                for vector in vectors
            ):
                raise TypeError("vectors must be non-empty lists of numbers")
        except (ValueError, KeyError, TypeError) as exc:
            raise EmbeddingError(
                502, "The embeddings server returned an unexpected response."
            ) from exc

        if len(vectors) != len(texts):
            raise EmbeddingError(
                502, "The embeddings server returned an unexpected response."
            )
        return [[float(value) for value in vector] for vector in vectors]
