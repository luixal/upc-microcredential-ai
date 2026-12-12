# Easy RAG - Architecture

## Overview

Easy RAG is a single FastAPI service that serves a static vanilla-JS frontend and
an HTTP API. The API is the only component that talks to an OpenAI-compatible
model server; the browser never sees the model server URL or its API key.

Stage 02 adds the first end-to-end chat: the UI posts the latest user message to
`POST /api/chat`, the API forwards it to the model server and returns the full
assistant reply in one piece. Stage 03 adds the same flow as a stream:
`POST /api/chat/stream` relays the model server's SSE output to the browser and
lets the user stop generation. Stage 04 makes the conversation stateful on the
client: the UI keeps the history and sends it with every request, while the
server stays stateless. Stage 05 adds a model catalogue proxy and a picker in
the composer, so each request names the selected model. Stage 08 starts the
agents feature: the server now keeps one piece of state, a SQLite database with
the agents (name, system prompt, prompt template and their documents).
Stage 09 lets a chat name an agent: the server builds the real prompt from the
agent and the conversation. Conversations are still held by the browser only.
Stage 12 starts retrieval: the app talks to the course's ``collections-manager``
through a single adapter, embeds with an OpenAI-compatible ``/embeddings``
endpoint, and serves uploaded documents safely under ``/static``.

## Structure

