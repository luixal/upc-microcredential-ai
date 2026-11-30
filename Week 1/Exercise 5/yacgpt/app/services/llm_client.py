"""Async client for OpenAI-compatible model servers."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass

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


@dataclass(frozen=True)
class Usage:
    """Token usage reported by the model server for one request."""

    prompt_tokens: int
    completion_tokens: int


@dataclass(frozen=True)
class ModelInfo:
    """A model exposed by the server and its best-effort capabilities."""

    id: str
    running: bool = False
    supports_images: bool | None = None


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


def delta_from_data(data: object) -> str | None:
    """Extract the text delta from a decoded upstream chunk.

    Returns None when the chunk carries no text (role-only, usage-only or
    malformed chunks).
    """
    try:
        content = data["choices"][0]["delta"].get("content")  # type: ignore[index]
    except (AttributeError, KeyError, IndexError, TypeError):
        return None
    return content if isinstance(content, str) and content else None


def usage_from_data(data: object) -> Usage | None:
    """Extract token usage from a decoded upstream chunk, when present."""
    if not isinstance(data, dict):
        return None
    usage = data.get("usage")
    if not isinstance(usage, dict):
        return None
    prompt_tokens = usage.get("prompt_tokens")
    completion_tokens = usage.get("completion_tokens")
    if not isinstance(prompt_tokens, int) or not isinstance(completion_tokens, int):
        return None
    if prompt_tokens < 0 or completion_tokens < 0:
        return None
    return Usage(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
    )


def delta_from_payload(payload: str) -> str | None:
    """Extract the text delta from an upstream chunk payload.

    Returns None when the chunk carries no text. Raises ValueError when the
    payload is not valid JSON.
    """
    return delta_from_data(json.loads(payload))


class ChatStream:
    """An in-flight streaming completion from the model server.

    The HTTP client and response stay open until ``aclose()`` is called, so the
    router can close the upstream request when the browser disconnects.
    ``usage`` is filled in when the server reports token counts.
    """

    def __init__(
        self, http_client: httpx.AsyncClient, response: httpx.Response
    ) -> None:
        self._http_client = http_client
        self._response = response
        self._closed = False
        self.usage: Usage | None = None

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
                    data = json.loads(payload)
                except ValueError as exc:
                    raise ModelServerError(502, UNEXPECTED_RESPONSE) from exc
                usage = usage_from_data(data)
                if usage is not None:
                    self.usage = usage
                delta = delta_from_data(data)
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

    @property
    def _models_url(self) -> str:
        return f"{self._settings.models_api_url.rstrip('/')}/models"

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        api_key = self._settings.models_api_key.get_secret_value()
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        return headers

    def _payload(
        self,
        model: str,
        messages: Sequence[ChatMessage],
        *,
        stream: bool,
        include_usage: bool = True,
    ) -> dict[str, object]:
        payload: dict[str, object] = {
            "model": model,
            "messages": [message.model_dump() for message in messages],
            "stream": stream,
        }
        if stream and include_usage:
            payload["stream_options"] = {"include_usage": True}
        return payload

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

    async def list_models(self) -> list[ModelInfo]:
        """Return the models exposed by the server (FR-5).

        Raises:
            ModelServerError: if the server is unreachable or returns an error.
        """
        try:
            async with self._new_http_client() as client:
                response = await client.get(
                    self._models_url, headers=self._headers()
                )
        except httpx.TimeoutException as exc:
            raise ModelServerError(
                504, "The model server took too long to respond."
            ) from exc
        except httpx.HTTPError as exc:
            raise ModelServerError(502, "Could not reach the model server.") from exc

        if not response.is_success:
            logger.warning("Model server returned HTTP %s", response.status_code)
            raise _upstream_error(response.status_code)

        try:
            entries = response.json()["data"]
            if not isinstance(entries, list):
                raise TypeError("models data must be a list")
            models = [
                ModelInfo(id=entry["id"])
                for entry in entries
                if isinstance(entry, dict)
                and isinstance(entry.get("id"), str)
                and entry["id"]
            ]
        except (ValueError, KeyError, TypeError) as exc:
            raise ModelServerError(502, UNEXPECTED_RESPONSE) from exc

        running = await self._running_model_ids()
        image_support = await asyncio.gather(
            *(self._supports_images(model.id) for model in models)
        )
        return [
            ModelInfo(
                id=model.id,
                running=model.id in running,
                supports_images=image_support[index],
            )
            for index, model in enumerate(models)
        ]

    async def _supports_images(self, model_id: str) -> bool | None:
        """Best-effort vision support, using Ollama's ``/api/show``.

        Returns None when the server does not expose capabilities (or the
        lookup fails), so the UI can leave the feature enabled and let the
        model server reject unsupported requests.
        """
        base = self._settings.models_api_url.rstrip("/")
        if not base.endswith("/v1"):
            return None

        url = f"{base[: -len('/v1')]}/api/show"
        try:
            async with self._new_http_client() as client:
                response = await client.post(
                    url,
                    json={"model": model_id},
                    timeout=min(self._settings.request_timeout, 2.0),
                )
                if not response.is_success:
                    return None
                capabilities = response.json().get("capabilities")
        except (httpx.HTTPError, ValueError, AttributeError, TypeError):
            return None

        if not isinstance(capabilities, list):
            return None
        return "vision" in capabilities

    async def _running_model_ids(self) -> set[str]:
        """Best-effort detection of models loaded in memory.

        Ollama exposes them at ``/api/ps``; other OpenAI-compatible servers may
        not have that endpoint, so any failure simply means "nothing running".
        """
        base = self._settings.models_api_url.rstrip("/")
        if not base.endswith("/v1"):
            return set()

        url = f"{base[: -len('/v1')]}/api/ps"
        try:
            async with self._new_http_client() as client:
                response = await client.get(
                    url,
                    timeout=min(self._settings.request_timeout, 2.0),
                )
                if not response.is_success:
                    return set()
                entries = response.json()["models"]
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return set()

        if not isinstance(entries, list):
            return set()

        running: set[str] = set()
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            for key in ("name", "model"):
                value = entry.get(key)
                if isinstance(value, str) and value:
                    running.add(value)
        return running

    async def open_chat_stream(
        self, model: str, messages: Sequence[ChatMessage]
    ) -> ChatStream:
        """Start a streaming completion and return the open stream.

        The connection is established and the upstream status checked before
        returning, so failures can still be reported as regular JSON errors.
        Token usage is requested with ``stream_options``; if the server rejects
        that parameter (HTTP 400) the request is retried once without it and the
        UI falls back to estimated counts.

        Raises:
            ModelServerError: if the server is unreachable, times out or rejects
                the request.
        """
        stream, status_code = await self._open_stream(
            model, messages, include_usage=True
        )
        if stream is not None:
            return stream

        if status_code == 400:
            logger.info(
                "Model server rejected stream_options; retrying without usage data"
            )
            stream, status_code = await self._open_stream(
                model, messages, include_usage=False
            )
            if stream is not None:
                return stream

        raise _upstream_error(status_code or 502)

    async def _open_stream(
        self,
        model: str,
        messages: Sequence[ChatMessage],
        *,
        include_usage: bool,
    ) -> tuple[ChatStream | None, int | None]:
        """Open an upstream stream, returning ``(stream, None)`` or ``(None, status)``."""
        http_client = self._new_http_client()
        request = http_client.build_request(
            "POST",
            self._chat_completions_url,
            json=self._payload(
                model,
                messages,
                stream=True,
                include_usage=include_usage,
            ),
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
            return None, status_code

        return ChatStream(http_client, response), response.status_code