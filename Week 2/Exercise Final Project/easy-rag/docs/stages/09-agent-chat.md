# Stage 09 - Agent document and chat

## Goal
An agent can hold one plain-text document, and chatting with an agent fills its prompt template with
that document on **every turn**. The server builds the real prompt and tells the client exactly what
was sent, so the UI (stages 10-11) can show it.

Covers: FR-8.

## Scope (in)
- `app/config.py`, `.env.example`, `docker-compose.yml`, `docs/requirements.md`: new env var
  `MAX_DOCUMENT_CHARS` (default `50000`), the largest document an agent accepts.
- Document endpoints (JSON, no multipart, no new dependency):
  - `PUT /api/agents/{id}/document` with `{"name": "notes.txt", "text": "..."}`: stores the document,
    replacing any previous one. Returns the updated `AgentSummary`.
  - `DELETE /api/agents/{id}/document` -> 204; clears the document.
  - Validation (422 with a clear message): `text` empty or only whitespace, longer than
    `MAX_DOCUMENT_CHARS`, or containing NUL characters; `name` empty or over 255 chars. 404 for unknown agents.
- `GET /api/config` also returns `max_document_chars`.
- `app/services/prompting.py`: pure functions, easy to unit test.
  - `fill_template(template, context, user_input)` replaces `{context}` and `{user_input}` in a **single pass**
    (one regex over the template). It must not use `str.format`, so braces in the document are safe, and a
    `{user_input}` text inside the document must not be substituted.
  - `build_agent_messages(agent, messages)` returns the messages sent upstream:
    1. a `system` message with the agent's system prompt;
    2. the earlier turns exactly as the client sent them (plain user text and assistant replies);
    3. the last user message replaced by the filled template. Only this last turn carries the document.
  - It also returns where the document sits in that final message: `context = {"start": int, "end": int}`
    (character offsets into the final message content).
- `ChatRequest` gets an optional `agent_id`. `POST /api/chat/stream` and `POST /api/chat` both use the shared
  builder when it is present. Without `agent_id` nothing changes.
  - Unknown agent -> 404. Agent without a document -> 409 `"This agent has no document yet."`.
  - The last message must be a `user` message with text; image parts together with `agent_id` -> 422
    (`"Images are not supported with agents yet."`).
  - The size limits keep applying to the raw messages sent by the client, not to the filled prompt.
- New SSE event, only when `agent_id` is present and sent **first**, before the first `delta`:
  `{"type": "prompt", "messages": [{"role": "...", "content": "..."}], "context": {"start": 0, "end": 0}}`.
  It is emitted after the upstream connection is open, so pre-stream failures still return JSON errors.
  Event order: `prompt`, `delta`..., `usage`, `done`.
- Tests with a mocked model server, plus docs updates.

## Out of scope
- Frontend changes (stages 10-11).
- Multiple documents, chunking, embeddings, retrieval (next week).
- Non-text formats such as PDF or DOCX.
- Storing chat history on the server.

## Tasks
1. Add `MAX_DOCUMENT_CHARS` to config, `.env.example`, compose and the requirements table.
2. Add the document endpoints and validation; expose `max_document_chars` in `GET /api/config`.
3. Implement `prompting.py` with the single-pass fill and the context offsets.
4. Add `agent_id` to the chat request and wire the builder into both chat endpoints.
5. Emit the `prompt` event in the stream.
6. Write tests; update `README.md` (curl example) and `docs/architecture.md` (flow and event format).
7. Mark the stage `done` in `docs/roadmap.md`.

## Acceptance criteria
- `pytest` passes and includes tests for:
  - upload, replace and delete a document; 404, 422 (empty, too long, NUL) cases,
  - `fill_template` with braces in the document, with `{user_input}` inside the document, and with the
    placeholders in either order,
  - the upstream request has the system prompt first, earlier turns untouched, and the document only in the
    last user message,
  - `context.start`/`context.end` slice exactly the document out of the final message,
  - 404 unknown agent, 409 agent without document, 422 images with an agent,
  - the `prompt` event comes first and is absent without `agent_id`,
  - requests without `agent_id` behave exactly as before (existing tests unchanged),
  - the API key never appears in events or logs.
- Manual check against a real model: upload a short document, ask something it answers, then something it
  does not; the second answer says it does not know. `prompt_tokens` stays roughly constant across turns.
- `docker compose up --build` still works and the new variable is passed through compose.
- `grep -rn "os.environ\|getenv" app/` still only matches `app/config.py`.

## Notes for the agent
- Ollama's default context is small (about 4096 tokens). Mention in the README that long documents need a
  bigger `num_ctx` on the model server, otherwise they are silently truncated.
- Keep route handlers thin; the prompt logic belongs in `services/prompting.py`.
- Do not implement UI or retrieval features.
- Write all code, comments and UI text in English.