```
app/
  __init__.py      package marker and __version__
  config.py        Settings (pydantic-settings); the only env reader
  schemas.py       API models: text/multimodal chat messages
  main.py          create_app(), logging, exception handler, routers, static mount
  __main__.py      `python -m app` entry point: uvicorn on HOST/PORT
  prompts.py       prompt template placeholders and the default template
  dependencies.py  shared FastAPI dependencies (get_llm_client, get_agent_store)
  static_files.py  /static for uploaded documents, with safe headers
  routers/
    chat.py        POST /api/chat and /api/chat/stream, SSE encoding, limits
    config.py      GET /api/config (public limits, default model and template)
    models.py      GET /api/models (model catalogue proxy)
    agents.py      /api/agents CRUD (sync handlers, thread pool)
  services/
    llm_client.py  async httpx client, SSE parsing, ChatStream, ModelServerError
    agents.py      AgentStore: sqlite3 persistence for agents and documents
    prompting.py   fill_template and build_agent_messages (agent prompts)
    embeddings.py  synchronous client for OpenAI-compatible /embeddings
    vectors.py     adapter around collections-manager; the only Chroma-aware module
    conversion.py  markitdown conversion and the supported extensions
    chunking.py    chars and sections chunking
    ingestion.py   upload -> markdown -> chunks -> collection -> document row
web/
  index.html       chat page: history list, textarea, send/stop, new chat
  favicon.svg      brand mark as the browser favicon
  img/logo-mark.svg  brand mark used in the header
  img/logo-full.svg  full logo shown in the empty state
  css/style.css    responsive chat layout
  js/conversation.js  in-memory history and context trimming
  js/markdown.js   dependency-free Markdown renderer for assistant replies
  js/links.js      anchors only for local /static document URLs
  js/confirm.js    in-app confirmation dialog used instead of window.confirm
  js/preview.js    Markdown preview modal for documents and retrieved chunks
  js/documents.js  drop area, upload popup with cancel and document list
  js/sources.js    Sources (N) block and refusal line
  js/agents.js     agent selector, active-agent strip and "Manage agents" dialog
  js/inspector.js  prompt inspector: "Prompt sent" block, copy and token chip
  js/app.js        streaming renderer, details sidebar, metrics, Stop button
tests/
  test_health.py   /health and static routes
  test_config.py   settings defaults, env overrides, secret handling
  test_config_api.py  GET /api/config and secret-free payload
  test_chat.py     chat endpoint against a mocked model server
  test_stream.py   streaming endpoint, SSE parsing and error events
  test_models.py   GET /api/models proxy and best-effort running flags
  test_agents.py   agents CRUD, validation and persistence on a temporary database
  test_ingestion.py  document upload, conversion, limits and deletion
  test_prompting.py  template filling and agent message building
  test_agent_chat.py  chat with an agent: upstream prompt, prompt event, errors
  test_embeddings.py  embeddings client, errors and credential handling
  test_vectors.py  vector store adapter: ranking, threshold, persistence, destroy
  test_static.py   /static headers, attachments and path traversal
  test_chunking.py  chars and sections strategies
  test_conversion.py  markitdown conversion of the supported formats
  test_ingestion.py  upload, chunking, provenance, limits and embeddings failures
  conftest.py      removes app env variables before each test
  fakes.py         deterministic FakeEmbedder for tests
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
- Embeddings: `EMBED_MODEL` (default `nomic-embed-text`), `EMBEDDINGS_API_URL` and
  `EMBEDDINGS_API_KEY`, which fall back to the chat server URL and key when empty.
- Retrieval defaults: `CHUNK_STRATEGY` (`chars`/`sections`), `CHUNK_SIZE`,
  `CHUNK_OVERLAP` (must be smaller than the size), `CHUNK_HEADING_LEVEL`,
  `RETRIEVAL_TOP_K` and `RETRIEVAL_THRESHOLD`; validated at startup and
  overridable per agent.
- Request limits: `MAX_MESSAGES` (default 50) and `MAX_MESSAGE_CHARS`
  (default 8000), both >= 1, are enforced on every chat request and exposed to
  the UI by `GET /api/config`.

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
- `POST /api/chat/stream` (FR-2, NFR-4): same body and validation as
  `/api/chat`, then:
  1. `LLMClient.open_chat_stream()` connects to the model server with
     `stream: true` and `stream_options: {"include_usage": true}` and checks the
     upstream status **before** the response starts, so connection/HTTP failures
     are still JSON errors. If the server rejects `stream_options` with 400, the
     request is retried once without it.
  2. The router returns a `StreamingResponse` (`text/event-stream`) with
     `Cache-Control: no-cache` and `X-Accel-Buffering: no`.
  3. Upstream `data:` lines are parsed incrementally; keep-alive comments,
     blank lines and empty deltas are ignored, and `data: [DONE]` ends the
     stream.
  4. Each text delta is forwarded as an SSE event; usage reported by the server
     is forwarded as a `usage` event before `done` (see below).
  5. When the browser disconnects, the response generator is closed and
     `ChatStream.aclose()` closes the upstream response and HTTP client, so the
     model server stops generating.
- `GET /api/config` → the request limits, the default model and prompt template,
  the upload limits and allowed extensions, and the chunking and retrieval
  defaults. Only public settings are returned; never URLs or credentials.
- `GET /api/models` proxies `{MODELS_API_URL}/models` and returns
  `{"models": [{"id": ..., "running": bool, "supports_images": bool | null}]}`.
  Running flags are best effort: when the base URL ends in `/v1`, Ollama's
  `/api/ps` is queried with a short timeout; any failure just means no model is
  marked as running. Vision support is also best effort, via `/api/show`'s
  `capabilities`; `null` means unknown.
- `/api/agents` (FR-8, stage 08): `GET` (list, newest first), `POST` (201),
  `GET`/`PUT`/`DELETE` on `/api/agents/{id}` (404 when unknown, 204 on delete).
  `AgentInput` validates the name (1-100 chars), system prompt (1-4000) and
  template (1-8000, must contain `{context}` and `{user_input}`), plus the
  optional retrieval settings (stage 13): `chunk_strategy`, `chunk_size`,
  `chunk_overlap`, `chunk_heading_level`, `top_k` and `threshold`. Values omitted
  on create or update fall back to the global defaults and are stored
  explicitly; `chunk_overlap` must be smaller than `chunk_size` (422).
  `embed_model` is taken from `EMBED_MODEL` on create and never changes.
  Responses are `AgentSummary` (with `document_count`) or `AgentDetail` (adds
  the prompts, the effective settings and `embed_model`); document contents are
  never part of a response. `PUT` replaces the fields and settings and leaves
  the documents and the embedding model untouched. `DELETE` also removes the
  agent's document rows, its vector collection and its uploaded files; failures
  removing files are logged.
- `POST /api/agents/{id}/documents` (multipart, one `file`) ingests a document
  (stage 14) and returns its `DocumentSummary` (201); `GET` lists the agent's
  documents, newest first. Supported extensions, `MAX_UPLOAD_MB` and
  `MAX_CHUNKS_PER_DOCUMENT` bound the upload; errors are 404, 413, 415, 422,
  502/504.
- `DELETE /api/agents/{id}/documents/{document_id}` removes one document row,
  its stored original and Markdown and its chunks (204; 404 when the agent or
  the document does not exist). The row is removed first, so a failed chunk
  deletion leaves only orphans that retrieval already ignores.
- Chat with an agent (stages 09 and 15): `agent_id` is optional on `/api/chat`
  and `/api/chat/stream`. `prepare_chat`:
  1. loads the agent (404 if unknown) and rejects a last message that is not from
     the user or any image part (422);
  2. requires at least one document (409 `This agent has no documents yet.`);
  3. retrieves the chunks for the last user message with the agent's `top_k` and
     `threshold` (`services/retrieval.py`), ignoring chunks with no document row;
  4. when nothing passes the threshold, returns a refusal instead of calling the
     model;
  5. otherwise builds the messages with the agent's system prompt, the earlier
     turns untouched and the last user message replaced by the template filled
     with the retrieved context and the question.
  The size limits still apply to the raw client messages, not to the filled
  prompt. Without `agent_id` the request goes upstream unchanged.
- Limits: `validated_chat_request` runs after the Pydantic body validation and
  raises `422` with a readable `detail` when there are too many messages or one
  is too long. `MAX_MESSAGE_CHARS` counts text parts only, so image payloads do
  not trip it. Both `/api/chat` and `/api/chat/stream` use it.
- A message `content` may be a string or a list of `text` / `image_url` parts
  (OpenAI multimodal format); parts are forwarded unchanged.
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

Once `/api/chat/stream` has started the response, the status code is already
`200`; failures from that point (timeout, lost connection, malformed chunk) are
sent as a final `error` event instead.

## SSE event format (browser-facing)

Every event is one JSON object on a `data:` line, followed by a blank line:

| Event | Meaning |
| --- | --- |
| `{"type": "delta", "content": "text"}` | A text chunk to append |
| `{"type": "sources", "refused": false, "top_k": 4, "threshold": 0.55, "chunks": [...], "closest": {...}}` | Agent chats only, sent first: the retrieved chunks with their provenance and the best hit |
| `{"type": "prompt", "messages": [...], "context": {"start": 0, "end": 0}}` | Agent chats only: the messages actually sent to the model and the character range of the retrieved context in the last one |
| `{"type": "usage", "prompt_tokens": 12, "completion_tokens": 34}` | Token usage reported by the server, when available |
| `{"type": "done"}` | The model finished normally |
| `{"type": "error", "detail": "message"}` | Failure after the stream started |

## Frontend behaviour

- Layout: a frosted app card floats over a soft, blurred background. The chat is
  a white floating panel and the details sidebar blends into the card. The brand
  mark is used in the header and as the favicon; the full logo is centred in the
  empty state.
- `Conversation` (`web/js/conversation.js`) holds the current chat in memory as
  `{role, content}` entries; the server is stateless and a reload starts a new
  chat.
- On send, the user message is appended to the history and the **whole history**
  is sent as `messages`; the assistant reply is appended when the stream ends.
- Context trimming: only the most recent `max_messages` messages are sent, and
  the slice never starts with an assistant message. A notice is shown when older
  messages are left out.
- **Stop** keeps the partial assistant reply in the history, so the context
  matches what is on screen.
- Failure before any text: the user message is removed from the history (it
  stays on screen with the error) so it is never sent again; error bubbles are
  never part of the history. A mid-stream failure keeps the partial reply.
- **New chat** aborts the in-flight request, clears the history and the message
  list and focuses the input. An empty chat shows a short hint.
- Replies are read with `fetch` + `response.body.getReader()` (not
  `EventSource`, which only supports GET); SSE events are parsed incrementally
  so events split across chunks still work.
- While streaming, the send button becomes **Stop**; it aborts the request with
  `AbortController`.
- The list auto-scrolls while streaming unless the user has scrolled up. On
  wide layouts the app card is fixed to the viewport and `.messages` is the
  only scroll area; on the stacked layout the page scrolls and `.messages` is
  not a scroll container, so there is never a second, dead scrollbar.
- API errors are shown as a distinct error bubble and the UI stays usable.
- Textarea and button are disabled while a request is pending.
- Message text is rendered with `textContent`, never `innerHTML` (XSS).
- Agents (`web/js/agents.js`, stage 10, extended in stage 16): a header agent
  picker (default "No agent") built like the model picker — a pill button and a
  custom listbox, so the open menu keeps the rounded style and highlights the
  selected agent, with arrow keys, Escape and click-outside handling — plus a
  **Manage agents** button that opens a native `<dialog>` (focus trap, Escape to
  close, focus returns to the opener). The dialog lists agents and has a form
  for the name, system prompt and template, the retrieval and chunking settings
  and the documents. New agents start from the `/api/config` defaults, existing
  agents show their effective values, the heading level is disabled for the
  `chars` strategy and validation mirrors the server (placeholders, ranges,
  overlap smaller than size); FastAPI validation lists are flattened by
  `errorMessage`.
- Documents in the dialog (`web/js/documents.js`, stage 16): a dashed drop area
  that is keyboard accessible (Enter or Space) and opens a multiple file
  chooser, client-side extension and size checks with a per-file error, then one
  upload request per file. Progress lives in a modal popup with the status of
  each file and a **Cancel remaining** action; the file in flight is allowed to
  finish. Files added to any agent show a note and wait for **Save**, which
  closes the form and runs the popup. The saved list shows the filename (link to the original), a `Markdown` button
  that opens `web/js/preview.js` with the file rendered, the chunk count, the
  strategy, the date and a trash button that deletes that document after an
  in-app confirmation. Deleting the agent deletes its documents too.
- Saving an agent closes the dialog, runs any queued uploads in the progress
  popup and then opens a result modal (`Agent "X" was saved successfully.`) with
  an OK icon, an **Accept** button and the upload summary or failure details.
- Answer sources (`web/js/sources.js`, stage 16): the `sources` event is stored
  in the query log and rendered under the answer as a collapsed **Sources (N)**
  block. Each row shows the position, the title (link to the original), a
  `Markdown` button that opens the retrieved chunk rendered in the same preview
  modal, the chunk number and the similarity. Links are only created for URLs
  that start with `/static/`. A refused answer gets a muted `.message--refusal`
  style, the closest match line (`... similarity 0.47 (threshold 0.55)`) and no
  token counts.
- Prompt inspector (`web/js/inspector.js`, stage 11): the `prompt` SSE event is
  stored in the query log entry. Agent entries then show a **Prompt sent** block
  (each message with its role) instead of the JSON request; the retrieved
  context is split out with `context.start`/`context.end` into a collapsed
  panel with a scrollable body, and **Copy prompt** copies the plain text.
  Entries get a `prompt_tokens: N` chip, and the context summary adds the system
  prompt and retrieved context overhead measured from the last `prompt` event
  (`... · includes retrieved context`). The collapsed panel is labelled
  `Retrieved context · N chunks` when the `sources` event has arrived. Before the event arrives, or when the
  request fails before streaming, the entry shows the plain JSON request. The
  event also feeds the token estimate when the server reports no usage. Open
  states of entries and documents are remembered across re-renders.
- Choosing an agent starts a new chat (with a confirmation when a conversation
  is in progress). An agent strip shows `name · N documents`, or a hint when
  the agent has no document. Requests carry `agent_id` and the raw history; the
  client never builds the filled prompt. The image button is disabled while an
  agent is active. Deleting the active agent falls back to "No agent". The
  selection is not persisted across reloads.
- Assistant replies are rendered as Markdown by a dependency-free renderer
  (`web/js/markdown.js`): headings, lists, tables, quotes, links and fenced code
  blocks with a copy button. Raw HTML is escaped and links are restricted to
  `http(s)`/`mailto`. Re-rendering during streaming is coalesced with
  `requestAnimationFrame`; the history keeps the raw Markdown.
- The **details** sidebar can be hidden with its header button and resized by
  dragging its edge (or with the arrow keys when the separator is focused). It
  keeps the cumulative input/output token counters and the context summary
  (message count and serialized size) fixed at the top; below, the chat traffic
  scrolls newest first. Each entry is collapsible (the newest starts open) and
  holds the request body plus, once the request finishes, a normalized response
  JSON (`status`, `model`, `message`, `usage`, `duration_ms`, optional `error`),
  both syntax highlighted. Everything resets on **New chat**.
- A model picker inside the composer pill is fed by `GET /api/models`. A chat
  starts with the last model that answered, stored in the browser's
  `localStorage` (`easy-rag.lastModel`), falling back to `DEFAULT_MODEL` and then
  to the first available model when nothing is stored or the stored model is no
  longer in the catalogue. It keeps the selection while the conversation is in
  progress, goes back to that preferred model on **New chat**, and sends the
  selected id as `model`. Merely choosing a model does not store it; a reply
  that starts streaming does. Models that Ollama reports as loaded get a green
  dot; other servers show plain dots. The catalogue is refetched after every
  reply (unless the menu is open) so the running dots stay current.
- Up/Down navigate the in-memory prompt history. Up saves the current draft and
  moves towards older prompts; Down moves forward and, past the newest prompt,
  restores the draft, or the empty box when there was none. Editing a recalled
  prompt makes it the new draft. The history survives **New chat** but not a
  reload.
- The picture button at the left of the composer (or dropping files onto the
  chat) attaches up to four images. They are downscaled in the browser, shown as
  thumbnails, and sent as `image_url` parts with the next message. The button is
  disabled when the selected model reports no vision capability; when
  capabilities are unknown it stays enabled. Base64 image data is redacted in
  the sidebar request log.
- Each assistant reply shows `In`/`Out` tokens, its response time and the model
  that generated it. Counts come from the `usage` event when the server reports
  them; otherwise they are estimated from text length and prefixed with `~`.

## Running the service

- Local: `python -m app` reads `HOST`/`PORT`/`LOG_LEVEL` from the settings and
  starts uvicorn; `uvicorn app.main:app --reload` is the dev alternative.
- Container: the image installs the package and runs `python -m app` as the
  non-root user `easyrag`, so the same settings path is used everywhere and no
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

## Stage 03 decisions

| Decision | Rationale |
| --- | --- |
| `open_chat_stream()` connects before returning | The upstream status is known before the SSE response starts, so pre-stream failures keep their JSON status codes. |
| `ChatStream` owns the httpx client and response | The stream must stay open across the response and be closed on disconnect. |
| `stream_events()` closes the stream in `finally` | Cancellation (browser Stop or disconnect) releases the upstream request so generation stops. |
| Parsing helpers (`sse_payload`, `delta_from_payload`) | Small, unit-tested functions; they ignore comments, blanks and empty deltas. |
| `[DONE]` ends the iteration | Matches the OpenAI streaming protocol and prevents forwarding trailing chunks. |
| SSE encoding in the router | Keeps the browser-facing format next to the endpoint that emits it. |
| Manual SSE parsing in JS | `EventSource` cannot POST; the reader also handles events split across chunks. |

## Stage 04 decisions

| Decision | Rationale |
| --- | --- |
| History lives in the browser (`Conversation`) | The server stays stateless; a reload starts a new chat. |
| The whole history is sent on every request | Matches the OpenAI chat format (FR-3). |
| Trim from the end, then drop leading assistant messages | Keeps the newest context and never sends an orphan assistant turn. |
| Limits exposed through `GET /api/config` | UI and server share one source of truth without exposing secrets. |
| Limits enforced in `validated_chat_request` | Keeps handlers thin and applies to both chat endpoints. |
| Failed pre-text user message removed from history | It is never resent; the screen still shows it next to the error. |
| Stop keeps the partial reply | The context matches what the user sees. |
| `stream_options.include_usage` requested, with one retry on 400 | Exact token counts where supported; older/limited servers keep working. |
| Estimated counts marked with `~` | The UI never presents a heuristic as exact usage. |
| Sidebar state kept in memory | No new storage or dependencies; it resets with the page like the chat. |

## Stage 05 decisions

| Decision | Rationale |
| --- | --- |
| Catalogue proxied by the API | The browser never needs the model server URL or key. |
| Running flags via Ollama's `/api/ps` | Accurate on the default backend; ignored gracefully elsewhere. |
| Custom listbox instead of `<select>` | Native options cannot render coloured running dots. |
| `default_model` exposed in `GET /api/config` | The UI needs an initial value without hardcoding it. |
| Selection kept per chat; new chats start with the last used model | The user keeps working with the model they chose; `DEFAULT_MODEL` is only the first-run default. |
| Last model kept in `localStorage` | Per-user and survives reloads, browser and server restarts; no endpoint or server storage needed. |

## Multimodal input

| Decision | Rationale |
| --- | --- |
| OpenAI `image_url` content parts | Works with Ollama and other OpenAI-compatible servers. |
| Capability detection via Ollama `/api/show` | Disables attachments only when the server is sure; unknown keeps them enabled. |
| Base64 data URLs straight from the browser | No upload endpoint or file storage on the server. |
| Client-side downscale (max 1400 px, JPEG 0.85) | Keeps requests small for local models. |
| Base64 redacted in the query log | The sidebar stays readable and fast. |
| `MAX_MESSAGE_CHARS` counts text only | Images are binary payloads, not message text. |

## Agent storage (stage 08)

- `AgentStore` (`app/services/agents.py`) wraps the standard-library `sqlite3`.
  Tables:
  - `agents(id, name, system_prompt, prompt_template, created_at, updated_at,
    chunk_strategy, chunk_size, chunk_overlap, chunk_heading_level, top_k,
    threshold, embed_model)`;
  - `documents(id, agent_id, filename, title, doc_url, md_url, size_bytes,
    markdown_chars, chunk_count, chunking_strategy, chunking_params,
    embed_model, ingested_at)`.
  Ids are `uuid4().hex` and timestamps ISO 8601 UTC. The schema is migrated with
  `PRAGMA user_version`: version 1 adds the settings columns and the documents
  table, and version 2 drops the stage 09 `document_name` and `document_text`
  columns. Migrations are additive or destructive only on retired columns, so a
  stage 12 database keeps its agents; rows with NULL settings fall back to the
  global defaults when read.
- Each operation opens a short-lived connection, which makes the store safe to
  use from FastAPI's thread pool; agent handlers are therefore plain `def`
  functions. All SQL lives in this module and is parameterised.
- The database file is `agents.db` inside `DATA_DIR` (default `./data`). The
  folder and the table are created on the store's first operation, so importing
  the app or chatting without an agent never creates files, and tests inject a
  temporary `data_dir`.
- Docker: the image creates `/app/data` owned by the non-root user and Compose
  mounts the named volume `easy-rag-data` there, with `DATA_DIR=/app/data` fixed
  in the compose file so it always matches the mount.
- `GET /api/config` returns `default_prompt_template` (defined once in
  `app/prompts.py`), the global chunking and retrieval defaults, and the upload
  limits and allowed extensions the UI validates against.

## Stage 08 decisions

| Decision | Rationale |
| --- | --- |
| SQLite instead of a JSON file | Atomic writes, a real query language, and room for chunks next week; still no new dependency. |
| Sync route handlers for agents | `sqlite3` is blocking; FastAPI runs `def` handlers in a thread pool. |
| Lazy store initialisation | Importing `app.main`, the tests and plain chats never touch the disk. |
| Document text never in API responses | Keeps listings small and avoids shipping large documents to the browser. |
| Default template served by the API | One definition for the backend and the UI. |
| Default pydantic 422 bodies for agents | Validation errors keep FastAPI's list format; the UI (stage 10) formats them. |

## Stage 09 decisions

| Decision | Rationale |
| --- | --- |
| The server builds the prompt | The browser never holds the document and every client gets the same prompt. |
| Single-pass template fill (`re`, not `str.format`) | Braces or a literal `{user_input}` in a document cannot break or alter the prompt. |
| Only the last user message carries the document | It is sent once per request, on every turn, as the exercise wants; earlier turns stay plain. |
| `prompt` event first, only for agent chats | The UI can show exactly what was sent; plain chats keep their event sequence. |
| Context offsets in the event | The UI can collapse the document without ever receiving it separately. Only the first `{context}` is reported. |
| JSON upload instead of multipart | No `python-multipart` dependency; the browser reads the file as text. |
| Store opens lazily | Chat requests without an agent never create the database. |
| Images rejected with agents | The template only covers text; revisited in a later stage. |

## Stage 10 decisions

| Decision | Rationale |
| --- | --- |
| Native `<dialog>`, custom agent picker | The dialog gets focus trap and Escape for free; a native select popup cannot keep the rounded style or highlight the selected agent, so the picker is a listbox like the model menu. |
| `agents.js` owns agent state; `app.js` gets callbacks | Keeps `app.js` changes small; the two scripts only share `errorMessage` and `formatSize`. |
| Document read in the browser and sent as JSON | Matches the backend; no multipart. |
| Validation mirrors the server | Immediate feedback; the server remains the source of truth. |
| `errorMessage` flattens FastAPI validation lists | Stage 08's default 422 format shows as readable text everywhere. |
| New chat on agent switch | The context (system prompt and document) changes with the agent. |

## Stage 11 decisions

| Decision | Rationale |
| --- | --- |
| Render the `prompt` event, not a client-built prompt | The inspector shows what the server really sent. |
| Document collapsed using the server's offsets | The client never needs the document text beforehand. |
| Overhead measured from the last event | The context summary stays correct as the chat grows, without duplicating template logic in JS. |
| Token chip only on agent entries | Plain chats keep the stage 06 look. |
| Everything rendered with `textContent` | Documents can contain HTML or scripts. |

## Retrieval foundations (stage 12)

- **Dependency:** the course utility `collections-manager` is vendored unchanged
  in `libs/collections-manager` (CC BY-NC-SA 4.0) and used as a path dependency
  (`uv` through `[tool.uv.sources]`; with plain `pip`, install the library first).
  The Docker image installs the library before the app.
- **Embeddings** (`app/services/embeddings.py`): synchronous httpx client for
  `POST {base}/embeddings`, with our own `embedding_function` passed to the
  library so environment variables are still read only in `app/config.py`.
  Errors are mapped like model server errors (502/504).
- **Adapter** (`app/services/vectors.py`): the only module that imports
  `collections_manager`/Chroma. One persistent cosine collection per agent in
  `DATA_DIR/collections/<agent_id>/`, opened lazily and cached. `destroy` also
  clears Chroma's in-process system cache before removing the folder, so a
  re-created collection starts empty.
- **Static files:** `DATA_DIR/static` is mounted at `/static` before the web
  mount, created lazily (`check_dir=False`). Every response carries
  `X-Content-Type-Options: nosniff`; HTML, SVG and XML are served as attachments;
  Markdown and text as `text/plain`.
- **Tests** use a deterministic `FakeEmbedder`, so no test needs Ollama, and an
  autouse fixture removes the developer's `.env` variables leaked by the vendored
  library's `load_dotenv()` at import time.

## Stage 12 decisions

| Decision | Rationale |
| --- | --- |
| Vendor `collections-manager` in `libs/` | The build must not depend on another checkout; the license travels with the copy. |
| Pass our own embedding function | The library's default reads its own environment variables; ours keeps `app/config.py` as the only env reader. |
| Chroma isolation in one adapter | The engine can be replaced by rewriting one module. |
| Collection per agent | Deleting the agent stays a folder operation; one document is removed by its `source` metadata. |
| Clear Chroma's system cache on destroy | Chroma caches systems by path, so a removed folder could otherwise come back with old chunks. |
| `/static` served with safe headers | Uploaded documents are user content and must not run in our origin. |

## Stage 13 decisions

| Decision | Rationale |
| --- | --- |
| Settings stored per agent with global defaults | The environment stays the simple default; the UI can tune each assistant. |
| Effective values resolved by the API, not the store | The same rules apply on create, update and for old rows with NULL settings. |
| `embed_model` fixed at creation | Changing it would mix vectors from different models in one collection. |
| Additive migration with `PRAGMA user_version` | Existing agents survive; the migration is idempotent. |
| `documents` rows deleted explicitly with the agent | SQLite foreign keys are off by default; the store keeps the deletion in one transaction. |
| Deleting the collection and files after the database row | A failure while cleaning does not resurrect an agent; leftovers are logged. |

## Ingestion (stage 14)

- `ingestion.ingest_document` validates the extension and the size, writes the
  original under `DATA_DIR/static/documents/<agent>/<doc_id>/original/`, converts
  it with markitdown, writes the Markdown next to it, takes the title from the
  first `#` heading (or the file name) and chunks the text with the agent's
  settings.
