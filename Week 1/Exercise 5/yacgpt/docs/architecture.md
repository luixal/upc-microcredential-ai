# YACGPT - Architecture

## Overview

YACGPT is a single FastAPI service that serves a static vanilla-JS frontend and
an HTTP API. The API is the only component that talks to an OpenAI-compatible
model server; the browser never sees the model server URL or its API key.

Stage 02 adds the first end-to-end chat: the UI posts the latest user message to
`POST /api/chat`, the API forwards it to the model server and returns the full
assistant reply in one piece (no streaming yet).

## Structure

```
app/
  __init__.py      package marker and __version__
  config.py        Settings (pydantic-settings); the only env reader
  schemas.py       API models: ChatRequest, ChatResponse, ChatMessage
  main.py          create_app(), logging, exception handler, routers, static mount
  __main__.py      `python -m app` entry point: uvicorn on HOST/PORT
  routers/
    chat.py        POST /api/chat and the get_llm_client dependency
  services/
    llm_client.py  async httpx client for the model server, ModelServerError
web/
  index.html       chat page: message list, textarea, send button
  css/style.css    responsive chat layout
  js/app.js        fetch /api/chat, textContent rendering, pending state
tests/
  test_health.py   /health and static routes
  test_config.py   settings defaults, env overrides, secret handling
  test_chat.py     chat endpoint against a mocked model server
docs/              requirements, architecture, roadmap, stages
```

## Configuration

All settings live in a single `Settings` class (`app/config.py`, pydantic-settings)
with an `lru_cache`d `get_settings()` accessor. Rules:

- Only `app/config.py` reads the environment; the rest of the code depends on a
  `Settings` instance.
- `create_app(settings: Settings | None = None)` accepts an explicit instance and
  registers it as the `get_settings` dependency override, so routers and the
  client provider always see the settings the app was built with.
- `MODELS_API_KEY` is a `pydantic.SecretStr`, so it never appears in logs or in
  `repr()` output.
- An empty `DEFAULT_MODEL` is normalised to `None`; an empty `MODELS_API_KEY`
  stays an empty secret.
- `LOG_LEVEL` accepts `debug|info|warning|error|critical` case-insensitively.

Variables and defaults are listed in `docs/requirements.md` and `.env.example`.

## Request handling

- `GET /health` → `{"status": "ok"}` (FR-7).
- `POST /api/chat` (FR-1, FR-4):
  1. Pydantic validates the body: `messages` non-empty, roles limited to
     `system|user|assistant`, `content` a non-empty string (422 otherwise).
  2. `model = body.model or DEFAULT_MODEL`; if neither is set the API returns
     400 with a clear message.
  3. `LLMClient` posts `{MODELS_API_URL}/chat/completions` with `stream: false`
     and `Authorization: Bearer <key>` only when the key is non-empty, using
     `REQUEST_TIMEOUT`.
  4. Success returns `{"model": ..., "message": {"role": "assistant",
     "content": ...}}`.
- `/` → `web/` mounted with `StaticFiles(html=True)`, so `/` serves
  `web/index.html` and `/css/...`, `/js/...` are served as-is.

The static mount is registered **after** the API routes so it can never shadow
them.

## Error mapping (FR-6)

The service raises `ModelServerError(status_code, detail)`; an app-level
exception handler turns it into `{"detail": "<message>"}`. Upstream headers,
bodies and the API key are never logged or echoed back.

| Condition | HTTP | `detail` |
| --- | --- | --- |
| No `model` and no `DEFAULT_MODEL` | 400 | No model specified: send 'model' or set DEFAULT_MODEL. |
| Invalid request body | 422 | FastAPI validation errors |
| Model server unreachable | 502 | Could not reach the model server. |
| Timeout (`REQUEST_TIMEOUT`) | 504 | The model server took too long to respond. |
| Upstream 401 / 403 | 502 | The model server rejected the credentials. |
| Any other non-2xx | 502 | The model server returned an error (HTTP `<code>`). |
| Malformed upstream body | 502 | The model server returned an unexpected response. |

## Frontend behaviour

- Message list, textarea and send button; Enter sends, Shift+Enter inserts a
  newline.
- The user message is shown immediately, followed by a "Thinking..." bubble
  while the request is in flight.
- The reply replaces the indicator; API errors are shown as a distinct error
  bubble and the UI stays usable.
- Textarea and button are disabled while a request is pending.
- Message text is rendered with `textContent`, never `innerHTML` (XSS).
- Stage 02 sends only the latest user message; conversation history is stage 04.

## Running the service

- Local: `python -m app` reads `HOST`/`PORT`/`LOG_LEVEL` from the settings and
  starts uvicorn; `uvicorn app.main:app --reload` is the dev alternative.
- Container: the image installs the package and runs `python -m app` as the
  non-root user `yacgpt`, so the same settings path is used everywhere and no
  port is hardcoded in the command.
- `docker-compose.yml` passes `.env` when present (`required: false`, so a clean
  checkout still starts), publishes `${PORT:-8000}`, and adds
  `host.docker.internal:host-gateway` so the container can reach an Ollama
  server on the host.

## Stage 01 decisions

| Decision | Rationale |
| --- | --- |
| `create_app()` factory | Tests build a clean app; settings can be injected. |
| Settings singleton via `lru_cache` | One validated configuration per process; overridable in tests. |
| `python -m app` as container entry point | Keeps `HOST`/`PORT` handling inside `app/config.py` (NFR-1) without shell variable expansion in the Dockerfile. |
| Static files mounted from an absolute path derived from `__file__` | Works regardless of the working directory. |
| `SecretStr` for the API key | NFR-2: secrets are never logged. |
| `.env` optional in compose | `docker compose up --build` must work from a clean checkout. |

## Stage 02 decisions

| Decision | Rationale |
| --- | --- |
| `LLMClient` provided by `Depends(get_llm_client)` | Tests swap in an `httpx.MockTransport` without touching global state. |
| `httpx.AsyncClient` created per request | No shared client lifecycle to manage yet; revisit when streaming needs long-lived connections (stage 03). |
| Service raises `ModelServerError(status, detail)` | HTTP calls and error translation stay out of the route handler. |
| App-level exception handler | Uniform `{"detail": ...}` responses without `try/except` in every route. |
| Explicit `stream: false` | Stage 02 is non-streaming by design; stage 03 flips it. |
| UI sends only the latest message | Matches stage scope; history is added in stage 04. |

## Planned changes

- Stage 03: Server-Sent Events streaming end to end (API and UI).
- Stage 04: the UI keeps and sends the conversation history.
- Stage 05: `GET /api/models` proxy and `DEFAULT_MODEL` wired into a UI selector.
