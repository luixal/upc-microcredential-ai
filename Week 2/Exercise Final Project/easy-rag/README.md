# Easy RAG

Easy RAG is a small ChatGPT-like web app, with agents that answer from your
documents, plus a FastAPI API layer that sits between the web UI and any
OpenAI-compatible model server (Ollama by default).

The project is built stage by stage. **Current state (stage 16):** agents carry
their own retrieval and chunking settings and a document registry, several
documents can be dragged or chosen at once, and chat with an agent answers from
the retrieved chunks with a sources panel, refusing honestly when nothing is
relevant. The composer has a model picker fed by the model server's catalogue,
the UI keeps the conversation in memory and sends the whole history with every
request, a details sidebar shows token counters and the request/response log,
images can be attached, and assistant replies are rendered as Markdown. The
sidebar shows the prompt actually sent to the model.

## RAG features

- **Agents:** per-agent retrieval and chunking settings, plus any number of
  documents.
- **Ingestion:** drop several files at once; they wait for **Save**, then upload
  one by one in a progress popup with **Cancel remaining**.
- **Documents:** the list shows chunk count, strategy and date; `Markdown` opens
  rendered in a modal, and each document has a trash button to delete it on its
  own.
- **Answers:** top-K retrieval above the threshold, a collapsible Sources panel
  with links and similarities, and a rendered Markdown preview of each retrieved
  chunk.
- **Refusal:** when nothing is relevant, the assistant refuses without calling
  the model and shows the closest match.
- **Feedback:** an in-app result modal after saving, and in-app confirmation
  dialogs for deletions and switching agents.

## Requirements

- Python 3.12+ (the Docker image uses `python:3.12-slim`)
- Docker with Compose v2 (optional, for the container workflow)

## Quickstart with Docker

```bash
cp .env.example .env   # optional: the app also runs with built-in defaults
docker compose up --build
```

The published port follows `PORT` from `.env` (default `8000`). The image runs
uvicorn as the non-root user `easyrag`.

> **Troubleshooting:** if the container logs look healthy but the browser shows
> nothing, check that `PORT` is not a port browsers block. Chrome and Firefox
> refuse a list of "unsafe" ports (e.g. `6666`, `6000`, `10080`) with
> `ERR_UNSAFE_PORT` before any request reaches Docker. Use a port such as `8000`
> or `8888`. Also make sure `docker compose config` shows the same port on both
> sides of the mapping.


