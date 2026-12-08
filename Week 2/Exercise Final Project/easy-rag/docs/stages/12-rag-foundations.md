# Stage 12 - RAG foundations

## Goal
Lay the groundwork for retrieval-augmented generation without changing what the user sees: the course's
`collections-manager` as a dependency, our own embedding client, a single adapter module that is the only place
that knows about the vector store, and a `/static` area for uploaded documents.

Covers: FR-10, FR-11 (groundwork).

## Scope (in)
- **Dependency:** `collections-manager` as a path dependency on `libs/collections-manager` (the vendored copy of
  the course utility; keep its license header and `README.md`, and do not modify it).
  - The project must install from a clean checkout both locally and in Docker (the Dockerfile copies `libs/`
    and installs it before the app). Decide one documented install path (`uv sync` or `pip`) and update the README.
  - `libs/collections-manager` is committed with the project; `.dockerignore` must not exclude it.
- **Configuration** (`app/config.py`, `.env.example`, `docker-compose.yml`, `docs/requirements.md`, README table):
  - `EMBED_MODEL` (default `nomic-embed-text`);
  - `EMBEDDINGS_API_URL` (default empty = use `MODELS_API_URL`);
  - `EMBEDDINGS_API_KEY` (default empty = use `MODELS_API_KEY`).
- `app/services/embeddings.py`: a synchronous client for the OpenAI-compatible `POST {base}/embeddings` (httpx).
  - `embed(model, texts) -> list[list[float]]`, vectors in the same order as the texts.
  - `Authorization: Bearer ...` only when a key is set; uses `REQUEST_TIMEOUT`.
  - Failures raise `EmbeddingError` with a status and an English message: unreachable -> 502
    (`Could not reach the embeddings server.`), timeout -> 504, 401/403 -> 502 (credentials rejected), model not
    found -> 502 (`The embedding model '<name>' is not available on the server.`), other errors -> 502.
  - It is converted to JSON errors like `ModelServerError` and never logs keys or text.
- `app/services/vectors.py`: the **only** module that imports `collections_manager` (and so `chromadb`).
  - One persistent collection per agent in `DATA_DIR/collections/<agent_id>/`, cosine metric, opened lazily and
    cached per agent (with a lock).
  - The embedding function is built from `embed()` with the model given by the caller (one model per collection).
  - Typed API: `open_collection(agent_id, embed_model)`, `add_chunk(collection, text, metadata)` (raises on a
    failed insert), `search(collection, text, top_k, threshold=None)` returning dataclass hits
    (`text`, `metadata`, `similarity`), `count(collection)` and `destroy(agent_id)`.
  - `destroy` releases the cached handle (and Chroma's shared client cache for that folder) and removes the
    agent's folder, so no delete API is needed.
- **Static files:** `DATA_DIR/static` is mounted at `/static` (before the web mount), with `check_dir=False` so the
  app still starts without touching the disk; folders are created on first upload.
  - Always send `X-Content-Type-Options: nosniff`.
  - Files that can run script in our origin (`.html`, `.htm`, `.svg`, `.xhtml`, `.xml`) are served with
    `Content-Disposition: attachment`; everything else is inline. Markdown is served as `text/plain; charset=utf-8`.
  - Path traversal returns 404.
- **Tests:** a deterministic fake embedder (hashed bag of words, normalised) in `tests/conftest.py`, so no test
  needs Ollama. Cover the embeddings client (`httpx.MockTransport`), the adapter and the static mount.
- **Docs:** realign `docs/roadmap.md` (stages 12-17, replacing the old stage 12 "Hardening"), add FR-10 to FR-13 to
  `docs/requirements.md` and reword FR-8, update `docs/architecture.md`, `README.md` (including
  `ollama pull nomic-embed-text`) and `CHANGELOG.md`.
  - FR-10: documents are ingested into a per-agent collection.
  - FR-11: chat is grounded on retrieved chunks, shown with their provenance.
  - FR-12: the assistant refuses honestly when nothing is relevant.
  - FR-13: retrieval and chunking are configurable globally and per agent.

## Out of scope
- Converting or chunking documents, the upload API, retrieval in chat, UI changes (stages 13-16).
- Changing the existing single-document agents (they keep working until stage 16).

## Tasks
1. Add the dependency, make local and Docker installs work, and document the install path.
2. Add the three embedding variables everywhere they must be documented.
3. Implement `embeddings.py` and `vectors.py`.
4. Mount `/static` with the safety headers.
5. Add the fake embedder fixture and the tests.
6. Update the roadmap, requirements, architecture, README and changelog; mark the stage `done`.

## Acceptance criteria
- `pytest` passes and includes tests for:
  - embeddings: order, auth header only with a key, fallback to the chat URL/key, unreachable, timeout, 401, missing model;
  - adapter: insert then search ranks the closest chunk first; threshold filtering; `top_k`; persistence after reopening;
    `destroy` removes the folder and a new collection can then be created for the same agent;
  - static: a file is served, `nosniff` is present, HTML is an attachment, `.md` is plain text, `..` is rejected,
    and building the app creates no folders.
- `grep -rn "collections_manager\|chromadb" app/` only matches `app/services/vectors.py`.
- `grep -rn "os.environ\|getenv" app/` only matches `app/config.py`.
- `docker compose up --build` works from a clean checkout and the app can import the vector store inside the container.
- Manual check with Ollama: `embed("nomic-embed-text", ["hello"])` returns one vector (768 numbers).
- All earlier features (chat, agents, prompt inspector) behave as before.

## Notes for the agent
- Everything user-facing and every variable, field and label is in English.
- Pass our own embedding function: the library's default one reads its own environment variables.
- One embedding model per collection: the model name is stored with the agent in stage 13.
- Do not implement ingestion, chunking or chat changes here.
- Write all code, comments and UI text in English.
