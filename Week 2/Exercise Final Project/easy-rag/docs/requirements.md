# Easy RAG - Requirements

Easy RAG: a simple ChatGPT-like web app, with agents that answer from your
documents, plus an API layer that sits between a web UI and any
OpenAI-compatible model server (Ollama by default).
The project is incremental: each stage in `docs/roadmap.md` adds features on top
of a working system.

## 1. Goals
- Provide a chat web UI backed by a FastAPI service.
- The API talks to any OpenAI-compatible server (Ollama, vLLM, OpenRouter, OpenAI...),
  so switching backends only requires changing environment variables.
- Be easy to run and deploy: one `docker compose up` and it works.
- Stay small, readable and easy to extend stage by stage.

## 2. Non-goals (for now)
- No frontend framework or build step (no React/Vue/npm toolchain).
- No multi-tenant SaaS features (billing, orgs, etc.).
- No training or fine-tuning of models.
- Anything not listed in the current stage file is out of scope.

## 3. Tech stack (mandatory)
| Area | Choice |
| --- | --- |
| Language | Python 3.12 |
| API | FastAPI + uvicorn |
| HTTP client to model server | `httpx` (async) or the official `openai` SDK |
| Frontend | HTML + CSS + vanilla JavaScript (served as static files by FastAPI) |
| Config | Environment variables, loaded with `pydantic-settings` |
| Packaging | `pyproject.toml` |
| Deployment | Docker (`Dockerfile` + `docker-compose.yml`) |

## 4. Functional requirements
Baseline (stage details live in `docs/stages/`):

- **FR-1** The user can type a message in the web UI and receive a model reply.
- **FR-2** Replies are streamed token by token to the UI (Server-Sent Events).
- **FR-3** The UI keeps the conversation history of the current chat and sends it
  as context with each request.
- **FR-4** The API exposes a chat endpoint that accepts messages in OpenAI chat
  format and forwards them to the configured model server.
- **FR-5** The API exposes the list of available models (proxied from the model
  server) and the UI lets the user select one.
- **FR-6** Errors from the model server (unreachable, auth failure, timeout) are
  reported to the UI with a clear message; the app must not crash.
- **FR-7** A health endpoint (`GET /health`) reports that the service is up.
- **FR-8** The user can create agents (a name, a system prompt and a prompt template
  with `{context}` and `{user_input}` gaps) and chat with them; each agent has a
  collection of documents (FR-10) and is stored persistently on the server.
- **FR-9** The user can attach images to a message when the selected model supports them.
- **FR-10** The user can upload several documents to an agent; they are converted to
  Markdown, chunked and stored as embeddings in the agent's collection.
- **FR-11** An agent's answers are grounded on the chunks retrieved for the question,
  and the reply shows the sources with a link to the original documents.
- **FR-12** When no retrieved chunk is relevant enough, the assistant says it does not
  know instead of inventing an answer.
- **FR-13** Chunking and retrieval (strategy, size, overlap, heading level, top-K and
  threshold) can be set globally through environment variables and overridden per agent.

Planned for later stages (do not implement until requested): persistent chat
history, multiple conversations, user authentication.

## 5. Non-functional requirements
- **NFR-1 Configurability**: nothing environment-specific is hardcoded. All settings
  come from environment variables, read only in `app/config.py`.
- **NFR-2 Security**: secrets are never committed or logged; `.env` is git-ignored;
  `.env.example` documents every variable with safe placeholder values.
- **NFR-3 Compatibility**: works with any server implementing the OpenAI
  `/v1/chat/completions` and `/v1/models` endpoints.
- **NFR-4 Responsiveness**: the first token should reach the UI as soon as the model
  server emits it (no buffering of the full response).
- **NFR-5 Language**: all code, comments, commit messages and UI text in English.
- **NFR-6 Browser support**: current versions of Chrome, Firefox and Safari; usable
  on mobile screens.

## 6. Configuration (environment variables)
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
| `MAX_DOCUMENT_CHARS` | Maximum size in characters of an agent's document | `50000` |
| `MAX_UPLOAD_MB` | Maximum size in megabytes of an uploaded document | `20` |
| `MAX_CHUNKS_PER_DOCUMENT` | Maximum number of chunks one document may produce | `500` |
| `HOST` | Interface to listen on | `0.0.0.0` |
| `PORT` | Port to listen on | `8000` |
| `LOG_LEVEL` | Logging level | `info` |

Every new variable must be added to `app/config.py`, `.env.example`, this table and
`docker-compose.yml`.

## 7. Deployment requirements
- A `Dockerfile` builds a slim image running uvicorn as a non-root user.
- `docker-compose.yml` runs the app, passing configuration via `env_file` / `environment`.
- The container must be able to reach the model server (e.g. a host running Ollama);
  document how in the README.
- `docker compose up --build` must be enough to get a working app.

## 8. Project layout
```
app/        FastAPI backend (main.py, config.py, routers/, services/)
web/        index.html, css/, js/ (static frontend)
tests/      pytest tests
docs/       requirements, architecture, roadmap, stages/
```

## 9. Definition of done (for every stage)
- Acceptance criteria in the stage file are met.
- `pytest` passes.
- `docker compose up --build` works from a clean checkout.
- `.env.example`, README and `docs/architecture.md` are up to date.
- The stage is marked as done in `docs/roadmap.md`.