- Chunks are embedded in one batch (`VectorStore.embed_texts`) and cached, so the
  inserts do not call the embeddings endpoint again and a failure happens before
  the first insert. Insert failures clean up the files; any inserted chunks are
  ignored by retrieval because they have no `documents` row.
- A per-agent lock serialises ingestions into the same collection.
- Chunk metadata is scalar only (Chroma requirement): `source`, `doc_url`,
  `md_url`, `title`, `filename`, `chunk_number`, `chunking_strategy`,
  `chunking_params`, `ingested_at`. The document row is written last.
- The document row and its folder share one id, so `DocumentSummary.id` is the
  same id used in the URLs and in the chunk `source`.

## Stage 14 decisions

| Decision | Rationale |
| --- | --- |
| markitdown for conversion | One library covers PDF, DOCX, PPTX, XLSX, HTML, text and CSV. |
| JSON batch embedding before inserts | The vector library cannot delete chunks, so a failure must happen before the first insert. |
| Documents stored under `/static` | Every chunk can link back to the original and its Markdown. |
| One `POST` per file | The API stays simple; the UI uploads a queue file by file (stage 16). |
| Legacy document endpoints kept until stage 16 | Each stage leaves the app working; the UI switches in stage 16. |

## Retrieval chat (stage 15)

