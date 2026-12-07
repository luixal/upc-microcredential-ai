# Stage 01 - Skeleton

FastAPI app, `/health`, config via env vars, static `web/` served, Dockerfile + compose, first test

# Stage 01 - Project skeleton

## Goal
A minimal but complete, deployable project: a FastAPI app that starts, reads its
configuration from environment variables, serves a static page and a health
endpoint, and runs in Docker. No chat functionality yet.

Covers: FR-6, NFR-1, NFR-2.

## Scope (in)
- Project structure as described in `docs/requirements.md` (section 8).
- `pyproject.toml` with the runtime dependencies (fastapi, uvicorn, pydantic-settings, httpx)
  and dev dependencies (pytest).
- `app/config.py`: a `Settings` class (pydantic-settings) with all variables from the
  configuration table in `docs/requirements.md`. Only this module reads the environment.
- `app/main.py`: FastAPI app factory, `GET /health` returning `{"status": "ok"}`,
  static files from `web/` mounted at `/`.
- `web/index.html`: a placeholder page with the title "Easy RAG" and a short "It works" message,
  plus empty `web/css/style.css` and `web/js/app.js` linked from the page.
- Logging configured from `LOG_LEVEL`.
- `Dockerfile`: python 3.12 slim, non-root user, runs uvicorn on `HOST`/`PORT`.
- `docker-compose.yml`: one service, `env_file: .env`, port mapping based on `PORT`.
- `.env.example` documenting every variable; `.gitignore` (including `.env`).
- `tests/test_health.py`: tests for `/health` and for the settings defaults.
- `README.md` with local run, test and Docker instructions.

## Out of scope
- Any chat endpoint, model server calls or UI beyond the placeholder page.
- Authentication, persistence, streaming.
- Frontend tooling (no npm, no bundlers).

## Tasks
1. Create the folder structure and `pyproject.toml`.
2. Implement `app/config.py` and a test for default values and for overriding via env vars.
3. Implement `app/main.py` with `/health` and static file serving.
4. Add the placeholder frontend files in `web/`.
5. Write the `Dockerfile` and `docker-compose.yml`.
6. Write `.env.example`, `.gitignore` and `README.md`.
7. Update `docs/architecture.md` with the structure and decisions taken, and mark
   stage 01 as `done` in `docs/roadmap.md`.

## Acceptance criteria
- `pip install -e ".[dev]"` (or the equivalent in `pyproject.toml`) succeeds in a clean virtualenv.
- `pytest` passes.
- `uvicorn app.main:app` starts and:
  - `curl http://localhost:8000/health` returns `{"status":"ok"}` with HTTP 200.
  - `http://localhost:8000/` shows the placeholder page.
- With `PORT=9000` set, the app listens on 9000 (no hardcoded port anywhere).
- `docker compose up --build` from a clean checkout starts the app and the same two checks pass.
- The container process does not run as root.
- `grep -rn "os.environ\|getenv" app/` only matches `app/config.py` (if at all).
- `.env` is git-ignored and `.env.example` lists every variable in `docs/requirements.md`.

## Notes for the agent
- Keep it minimal; do not add dependencies or features that later stages will need.
- Prefer an `create_app()` factory in `app/main.py` so tests can build the app cleanly.
- Write all code, comments and UI text in English.