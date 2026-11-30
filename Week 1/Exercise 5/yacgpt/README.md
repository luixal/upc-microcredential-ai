# YACGPT

Yet Another ChatGPT: a small ChatGPT-like web app plus a FastAPI API layer that
sits between the web UI and any OpenAI-compatible model server (Ollama by
default).

The project is built stage by stage. **Current state (stage 04):** the UI keeps
the conversation in memory and sends the whole history with every request, with
a **New chat** button, context trimming and request limits. A details sidebar
shows the current context, the queries sent, token counters and each reply's
tokens and response time. Model selection arrives in stage 05.

## Requirements

- Python 3.12+ (the Docker image uses `python:3.12-slim`)
- Docker with Compose v2 (optional, for the container workflow)

## Local development

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

Run the server with the values from `.env` (`HOST`, `PORT`, `LOG_LEVEL`):

```bash
python -m app
```

Or, for auto-reload during development (uvicorn defaults to `127.0.0.1:8000`):

```bash
uvicorn app.main:app --reload
```

Verify it works:

```bash
curl http://localhost:8000/health   # {"status":"ok"}
```

Then open <http://localhost:8000/>.

For the UI to work, set `DEFAULT_MODEL` in `.env` to a model the server exposes
(or send `model` explicitly to the API). The UI sends only the latest message
until conversation history lands in stage 04.

## Chat API

```bash
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"model":"<model>","messages":[{"role":"user","content":"Say hi"}]}'
```

`model` is optional when `DEFAULT_MODEL` is set. A successful response looks
like:

```json
{"model": "llama3", "message": {"role": "assistant", "content": "Hi!"}}
```

Errors are returned as `{"detail": "..."}`: `400` when no model is available,
`422` for an invalid body, `502` when the model server is unreachable, rejects
the credentials or fails, and `504` on timeout. The API key is never included in
error messages or logs.

### Streaming

```bash
curl -N -X POST http://localhost:8000/api/chat/stream \
  -H "Content-Type: application/json" \
  -d '{"model":"<model>","messages":[{"role":"user","content":"Count from 1 to 20"}]}'
```

The response is `text/event-stream`; each event is one JSON object on a `data:`
line:

```
data: {"type": "delta", "content": "1, "}

data: {"type": "delta", "content": "2, "}

data: {"type": "done"}
```

If the server reports token usage (requested with `stream_options`), a
`{"type": "usage", "prompt_tokens": 12, "completion_tokens": 34}` event arrives
before `done`. Servers that reject `stream_options` are retried once without it,
and the UI then estimates the counts from the text length.

If something fails after the stream has started, the last event is
`{"type": "error", "detail": "..."}`. Failures before it starts (no model,
unreachable server, upstream 401/403/5xx) still use the JSON statuses above.
In the browser the Send button becomes **Stop** while a reply is streaming;
stopping aborts the request and keeps the partial text.

### Conversation context

The UI keeps the history of the current chat in memory and sends the whole
history with each request, so follow-up questions work. A page reload starts a
new chat, and **New chat** clears the history and the message list.

`GET /api/config` exposes the public request limits
(`{"max_messages": 50, "max_message_chars": 8000}`). The API rejects requests
above them with `422` and a clear message; the UI trims the oldest messages
(never starting the context with an assistant message) and shows a notice when
it does.

The **details** sidebar can be collapsed and resized. It keeps the cumulative
input/output token counters and the context summary (message count and
character size) fixed at the top, with a scrolling log of the requests sent in
the chat below. Each request is collapsible — the newest starts expanded — and
its JSON is syntax highlighted. Each assistant reply shows its input/output
tokens and response time; token counts come from the server when it reports
usage and are marked `~` when estimated.

## Tests

```bash
pytest
```

## Docker

```bash
cp .env.example .env   # optional: the app also runs with built-in defaults
docker compose up --build
```

The published port follows `PORT` from `.env` (default `8000`). The image runs
uvicorn as the non-root user `yacgpt`.

> **Troubleshooting:** if the container logs look healthy but the browser shows
> nothing, check that `PORT` is not a port browsers block. Chrome and Firefox
> refuse a list of "unsafe" ports (e.g. `6666`, `6000`, `10080`) with
> `ERR_UNSAFE_PORT` before any request reaches Docker. Use a port such as `8000`
> or `8888`. Also make sure `docker compose config` shows the same port on both
> sides of the mapping.

### Connecting to Ollama running on the host

When the app runs in Docker, `localhost` inside the container is the container
itself. Point it at the host from `.env`:

```dotenv
MODELS_API_URL=http://host.docker.internal:11434/v1
```

`docker-compose.yml` already maps `host.docker.internal` to the Docker host via
`extra_hosts`, so this works on Linux, macOS and Windows.

## Configuration

Everything is configured through environment variables, read only in
`app/config.py` and documented in `.env.example`.

| Variable | Description | Default |
| --- | --- | --- |
| `MODELS_API_URL` | Base URL of the OpenAI-compatible server | `http://localhost:11434/v1` |
| `MODELS_API_KEY` | API key for that server (may be empty for Ollama) | _(empty)_ |
| `DEFAULT_MODEL` | Model preselected in the UI | _(none)_ |
| `REQUEST_TIMEOUT` | Timeout in seconds for model server requests | `120` |
| `MAX_MESSAGES` | Maximum number of messages per request | `50` |
| `MAX_MESSAGE_CHARS` | Maximum length of a single message in characters | `8000` |
| `HOST` | Interface to listen on | `0.0.0.0` |
| `PORT` | Port to listen on | `8000` |
| `LOG_LEVEL` | Logging level | `info` |

`.env` is git-ignored; never commit real credentials.

## Project layout

```
app/        FastAPI backend (main.py, config.py, schemas.py, routers/, services/)
web/        index.html, css/, js/ (static frontend)
tests/      pytest tests
docs/       requirements, architecture, roadmap, stages/
```

## Documentation

- `docs/requirements.md` – functional and non-functional requirements
- `docs/architecture.md` – structure and design decisions
- `docs/roadmap.md` – stage list and status
- `docs/stages/` – detailed scope per stage