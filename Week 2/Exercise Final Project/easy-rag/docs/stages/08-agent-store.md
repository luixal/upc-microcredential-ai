# Stage 08 - Agent store and CRUD

## Goal
Introduce **agents**: a name, a system prompt, a prompt template with `{context}` and
`{user_input}` gaps, and (in stage 09) one text document. This stage only adds persistent
storage and the CRUD API. Chatting with agents comes in stage 09, the UI in stage 10.

Covers: FR-8 (new: agents).

## Scope (in)
- `app/config.py`, `.env.example`, `docker-compose.yml`, `docs/requirements.md`: new env var
  `DATA_DIR` (default `./data`), the folder holding the SQLite file `agents.db`.
- `app/services/agents.py`: `AgentStore` built on the standard-library `sqlite3` (no new dependency).
  - Creates the table on startup (`CREATE TABLE IF NOT EXISTS`) and the data folder if missing.
  - Table `agents`: `id` (uuid4 hex), `name`, `system_prompt`, `prompt_template`, `document_name`
    (nullable), `document_text` (nullable), `created_at`, `updated_at` (ISO 8601 UTC).
  - One short-lived connection per operation; no business logic in route handlers.
  - Provided through a dependency `get_agent_store` in `app/dependencies.py` so tests can inject a
    store pointing at a temporary folder.
- `app/schemas.py`: agent schemas.
  - Input: `name` (1-100 chars), `system_prompt` (1-4000), `prompt_template` (1-8000).
  - The template must contain both `{context}` and `{user_input}`; otherwise 422 with a clear message.
  - Output (`AgentSummary`): `id`, `name`, `document_name`, `document_chars`, `created_at`, `updated_at`.
    Output (`AgentDetail`) adds `system_prompt` and `prompt_template`. The document text is **never**
    returned by the API.
- `app/routers/agents.py` (sync handlers so FastAPI runs them in its thread pool):
  - `GET /api/agents` -> list of `AgentSummary`, newest first.
  - `POST /api/agents` -> 201 with `AgentDetail`.
  - `GET /api/agents/{id}` -> `AgentDetail`; 404 if unknown.
  - `PUT /api/agents/{id}` -> replaces name, system prompt and template; keeps the document; 404 if unknown.
  - `DELETE /api/agents/{id}` -> 204; 404 if unknown.
- `GET /api/config` also returns `default_prompt_template`, the template from the exercise:
  ```
  Use only the information in the context below to answer the question.
  If the answer is not in the context, say that you do not know.

  Context:
  ----
  {context}
  ----

  Question: {user_input}
  ```
  The constant lives in one place in `app/` (not duplicated in the frontend).
- Docker: the image creates `/app/data` owned by the non-root user; compose mounts a named volume
  `easy-rag-data:/app/data`. `data/` is added to `.gitignore` and `.dockerignore`.
- Tests with a temporary database (no real data folder touched) and docs updates.

## Out of scope
- Document upload and chatting with an agent (stage 09).
- Any frontend change (stage 10).
- Users, ownership or sharing of agents; multiple documents per agent.
- Import/export of agents.

## Tasks
1. Add stages 08-11 to `docs/roadmap.md` as `todo` and FR-8 to `docs/requirements.md`.
2. Add `DATA_DIR` to config, `.env.example`, compose and the requirements table.
3. Implement `AgentStore` and the `get_agent_store` dependency.
4. Add the schemas, the template validation and the router; register it in `create_app()`.
5. Expose `default_prompt_template` in `GET /api/config`.
6. Dockerfile, compose volume, `.gitignore`, `.dockerignore`.
7. Write tests; update `README.md` and `docs/architecture.md`; mark the stage `done`.

## Acceptance criteria
- `pytest` passes and includes tests for:
  - create, list, get, update and delete an agent,
  - 404 for unknown ids on get, update and delete,
  - 422 for an empty name, an empty system prompt, and a template missing `{context}` or `{user_input}`,
  - agents persist when a new `AgentStore` opens the same folder,
  - update keeps the document fields untouched,
  - list and detail responses never contain document text,
  - `GET /api/config` returns `default_prompt_template` with both placeholders and still no secrets.
- With the app running locally, an agent created through `curl` is still there after restarting uvicorn.
- With Docker, agents survive `docker compose down && docker compose up`, and the container still runs
  as a non-root user that can write to `/app/data`.
- `grep -rn "os.environ\|getenv" app/` still only matches `app/config.py`.
- Stage 02-07 tests still pass.

## Notes for the agent
- Do not add dependencies; `sqlite3` is in the standard library.
- Keep SQL in the store module only. Use parameterised queries, never string formatting.
- Do not implement document upload or chat changes here.
- Write all code, comments and UI text in English.