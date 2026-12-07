# Easy RAG

ChatGPT-like web app with agents that answer from your documents (RAG), plus an
API layer between a web UI and any OpenAI-compatible server (Ollama by default).
Built incrementally, stage by stage. It started as a copy of the YACGPT project
(stages 01-11 are inherited from it).

## Stack and constraints
- Python 3.14, FastAPI, uvicorn. Frontend: plain HTML + CSS + vanilla JS (no UI framework).
- Everything configurable via environment variables (models server URL, API key,
  port, etc. propose others you thing would fit), read only in `app/config.py`. Document each one in `.env.example`.
- Deployed with Docker (`Dockerfile` + `docker-compose.yml`).
- All code, comments, commit messages and UI text in English.

## Conventions
- Type hints everywhere; small modules; no business logic in route handlers.
- Never hardcode URLs, credentials or ports. Never commit `.env`.
- Add dependencies to `pyproject.toml` only when really needed.

## Workflow
- Read `docs/requirements.md` and `docs/architecture.md` before starting any stage.
- Current work is described in `docs/stages/`; implement only the stage I ask for.
- Do not implement features from future stages.
- When a stage is done: update `docs/architecture.md` if the design changed and mark the stage as done in `docs/roadmap.md`.

## Commands
- Run locally: `uvicorn app.main:app --reload`
- Docker: `docker compose up --build`