# Easy RAG - Roadmap

Stages are implemented in order. Each stage must leave the project in a working,
deployable state. Detailed scope and acceptance criteria live in `docs/stages/`.

Status values: `todo` | `in progress` | `done`

| # | Stage | Summary | Requirements | Status |
| --- | --- | --- | --- | --- |
| 01 | Project skeleton | FastAPI app, `/health`, config via env vars, static `web/` served, Dockerfile + compose, first test | FR-7, NFR-1, NFR-2 | done |
| 02 | Basic chat (no streaming) | `POST /api/chat` proxies to the model server; minimal UI with input box and reply | FR-1, FR-4, FR-6 | done |
| 03 | Streaming | SSE streaming from API to UI, token-by-token rendering, stop button | FR-2, NFR-4 | done |
| 04 | Conversation context | UI keeps the history of the current chat and sends it with each request; "New chat" button | FR-3 | done |
| 05 | Model selection | `GET /api/models` proxied from the model server; model dropdown in the UI; `DEFAULT_MODEL` env var | FR-5 | done |
| 06 | Image attachments | Multimodal messages; image button and drag and drop; vision capability detection per model | FR-9 | done |
| 07 | Markdown rendering | Markdown and code block rendering for assistant replies | NFR-5 | done |
| 08 | Agent store and CRUD | SQLite store in `DATA_DIR`; agents CRUD API; `default_prompt_template` in `/api/config` | FR-8 | done |
| 09 | Agent document and chat | Document upload; `agent_id` in chat fills the prompt template; `prompt` SSE event | FR-8 | done |
| 10 | Agent UI | Agent selector, manage dialog, chat with the selected agent | FR-8 | done |
| 11 | Prompt inspector | Filled prompt and token usage visible in the sidebar | FR-8 | done |
| 12 | RAG foundations | Collections-manager dependency, embeddings client, vector store adapter, safe `/static` documents | FR-10, FR-13 | done |
| 13 | Agent RAG settings | Per-agent chunking and retrieval settings, documents table, full agent delete | FR-13 | done |
| 14 | Ingestion and upload | markitdown conversion, chunking, upload API for several documents | FR-10 | done |
| 15 | Retrieval chat | Top-K retrieval above a threshold, sources event, honest refusal | FR-11, FR-12 | done |
| 16 | RAG UI | Multi-file drop area, settings in the dialog, sources panel, legacy removal | FR-10, FR-11, FR-13 | todo |
| 17 | Calibration and delivery | Measured defaults, Docker end to end, hardening, report notes | FR-11, FR-12, NFR-2, NFR-5 | todo |

## Ideas for later (not scheduled)
- Persistent chat history (SQLite) and multiple conversations
- User authentication
- Conversation export

## Rules
- Do not start a stage until the previous one is `done` (see the definition of done in `docs/requirements.md`).
- Do not implement items from "Ideas for later" unless asked.
- When a stage is finished, update its status here and record any design decision in `docs/architecture.md`.