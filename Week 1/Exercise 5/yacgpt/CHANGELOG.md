# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.0.3] - 2026-11-30

Stage 03: streaming replies and a stop button.

### Added

- Stage 03: `POST /api/chat/stream` relays the model server's Server-Sent
  Events as `delta` / `done` / `error` events with no buffering headers.
- Streaming client in `LLMClient` (`open_chat_stream`, `ChatStream`) that
  ignores keep-alives and empty deltas and closes the upstream request when the
  browser disconnects.
- UI streams replies with `fetch` + `ReadableStream`, auto-scrolls unless the
  user scrolled up, and turns the send button into **Stop** while generating.

## [0.0.2] - 2026-11-30

Stage 02: basic chat, no streaming.

### Added

- Stage 02: `POST /api/chat` forwarding messages to the configured
  OpenAI-compatible server, with `DEFAULT_MODEL` fallback and validation.
- `LLMClient` (httpx) with error mapping: 502 for unreachable servers, rejected
  credentials or upstream errors, 504 for timeouts, without leaking the API key.
- Chat UI: message list, textarea, Enter to send / Shift+Enter for newline,
  "Thinking..." indicator, distinct error bubbles and pending state.

## [0.0.1] - 2026-11-30

First release: the stage 01 skeleton. The app starts, reports its health and
serves a placeholder page; there is no chat functionality yet.

### Added

- FastAPI app factory (`create_app`) with `GET /health` returning
  `{"status": "ok"}` and static files from `web/` served at `/`.
- Placeholder frontend: `web/index.html`, `web/css/style.css`, `web/js/app.js`.
- Configuration via environment variables in `app/config.py`
  (`MODELS_API_URL`, `MODELS_API_KEY`, `DEFAULT_MODEL`, `REQUEST_TIMEOUT`,
  `HOST`, `PORT`, `LOG_LEVEL`), documented in `.env.example`.
- Logging configured from `LOG_LEVEL`; `python -m app` starts uvicorn using
  `HOST` and `PORT`.
- Docker support: non-root `python:3.12-slim` image and a `docker-compose.yml`
  with an optional `.env` and host access for an Ollama server running outside
  the container.
- Tests covering `/health`, the static routes and the settings (defaults,
  environment overrides, empty `DEFAULT_MODEL`, API key redaction).
- `README.md` with local, test and Docker instructions, and `docs/architecture.md`
  with the structure and stage 01 decisions.
- Troubleshooting note about browser-blocked ports such as `6666`
  (`ERR_UNSAFE_PORT`).