- `services/retrieval.py` embeds the question with the agent's `embed_model`,
  searches its collection for `top_k` chunks (the agent's value or the global
  default), drops chunks without a `documents` row and keeps those with
  similarity `>= threshold` (also per agent). `closest` is the best known hit
  even when it is below the threshold, so a refusal can explain itself.
- `format_context` renders each chunk as
  `[n] Source: "<title>" · chunk <number> · similarity <x.xx>` followed by the
  text; the prompt template is filled with that block.
- `sources_event` carries the chunks (id, title, filename, links, chunk number,
  similarity, text), the settings used, `refused` and `closest`.
- With no chunk above the threshold the server does not call the model: the
  stream is `sources`, one `delta` with the refusal text and `done`;
  `/api/chat` returns the same text with a `sources` object.
- The whole-document prompt builder and `AgentStore.get_source` were removed from
  the chat path; the legacy document endpoints remain until stage 16.

## Stage 15 decisions

| Decision | Rationale |
| --- | --- |
| Retrieve with the last user message only | Simple dynamic RAG; the history is already in the upstream messages. |
| Filter in the API, not in Chroma | `closest` must be known even when it is below the threshold. |
| Ignore chunks without a document row | Failed ingestions can leave orphan chunks that must not reach the prompt. |
| Refuse without calling the model | Deterministic and reliable, especially with small models. |
| `sources` first, then `prompt` | The UI can show provenance before the answer starts; pre-stream failures stay JSON. |
| `/api/chat` also returns `sources` | Scripts get the same provenance as the browser. |

