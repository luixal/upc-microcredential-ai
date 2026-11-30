"""Async client for OpenAI-compatible model servers."""

import logging
from collections.abc import Sequence

import httpx

from app.config import Settings
from app.schemas import ChatMessage

logger = logging.getLogger(__name__)


class ModelServerError(Exception):
    """A model server failure already mapped to an HTTP status and message."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class LLMClient:
    """Thin wrapper around the model server's chat completions endpoint.

    ``transport`` exists so tests can inject ``httpx.MockTransport`` instead of
    talking to a real server.
    """

    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._transport = transport

    @property
    def _chat_completions_url(self) -> str:
        return f"{self._settings.models_api_url.rstrip('/')}/chat/completions"

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        api_key = self._settings.models_api_key.get_secret_value()
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        return headers

    async def chat_completion(
        self, model: str, messages: Sequence[ChatMessage]
    ) -> str:
        """Return the assistant reply for ``messages``.

        Raises:
            ModelServerError: with an HTTP status and a user-facing message.
        """
        payload = {
            "model": model,
            "messages": [message.model_dump() for message in messages],
            "stream": False,
        }

        try:
            async with httpx.AsyncClient(
                timeout=self._settings.request_timeout,
                transport=self._transport,
            ) as client:
                response = await client.post(
                    self._chat_completions_url,
                    json=payload,
                    headers=self._headers(),
                )
        except httpx.TimeoutException as exc:
            raise ModelServerError(
                504, "The model server took too long to respond."
            ) from exc
        except httpx.HTTPError as exc:
            raise ModelServerError(502, "Could not reach the model server.") from exc

        if not response.is_success:
            # Never log headers or bodies: they may contain credentials or data.
            logger.warning("Model server returned HTTP %s", response.status_code)
            if response.status_code in (401, 403):
                raise ModelServerError(
                    502, "The model server rejected the credentials."
                )
            raise ModelServerError(
                502,
                f"The model server returned an error (HTTP {response.status_code}).",
            )

        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ModelServerError(
                502, "The model server returned an unexpected response."
            ) from exc

        if not isinstance(content, str):
            raise ModelServerError(
                502, "The model server returned an unexpected response."
            )
        return content