## Local development

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e libs/collections-manager   # vendored course utility, installed first
pip install -e ".[dev]"
cp .env.example .env
```

With `uv`, the path dependency is resolved automatically: `uv pip install -e ".[dev]"`.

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
(or send `model` explicitly to the API). The UI keeps the whole current
conversation and sends it with every request.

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

`GET /api/config` exposes the public settings the UI needs: request limits,
default model and prompt template, allowed upload types and size, and the
global chunking and retrieval defaults. The API rejects requests above the
limits with `422` and a clear message; the UI trims the oldest messages (never
starting the context with an assistant message) and shows a notice when it
does.

### Models

`GET /api/models` proxies the model server's catalogue:

```json
{"models": [{"id": "llama3", "running": true}, {"id": "qwen2", "running": false}]}
```

The model picker at the right end of the composer starts a new chat with the
**last model you used**, remembered in the browser (`localStorage`) so it
survives reloads and restarts; it overrides `DEFAULT_MODEL`, which is only used
the first time or when that model no longer exists. The selection is kept for
the rest of the conversation. On
Ollama, models loaded in memory get a green dot (best effort through `/api/ps`);
other OpenAI-compatible servers simply report every model as not running. The
catalogue is refetched after every reply, so the dots reflect the model that
was just used.

### Prompt history

Press Up in the message box to walk back through the prompts you sent, and Down
to move forward again. It works even when you have a draft: the draft is kept
and comes back after the newest prompt, and when there was no draft you land on
an empty box. Editing a recalled prompt turns it into the new draft. The history
lives in memory for the current page only, but survives **New chat**.

### Images

The picture button at the left of the composer (or dropping files onto the
conversation) attaches up to four images to the next message. They are sent as
OpenAI `image_url` content parts using base64 data URLs; large images are
downscaled in the browser (max 1400 px, JPEG) to keep payloads small.

`GET /api/models` also reports `supports_images`. When Ollama's `/api/show`
reports that the selected model has no `vision` capability, the image button is
disabled; when capabilities cannot be determined it stays enabled and the model
server decides. `MAX_MESSAGE_CHARS` applies to text parts only.

### Markdown

Assistant replies are rendered as Markdown: headings, lists, tables, quotes,
links and fenced code blocks (with a copy button). The renderer is
dependency-free, escapes raw HTML and only links `http(s)`/`mailto` URLs, so the
model cannot inject markup. User messages stay plain text.

The **details** sidebar can be collapsed and resized. It keeps the cumulative
input/output token counters and the context summary (message count and
character size) fixed at the top, with a scrolling log of the chat traffic
below. Each entry is collapsible — the newest starts expanded — and shows the
request body plus, once the reply finishes, a normalized response JSON (status,
model, message, usage, duration and error when applicable), both syntax
highlighted. Each assistant reply shows its input/output tokens, response time
and the model that generated it; token counts come from the server when it
reports usage and are marked `~` when estimated.

## Retrieval

Agents answer from their own collection of documents (RAG):

- embeddings come from any OpenAI-compatible `/embeddings` endpoint: `EMBED_MODEL`
  (default `nomic-embed-text`), `EMBEDDINGS_API_URL` and `EMBEDDINGS_API_KEY`,
  falling back to the chat server URL and key when empty;
- uploaded documents and their Markdown versions live under `DATA_DIR/static`,
  served at `/static` with safe headers (HTML, SVG and XML are attachments);
- the vector store lives in `DATA_DIR/collections`, one collection per agent;
- chunking and retrieval have global defaults (`CHUNK_*` and `RETRIEVAL_*` in the
  table above) that each agent can override: strategy, size, overlap, heading
  level, top-K and threshold. `GET /api/config` publishes both sets of defaults,
  and the agent API stores the effective values per agent; the embedding model of
  an agent is fixed when it is created.

Deleting a document removes its row, its stored files and its chunks; deleting
an agent also removes its document rows, collection and uploaded files.

Pull the embedding model on the model server:

```bash
ollama pull nomic-embed-text
```

The UI uploads several files at once and chat retrieves the relevant chunks
with their sources. See [`docs/ingestion-retrieval-flow.png`](docs/ingestion-retrieval-flow.png)
for the full ingestion and retrieval flow.

## Agents API

An agent has a name, a system prompt, a prompt template with two gaps
(`{context}` and `{user_input}`), retrieval and chunking settings, and any number
of ingested documents. Agents are stored in a SQLite database (`agents.db` inside
`DATA_DIR`).

```bash
curl -X POST http://localhost:8000/api/agents \
  -H "Content-Type: application/json" \
  -d '{"name":"Robot expert","system_prompt":"Answer about the robot company.",
       "prompt_template":"Context:\n{context}\n\nQuestion: {user_input}",
       "chunk_strategy":"chars","chunk_size":800,"chunk_overlap":100,
       "top_k":4,"threshold":0.55}'
curl http://localhost:8000/api/agents          # list, newest first
curl http://localhost:8000/api/agents/<id>     # one agent
curl -X PUT http://localhost:8000/api/agents/<id> -H "Content-Type: application/json" -d '{...}'
curl -X DELETE http://localhost:8000/api/agents/<id>
```

A template without both `{context}` and `{user_input}` is rejected with `422`;
unknown ids return `404`. The retrieval settings are optional: omitted values take
the global defaults, `chunk_overlap` must be smaller than `chunk_size`, and the
agent's `embed_model` is fixed when it is created. The document text is never
returned by the API.
`GET /api/config` exposes `default_prompt_template` (the starting template for
new agents), the global chunking and retrieval defaults, and the upload limits
the UI validates against.

### Documents

```bash
curl -X POST http://localhost:8000/api/agents/<id>/documents \
  -F "file=@notes.pdf"
