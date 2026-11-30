# Stage 02 - Basic chat (no streaming)

## Goal
First end-to-end chat: the user types a message in the web UI, the API forwards it to
the configured OpenAI-compatible model server, and the full reply is shown in the UI.
Responses are returned in one piece (no streaming yet).

Covers: FR-1, FR-4, FR-6.

## Scope (in)
- `app/services/llm_client.py`: async client for the model server built on `httpx`.
  - Calls `POST {MODELS_API_URL}/chat/completions` with `stream: false`.
  - Sends `Authorization: Bearer {MODELS_API_KEY}` only when the key is not empty.
  - Uses `REQUEST_TIMEOUT` from settings.
  - The client is injectable (FastAPI dependency) so tests can replace it.
- `app/routers/chat.py`: `POST /api/chat`.
  - Request body: `{"model": "optional string", "messages": [{"role": "user|assistant|system", "content": "text"}]}`.
  - If `model` is omitted, use `DEFAULT_MODEL`; if neither is set, return HTTP 400 with a clear message.
  - Validation (pydantic): `messages` must not be empty, roles limited to `system`, `user`, `assistant`,
    `content` must be a non-empty string.
  - Success response: `{"model": "...", "message": {"role": "assistant", "content": "..."}}`.
- Error mapping (FR-6), always returning JSON `{"detail": "human readable message"}`:
  - Model server unreachable -> 502
  - Timeout -> 504
  - Model server returns 401/403 -> 502 ("model server rejected the credentials")
  - Any other non-2xx from the model server -> 502 including the upstream status code
  - Never include the API key or raw upstream headers in errors or logs.
- Web UI (`web/index.html`, `web/css/style.css`, `web/js/app.js`):
  - Message list, textarea and send button.
  - Enter sends, Shift+Enter inserts a newline.
  - Shows the user message immediately, a "Thinking..." indicator while waiting, then the reply.
  - Shows errors from the API in the message list in a visually distinct style.
  - Send button and textarea disabled while a request is pending.
  - Render message text with `textContent` (never `innerHTML`) to avoid XSS.
  - Basic responsive layout.
- Tests with the model server mocked (no real network calls).
- `docs/architecture.md` updated with the chat flow and the error mapping table.

## Out of scope
- Streaming (stage 03).
- Sending conversation history: in this stage the UI sends **only the latest user message** (stage 04).
- Model selection UI and `GET /api/models` (stage 05).
- Markdown rendering, persistence, authentication.

## Tasks
1. Add the request/response schemas (pydantic) for the chat endpoint.
2. Implement `llm_client.py` and the error handling, with the client as a FastAPI dependency.
3. Implement the `/api/chat` router and register it in `create_app()`.
4. Write tests (see acceptance criteria) using `httpx.MockTransport` or an equivalent mock.
5. Implement the chat UI in `web/`.
6. Update `README.md` with a `curl` example, and `docs/architecture.md`.
7. Mark stage 02 as `done` in `docs/roadmap.md`.

## Acceptance criteria
- `pytest` passes and includes tests for:
  - successful chat (mocked upstream returns a completion),
  - `DEFAULT_MODEL` used when `model` is omitted,
  - 400 when no model is given and `DEFAULT_MODEL` is empty,
  - 422 for empty `messages` or invalid role,
  - 502 when the model server is unreachable,
  - 504 on timeout,
  - 502 on upstream 401 and on upstream 500, without leaking the API key.
- Against a real Ollama (or any compatible server) with `MODELS_API_URL` set:
  ```
  curl -X POST http://localhost:8000/api/chat \
    -H "Content-Type: application/json" \
    -d '{"model":"<model>","messages":[{"role":"user","content":"Say hi"}]}'
  ```
  returns HTTP 200 with the assistant reply in `message.content`.
- In the browser, sending a message shows the reply; stopping the model server and sending
  another message shows a readable error and the UI remains usable.
- `docker compose up --build` still works from a clean checkout and the chat works from the container
  (document in the README how the container reaches the model server).
- `grep -rn "os.environ\|getenv" app/` still only matches `app/config.py`.
- No new environment variables were added; if one was needed, it is in `app/config.py`,
  `.env.example`, `docker-compose.yml` and `docs/requirements.md`.

## Notes for the agent
- Keep route handlers thin: validation in schemas, HTTP calls and error translation in the service.
- Do not add dependencies beyond what stage 01 already installed unless strictly necessary.
- Do not implement features from later stages.
- Write all code, comments and UI text in English.