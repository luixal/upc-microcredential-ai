# YACGPT - Roadmap

Stages are implemented in order. Each stage must leave the project in a working,
deployable state. Detailed scope and acceptance criteria live in `docs/stages/`.

Status values: `todo` | `in progress` | `done`

| # | Stage | Summary | Requirements | Status |
| --- | --- | --- | --- | --- |
| 01 | Project skeleton | FastAPI app, `/health`, config via env vars, static `web/` served, Dockerfile + compose, first test | FR-7, NFR-1, NFR-2 | done |
| 02 | Basic chat (no streaming) | `POST /api/chat` proxies to the model server; minimal UI with input box and reply | FR-1, FR-4, FR-6 | done |
| 03 | Streaming | SSE streaming from API to UI, token-by-token rendering, stop button | FR-2, NFR-4 | todo |
| 04 | Conversation context | UI keeps the history of the current chat and sends it with each request; "New chat" button | FR-3 | todo |
| 05 | Model selection | `GET /api/models` proxied from the model server; model dropdown in the UI; `DEFAULT_MODEL` env var | FR-5 | todo |
| 06 | UI polish | Markdown and code block rendering, responsive layout, loading and error states | NFR-5 | todo |
| 07 | Hardening | Better error messages, timeouts, logging, README with deployment instructions | NFR-2, NFR-5 | todo |

## Ideas for later (not scheduled)
- Persistent chat history (SQLite) and multiple conversations
- User authentication
- System prompts / personas
- File uploads
- Conversation export

## Rules
- Do not start a stage until the previous one is `done` (see the definition of done in `docs/requirements.md`).
- Do not implement items from "Ideas for later" unless asked.
- When a stage is finished, update its status here and record any design decision in `docs/architecture.md`.