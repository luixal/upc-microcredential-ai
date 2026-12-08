# Stage 13 - Agent RAG settings and documents model

## Goal
Agents get their own retrieval and chunking settings (defaulting to environment variables), a record of their
documents, and a clean delete that removes everything they own. No ingestion or retrieval yet.

Covers: FR-13.

## Scope (in)
- **Global defaults** (`app/config.py`, `.env.example`, `docker-compose.yml`, `docs/requirements.md`, README table),
  validated at startup with a clear error:
  - `CHUNK_STRATEGY` (`chars` | `sections`, default `chars`);
  - `CHUNK_SIZE` (default `800`, at least 100);
  - `CHUNK_OVERLAP` (default `100`, at least 0 and smaller than the size);
  - `CHUNK_HEADING_LEVEL` (default `2`, 1-6; used by `sections`);
  - `RETRIEVAL_TOP_K` (default `4`, 1-20);
  - `RETRIEVAL_THRESHOLD` (default `0.55`, 0-1, minimum cosine similarity).
- **Per-agent settings** in the agents API (`AgentInput`, `AgentDetail`):
  `chunk_strategy`, `chunk_size`, `chunk_overlap`, `chunk_heading_level`, `top_k`, `threshold`.
  - All optional on create: missing values take the global defaults and are stored explicitly.
  - `PUT` replaces them. The same validation rules apply, with English 422 messages
    (for example `chunk_overlap must be smaller than chunk_size`).
  - Chunking settings apply to documents uploaded afterwards; `top_k` and `threshold` apply to the next question.
- `embed_model`: set from `EMBED_MODEL` when the agent is created, returned by the API and **never changed
  afterwards** (it is the model of the agent's collection).
- `GET /api/config` returns `chunking_defaults` (`strategy`, `size`, `overlap`, `heading_level`) and
  `retrieval_defaults` (`top_k`, `threshold`).
- **Documents table** `documents` in the agents database: `id`, `agent_id`, `filename`, `title`, `doc_url`,
  `md_url`, `size_bytes`, `markdown_chars`, `chunk_count`, `chunking_strategy`, `chunking_params`, `embed_model`,
  `ingested_at`. The store gets `add_document`, `list_documents` and `count_documents` (used by stage 14).
  `AgentSummary` gains `document_count`.
- **Schema migration:** additive and idempotent, tracked with `PRAGMA user_version`: new columns are added with
  `ALTER TABLE`, the legacy single-document columns stay untouched until stage 16.
- **Deleting an agent** removes, in this order: its database rows (agent and documents), its vector collection
  (`vectors.destroy`) and its files under `DATA_DIR/static/documents/<agent_id>/`. File and folder removal
  failures are logged and do not fail the request (orphans are harmless).
- Tests with a temporary data folder, and docs updates.

## Out of scope
- Uploading, converting or chunking documents (stage 14); retrieval (stage 15); UI (stage 16).
- Deleting individual documents: documents live and die with their agent.
- Re-chunking existing documents when the chunking settings change.

## Tasks
1. Add the six variables with validation, and expose the defaults in `GET /api/config`.
2. Extend the schemas, the store and the migration with the per-agent settings and `embed_model`.
3. Add the documents table and the store methods; add `document_count` to the summary.
4. Make agent deletion remove collection and files.
5. Write tests; update `README.md` and `docs/architecture.md`; mark the stage `done`.

## Acceptance criteria
- `pytest` passes and includes tests for:
  - default values and environment overrides of the six variables, and rejection of invalid ones;
  - creating an agent without settings stores the global defaults; with settings stores the given values;
  - each invalid value returns 422 (strategy, size, overlap >= size, heading level, top_k, threshold);
  - `PUT` changes the settings but never `embed_model`;
  - `GET /api/config` lists the defaults and still exposes no secrets;
  - the migration upgrades a database created by stage 12 without losing agents, and running it twice is harmless;
  - deleting an agent removes its rows, its collection folder and its static folder, and does not fail when they
    are missing;
  - the old single-document endpoints and chat still work.
- `grep -rn "os.environ\|getenv" app/` still only matches `app/config.py`.
- `docker compose up --build` still works with the new variables passed through compose.

## Notes for the agent
- Every variable, field and label is in English, including `top_k` and `threshold`.
- Keep SQL in the store module and use parameterised queries.
- Do not touch the legacy document endpoints or the chat flow.
- Write all code, comments and UI text in English.
