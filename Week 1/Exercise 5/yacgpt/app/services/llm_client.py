"""Async client for OpenAI-compatible model servers."""

import json
import logging
from collections.abc import AsyncIterator, Sequence

import httpx

from app.config import Settings
from app.schemas import ChatMessage

logger = logging.getLogger(__name__)

DONE_MARKER = "[DONE]"
UNEXPECTED_RESPONSE = "The model server returned an unexpected response."


class ModelServerError(Exception):
    """A model server failure already mapped to an HTTP status and message."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _upstream_error(status_code: int) -> ModelServerError:
    """Map a non-2xx upstream status to a client-facing error."""
    if status_code in (401, 403):
        return ModelServerError(502, "The model server rejected the credentials.")
    return ModelServerError(
        502, f"The model server returned an error (HTTP {status_code})."
    )


def sse_payload(line: str) -> str | None:
    """Return the data payload of an SSE line, or None for comments and blanks."""
    stripped = line.strip()
    if not stripped or stripped.startswith(":"):
        return None
    if not stripped.startswith("data:"):
        return None
    return stripped.removeprefix("data:").strip() or None


def delta_from_payload(payload: str) -> str | None:
    """Extract the text delta from an upstream chunk payload.

    Returns None when the chunk carries no text (role-only or usage chunks).
    Raises ValueError when the payload is not valid JSON.
    """
    data = json.loads(payload)
    try:
        content = data["choices"][0]["delta"].get("content")
    except (AttributeError, KeyError, IndexError, TypeError):
        return None
    return content if isinstance(content, str) and content else None


class ChatStream:
    """An in-flight streaming completion from the model server.

    The HTTP client and response stay open until ``aclose()`` is called, so the
    router can close the upstream request when the browser disconnects.
    """

    def __init__(
        self, http_client: httpx.AsyncClient, response: httpx.Response
    ) -> None:
        self._http_client = http_client
        self._response = response
        self._closed = False

    async def deltas(self) -> AsyncIterator[str]:
        """Yield text deltas as the model server produces them."""
        try:
            async for line in self._response.aiter_lines():
                payload = sse_payload(line)
                if payload is None:
                    continue
                if payload == DONE_MARKER:
                    return
                try:
                    delta = delta_from_payload(payload)
                except ValueError as exc:
                    raise ModelServerError(502, UNEXPECTED_RESPONSE) from exc
                if delta:
                    yield delta
        except httpx.TimeoutException as exc:
            raise ModelServerError(
                504, "The model server took too long to respond."
            ) from exc
        except httpx.HTTPError as exc:
            raise ModelServerError(
                502, "The connection to the model server was lost."
            ) from exc

    def __aiter__(self) -> AsyncIterator[str]:
        return self.deltas()

    async def aclose(self) -> None:
        """Close the upstream response and HTTP client. Safe to call twice."""
        if self._closed:
            return
        self._closed = True
        await self._response.aclose()
        await self._http_client.aclose()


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

    def _payload(
        self, model: str, messages: Sequence[ChatMessage], *, stream: bool
    ) -> dict[str, object]:
        return {
            "model": model,
            "messages": [message.model_dump() for message in messages],
            "stream": stream,
        }

    def _new_http_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=self._settings.request_timeout,
            transport=self._transport,
        )

    async def chat_completion(
        self, model: str, messages: Sequence[ChatMessage]
    ) -> str:
        """Return the assistant reply for ``messages``.

        Raises:
            ModelServerError: with an HTTP status and a user-facing message.
        """
        try:
            async with self._new_http_client() as client:
                response = await client.post(
                    self._chat_completions_url,
                    json=self._payload(model, messages, stream=False),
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
            raise _upstream_error(response.status_code)

        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ModelServerError(502, UNEXPECTED_RESPONSE) from exc

        if not isinstance(content, str):
            raise ModelServerError(502, UNEXPECTED_RESPONSE)
        return content

    async def open_chat_stream(
        self, model: str, messages: Sequence[ChatMessage]
    ) -> ChatStream:
        """Start a streaming completion and return the open stream.

        The connection is established and the upstream status checked before
        returning, so failures can still be reported as regular JSON errors.

        Raises:
            ModelServerError: if the server is unreachable, times out or rejects
                the request.
        """
        http_client = self._new_http_client()
        request = http_client.build_request(
            "POST",
            self._chat_completions_url,
            json=self._payload(model, messages, stream=True),
            headers=self._headers(),
        )
        try:
            response = await http_client.send(request, stream=True)
        except httpx.TimeoutException as exc:
            await http_client.aclose()
            raise ModelServerError(
                504, "The model server took too long to respond."
            ) from exc
        except httpx.HTTPError as exc:
            await http_client.aclose()
            raise ModelServerError(502, "Could not reach the model server.") from exc

        if not response.is_success:
            logger.warning("Model server returned HTTP %s", response.status_code)
            status_code = response.status_code
            await response.aclose()
            await http_client.aclose()
            raise _upstream_error(status_code)

        return ChatStream(http_client, response)