curl http://localhost:8000/api/agents/<id>/documents   # list, newest first
curl -X DELETE http://localhost:8000/api/agents/<id>/documents/<document_id>
```

Each upload is converted to Markdown with markitdown (`.pdf`, `.docx`, `.pptx`,
`.xlsx`, `.html`, `.txt`, `.md`, `.csv`), the original and the Markdown are stored
under `DATA_DIR/static` and linked, and the text is chunked with the agent's
chunking settings and inserted into its collection with its provenance
(document, title, chunk number, similarity later, and the chunking parameters).

Limits: `MAX_UPLOAD_MB` per file and `MAX_CHUNKS_PER_DOCUMENT` per document.
Errors are `415` (unsupported type), `413` (too large), `422` (empty, no text or
too many chunks) and `502`/`504` when the embeddings server fails. The chunks are
embedded in one batch before anything is inserted, so an embeddings failure
leaves no half-ingested document. Deleting a document removes its row, its
stored original and Markdown, and its chunks; unknown documents return `404`.

### Chatting with an agent

Add `agent_id` to `POST /api/chat/stream` (or `/api/chat`). The server embeds
your question with the agent's embedding model, retrieves the top-K chunks above
the agent's similarity threshold, and sends the agent's system prompt, your
earlier messages as they are and the last user message replaced by the template:
`{context}` becomes those chunks (each with its title, chunk number and
similarity) and `{user_input}` your question. Only the retrieved chunks travel,
so `prompt_tokens` stays small however many documents the agent has.

```bash
curl -N -X POST http://localhost:8000/api/chat/stream \
  -H "Content-Type: application/json" \
  -d '{"agent_id":"<id>","messages":[{"role":"user","content":"Who is the CEO?"}]}'
```

The stream starts with a `sources` event and, when answering, a `prompt` event:

```
data: {"type":"sources","refused":false,"top_k":4,"threshold":0.55,
       "chunks":[{"n":1,"title":"Robotland","doc_url":"/static/...","md_url":"...",
                  "chunk_number":0,"similarity":0.61,"text":"..."}],
       "closest":{"title":"Robotland","chunk_number":0,"similarity":0.61}}

data: {"type":"prompt","messages":[...],"context":{"start":0,"end":0}}
```

`context.start`/`context.end` mark the retrieved context block in the last
message. When no chunk passes the threshold the assistant **refuses without
calling the model**: the stream is `sources` (`"refused": true`, empty `chunks`,
the best `closest` hit), one `delta` with
`I do not know: nothing in this agent's documents is relevant to your question.`
and `done`. `/api/chat` returns the same text and a `sources` object.

Unknown agents return `404`, agents without documents `409`, and image messages
`422`. Ollama's default context window is small (about 4096 tokens); retrieval
keeps the prompt small, but raise `num_ctx` if your chunks are large.

With Docker Compose the database lives in the named volume `easy-rag-data`
(mounted at `/app/data`), so agents survive rebuilds and `docker compose down`.
`docker compose down -v` deletes them.

### Agents in the UI

The header has an **Agent** selector (default "No agent") and a **Manage agents**
button. The dialog lists agents and lets you create, edit and delete them.

- **Retrieval and chunking:** `Top K`, `Similarity threshold`, `Chunking
  strategy`, `Chunk size`, `Chunk overlap` and `Heading level`, prefilled with
  the global defaults for a new agent and with its saved values for an existing
  one. The heading level is disabled for the `chars` strategy, validation
  mirrors the server, and old documents keep the settings they were ingested
  with.
- **Documents:** drag several files onto the dashed area or click it (Enter or
  Space also work) to open the multi-file chooser. Each file is checked for its
  extension and size and uploaded in its own request. A popup shows the live
  status (`Queued`, `Ingesting…`, `Done · N chunks`, or the error) and offers
  **Cancel remaining**; the file already in flight is allowed to finish, so the
  page never claims to have stopped something the server may already be
  ingesting. Files wait for **Save**, which closes the dialog and starts the
  uploads. The saved list shows only the ingested files: name (link to the
  original), a `Markdown` button that opens the rendered Markdown in a modal,
  the chunk count, the strategy and the date, plus a trash button to delete
  that document on its own. Deleting a document or the agent asks for
  confirmation in the app's own dialog; deleting the agent also deletes all
  its documents.