## RAG UI (stage 16)

- The agent dialog has a **Retrieval and chunking** section with `Top K`,
  `Similarity threshold`, `Chunking strategy`, `Chunk size`, `Chunk overlap` and
  `Heading level`. The heading level is disabled for `chars`; the note explains
  that chunking only affects documents uploaded after saving.
- Documents are handled by `web/js/documents.js`: a keyboard-accessible drop
  area with a compact hint, a multiple file chooser, client-side extension and
  size checks, an upload progress popup and a list of ingested documents.
  Uploads are one request per file and start on **Save**: the form closes, the
  popup runs and the result modal follows. The popup offers **Cancel
  remaining**, which stops the queued files and lets the one in flight finish,
  so the UI never reports a cancellation that the server may not have applied.
  The saved list shows only documents; its `Markdown` button opens
  `web/js/preview.js` with the file fetched from `/static` and rendered, and
  its trash button deletes that document alone (row, files and chunks).
  Rendering uses `textContent` and `uiLinks` only links `/static/` URLs.
- Saving closes the agent form, shows the upload popup when files are waiting
  and then opens a result modal with an OK icon, an **Accept** button and the
  upload summary (or the per-file failures), so success is not reported only in
  a form that is about to close.
- Answers show a collapsed **Sources (N)** block (`web/js/sources.js`) with
  links to the original, the chunk number, the similarity and a `Markdown`
  button that opens the retrieved chunk rendered in the same preview modal.
  Refusals get a muted style with the closest match and no token counts.
