# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Stage 08: agents. `GET/POST /api/agents` and `GET/PUT/DELETE
  /api/agents/{id}` backed by a SQLite store in the new `DATA_DIR` (default
  `./data`). Agents have a name, a system prompt and a prompt template that must
  contain `{context}` and `{user_input}`; the document text is never returned.
- `GET /api/config` returns `default_prompt_template` and `max_document_chars`.
- Stage 09: one plain-text document per agent (`PUT/DELETE
  /api/agents/{id}/document`, limited by the new `MAX_DOCUMENT_CHARS`) and chat
  with agents. `agent_id` on `/api/chat` and `/api/chat/stream` sends the
  agent's system prompt and fills its template with the whole document on every
  turn; streams start with a `prompt` event with the exact messages sent.
- Docker: the image creates `/app/data` for the non-root user and Compose
  mounts the named volume `yacgpt-data` so agents survive restarts and rebuilds.

- Stage 10: agents in the UI. Header agent selector and a "Manage agents" dialog
  to create, edit and delete agents and to upload their text document, with
  client-side validation (placeholders, document size and type). Choosing an
  agent starts a new chat and shows an agent strip; messages send `agent_id`.
  Validation errors from FastAPI are now shown as readable text.

- Stage 11: prompt inspector. Agent chats show the prompt actually sent to the
  model in the sidebar, with a collapsible document, a **Copy prompt** button, a
  `prompt_tokens` chip per entry and a context summary that includes the
  document. Query entries now remember whether the user opened them.

- The model picker remembers the last model used (in the browser, across
  reloads and restarts) and starts new chats with it, overriding
  `DEFAULT_MODEL`; a model that no longer exists falls back to the default.
- Prompt history: Up and Down walk through the prompts sent, even with a draft,
  which is kept and restored at the end of the list (the empty box when there was
  no draft). Editing a recalled prompt makes it the new draft.

- The agent selector is now a custom listbox instead of a native `<select>`, so
  the open menu keeps the rounded card style and highlights the selected agent,
  with its document, and supports arrow keys, Escape and click-outside.

## [1.0.1] - 2026-11-30

Markdown rendering for assistant replies.

### Added

- Markdown rendering for assistant replies: headings, lists, tables, quotes,
  links and fenced code blocks with a copy button. The renderer is
  dependency-free, escapes raw HTML, restricts links to `http(s)`/`mailto`, and
  coalesces streaming re-renders with `requestAnimationFrame`.

## [1.0.0] - 2026-11-30

Multimodal input: image attachments and vision-aware model selection.

### Added

- Image attachments: pick them with the picture button at the left of the
  composer or drop files onto the chat. Up to four images are sent as OpenAI
  `image_url` content parts and shown as thumbnails in the user message.
- `GET /api/models` now reports `supports_images` (best effort via Ollama's
  `/api/show`); the picture button is disabled for models without vision.
- Multimodal message schema; `MAX_MESSAGE_CHARS` applies to text parts only and
  base64 payloads are redacted in the sidebar request log.

## [0.1.0] - 2026-11-30

Stages 04 and 05: conversation context, details sidebar and model selection.

### Added

- Stage 04: the UI keeps the chat history in memory and sends it with every
  request, with a **New chat** button, an empty state and a notice when older
  messages are trimmed from the context.
- `MAX_MESSAGES` (default 50) and `MAX_MESSAGE_CHARS` (default 8000) request
  limits, enforced with clear 422 responses.
- `GET /api/config` exposing the public limits to the frontend.
- `web/js/conversation.js`: history storage, trimming that never starts with an
  assistant message, and reset tracking for in-flight requests.
- Collapsible, resizable details sidebar with fixed token counters and context
  summary, and a scrolling query log (newest first, collapsible, with
  syntax-highlighted JSON).
- Per-reply input/output token counts and response time; usage is requested with
  `stream_options.include_usage` (retried once without it on HTTP 400) and
  estimated from text length, marked with `~`, when the server does not report
  it.
- Soft UI redesign: frosted card over a blurred background, chat panel and
  sidebar blended into it, brand mark/favicon and full logo in the empty state,
  icon-only send button that is white while the composer is empty, and a short
  send animation.
- Stage 05: `GET /api/models` proxy with best-effort running flags from Ollama's
  `/api/ps`, and a model picker inside the composer showing `DEFAULT_MODEL`,
  keeping the selection for the conversation and marking loaded models with a
  green dot.
- Each assistant reply now shows the model that generated it, after its token
  counts and response time.
- The query log shows the request and the response JSON side by side (normalized
  status, model, message, usage and duration), both syntax highlighted.
- The model catalogue is refreshed after each reply so the running indicators
  stay current.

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