Saving an agent closes the dialog. If files were waiting, the upload popup runs
first and then a result modal confirms `Agent "X" was saved successfully.` with
an OK icon and an **Accept** button; upload failures or a cancellation are
listed in the same modal.

Picking an agent starts a new chat (asking first if one is in progress) and shows
a strip with the agent and its document count. Messages then include `agent_id`,
so the server retrieves the relevant chunks and fills the template with them.
Under an answer, **Sources (N)** lists each chunk with its title (link to the
original), a `Markdown` button that opens that retrieved chunk rendered in a
modal, the chunk number and the similarity. When nothing is relevant the answer
is a muted refusal with the closest match and no token counts. Images are
disabled while an agent is active, and a reload starts with "No agent".

### Prompt inspector

When you chat with an agent, the first sidebar block of each query is **Prompt
sent** instead of the raw request: the system prompt, your earlier turns and the
filled template, in the order they went to the model. The retrieved context is
collapsed into a `Retrieved context · N chunks` panel that you can expand, and
**Copy prompt** copies the whole thing as plain text. Each entry also shows a `prompt_tokens: N` chip
(`~` when estimated), and the context summary reports the real size, for example
`Sending 5 messages · 2.3 kB · includes retrieved context`. Chats without an
agent keep the plain JSON request.

### Try it

1. Create an agent in **Manage agents**, drop a few documents and save.
2. Ask something one document answers: the reply uses it and **Sources** points
   to that document.
3. Ask something none of them covers, such as a recipe: the answer is the
   refusal with the closest match. Lower `Top K` or raise the threshold to see
   the sources change on the next question.
4. Keep asking, with shorter and shorter questions, and watch `prompt_tokens`:
   it stays low and roughly constant because only the retrieved chunks are sent,
   not the whole documents.

## Tests

```bash
pytest
```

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
| `EMBED_MODEL` | Embedding model used for retrieval | `nomic-embed-text` |
| `EMBEDDINGS_API_URL` | Embeddings endpoint base URL (empty = `MODELS_API_URL`) | _(empty)_ |
| `EMBEDDINGS_API_KEY` | Embeddings API key (empty = `MODELS_API_KEY`) | _(empty)_ |
| `CHUNK_STRATEGY` | Chunking strategy for new documents (`chars` or `sections`) | `chars` |
| `CHUNK_SIZE` | Chunk size in characters (or section size) | `800` |
| `CHUNK_OVERLAP` | Shared characters between consecutive chunks | `100` |
| `CHUNK_HEADING_LEVEL` | Heading level used by the `sections` strategy | `2` |
| `RETRIEVAL_TOP_K` | Maximum chunks retrieved per question | `4` |
| `RETRIEVAL_THRESHOLD` | Minimum cosine similarity for a chunk to be used | `0.55` |
| `MAX_MESSAGES` | Maximum number of messages per request | `50` |
| `MAX_MESSAGE_CHARS` | Maximum length of a single message in characters | `8000` |
| `DATA_DIR` | Folder for persistent data (SQLite database with the agents) | `./data` |
| `MAX_UPLOAD_MB` | Maximum size in megabytes of an uploaded document | `20` |
| `MAX_CHUNKS_PER_DOCUMENT` | Maximum number of chunks one document may produce | `500` |
| `HOST` | Interface to listen on | `0.0.0.0` |
| `PORT` | Port to listen on | `8000` |
| `LOG_LEVEL` | Logging level | `info` |

`.env` is git-ignored; never commit real credentials.

## Project layout

```
app/        FastAPI backend (main.py, config.py, schemas.py, prompts.py, routers/, services/)
libs/       vendored course utilities (collections-manager)
web/        index.html, css/, js/ (static frontend)
tests/      pytest tests
docs/       requirements, architecture, roadmap, stages/
```

## Documentation

- `docs/requirements.md` – functional and non-functional requirements
- `docs/architecture.md` – structure and design decisions
- `docs/roadmap.md` – stage list and status
- `docs/stages/` – detailed scope per stage
- `docs/ingestion-retrieval-flow.png` – ingestion and retrieval diagram