- Destructive actions and the agent switch confirmation use an in-app native
  `<dialog>` (`web/js/confirm.js`) instead of `window.confirm`: the danger icon
  and button are red for deletion, the switch uses the accent color, focus starts
  on **Cancel**, and Escape or a backdrop click cancels.
- The agent strip, the selector and the empty state report the document count
  and the "no documents yet" hint; the inspector labels the collapsed prompt
  block `Retrieved context · N chunks` and the context summary says it includes
  retrieved context.
- The legacy single-document UI and API (`PUT`/`DELETE
  /api/agents/{id}/document`), `MAX_DOCUMENT_CHARS`, `max_document_chars`, the
  `DocumentInput` schema and the corresponding columns and store methods were
  removed. Existing databases drop the retired columns on first use.

## Stage 16 decisions

| Decision | Rationale |
| --- | --- |
| One upload request per file | The endpoint takes one file, each file gets its own status and one bad file does not cancel the rest. |
| Files wait for Save | The same flow creates or updates the agent, then opens the progress popup. |
| Delete one document by `source` | The chunks are filterable by `source`; the document row and files go with it. |
| Reach for Chroma in the adapter | The vendored library has no delete operation, so `vectors.py` uses the wrapped collection and keeps Chroma knowledge in one module. |
| Close the form before uploads | The progress and result popups are separate from the form and cannot be buried under the agent dialog. |
| Client checks with server knowledge | `/api/config` provides the extensions and size limit, so the UI and the server stay aligned. |
| Links only for `/static/` URLs | Titles and filenames are data; a crafted URL must never become a navigation target. |
| Sources and refusal rendered from the event | The answer and its provenance stay in sync, even when the model fails later. |
| Upload progress in a modal | Long queues no longer grow the agent form or add a second scrollbar. |
| Cancel remaining, not the file in flight | An aborted HTTP request does not reliably stop a sync ingestion handler; only queued files are cancelled and the UI stays truthful. |
| Markdown previews in a modal | Documents and chunks are read in context without leaving the page or opening a new tab. |
| One scroll container per surface | The agent dialog, the upload popup, the preview modal and the chat each keep a single scrollbar; the stacked layout lets the page scroll instead. |
| Drop columns instead of keeping them | Stage 16 retires the single-document feature; leaving dead columns and code would confuse the schema. |

## Planned changes

- Stage 17: calibration, Docker end to end and hardening.
