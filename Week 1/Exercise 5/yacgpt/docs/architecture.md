# YACGPT - Architecture

## Overview

YACGPT is a single FastAPI service that serves a static vanilla-JS frontend and
an HTTP API. The API is the only component that talks to an OpenAI-compatible
model server; the browser never sees the model server URL or its API key.

Stage 01 covers the skeleton only: configuration, logging, `GET /health` and
static file serving. No model server calls are made yet.

## Structure

```
app/
  __init__.py      package marker
  config.py        Settings (pydantic-settings); the only env reader
  main.py          create_app() factory, logging setup, static mount, /health
  __main__.py      `python -m app` entry point: uvicorn on HOST/PORT
web/
  index.html       placeholder page ("YACGPT" / "It works")
  css/style.css    minimal styling
  js/app.js        frontend entry point (empty in stage 01)
tests/
  test_health.py   /health and static routes
  test_config.py   settings defaults, env overrides, secret handling
docs/              requirements, architecture, roadmap, stages
```

`app/routers/` and `app/services/` from the requirements layout are introduced
when the first API endpoints and model-server client appear (stage 02), to avoid
empty modules now.

## Configuration

All settings live in a single `Settings` class (`app/config.py`, pydantic-settings)
with an `lru_cache`d `get_settings()` accessor. Rules:

- Only `app/config.py` reads the environment; the rest of the code depends on a
  `Settings` instance.
- `create_app(settings: Settings | None = None)` accepts an explicit instance so
  tests do not depend on the process environment.
- `MODELS_API_KEY` is a `pydantic.SecretStr`, so it never appears in logs or in
  `repr()` output.
- An empty `DEFAULT_MODEL` is normalised to `None`; an empty `MODELS_API_KEY`
  stays an empty secret.
- `LOG_LEVEL` accepts `debug|info|warning|error|critical` case-insensitively.

Variables and defaults are listed in `docs/requirements.md` and `.env.example`.

## Request handling

- `GET /health` → `{"status": "ok"}` (FR-7).
- `/` → `web/` mounted with `StaticFiles(html=True)`, so `/` serves
  `web/index.html` and `/css/...`, `/js/...` are served as-is.

The static mount is registered **after** the API routes so it can never shadow
them.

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

## Planned changes

- Stage 02: `app/routers/chat.py` + `app/services/models.py` (httpx client to
  `MODELS_API_URL`), `POST /api/chat`.
- Stage 03: Server-Sent Events streaming end to end.
- Stage 05: `GET /api/models` proxy and `DEFAULT_MODEL` wired into the UI.