# Stage 04 - Conversation context

## Goal
The model remembers the conversation. The UI keeps the message history of the current
chat and sends it with every request, so follow-up questions work ("explain that
again", "make it shorter"). A "New chat" button starts a fresh conversation.

Covers: FR-3.

## Scope (in)
- Web UI state (`web/js/app.js`, optionally split into small modules under `web/js/`):
  - Keep the history of the current chat in memory as an array of
    `{role: "user" | "assistant", content: string}`.
  - On send: append the user message, send the **whole history** in `messages` to
    `POST /api/chat/stream`, then append the assistant reply to the history when the
    stream finishes.
  - If the user presses **Stop**, keep the partial assistant reply in the history, so the
    context matches what is on screen.
  - If a request fails before any text arrives, do **not** add an assistant message to the
    history. The failed user message is removed from the history (or kept and marked as
    failed, but never sent twice); choose one behavior and document it in `docs/architecture.md`.
  - Error messages shown in the UI are never added to the history.
- **New chat** button: aborts any request in progress, clears the history and the message
  list, and focuses the input.
- Basic empty state: when the chat is empty, show a short hint instead of a blank page.
- API (`app/`):
  - The endpoints already accept a `messages` array; no schema change is required.
  - Add a configurable limit on the request size to protect the server and the model:
    - New env var `MAX_MESSAGES` (default `50`): maximum number of messages per request.
    - New env var `MAX_MESSAGE_CHARS` (default `8000`): maximum length of a single message.
    - Requests over the limits return HTTP 422 with a clear message.
  - Optional system prompt support is **not** part of this stage.
- Context window handling in the UI: when the history exceeds `MAX_MESSAGES`, send only the
  most recent messages (drop the oldest) and show a small notice such as
  "Older messages are no longer included in the context". The limit comes from the API
  (see below).
- `GET /api/config`: returns the public settings the UI needs, currently
  `{"max_messages": 50, "max_message_chars": 8000}`. No secrets, ever. The UI reads it on load.
- Tests (no real network calls) and docs updates (see below).

## Out of scope
- Persisting conversations across page reloads (a "later" idea in the roadmap; the history
  lives in memory only, a reload starts a new chat).
- Multiple conversations or a conversation list.
- Summarizing or token-counting the history (limits are by message count and characters only).
- System prompts, model selection (stage 05), markdown rendering (stage 06).

## Tasks
1. Add `MAX_MESSAGES` and `MAX_MESSAGE_CHARS` to `app/config.py`, `.env.example`,
   `docker-compose.yml` and the table in `docs/requirements.md`.
2. Enforce both limits in the request schema validation and return clear 422 errors.
3. Add `GET /api/config` and its tests.
4. Refactor the UI to hold the history and send it with each request; add the **New chat**
   button, empty state and context-trimming notice.
5. Handle Stop and error cases so the history stays consistent with what the user sees.
6. Add a sidebar to the right (collapsible and resizable) that has different tabs with these contents:
    - Tab 1 (Context): shows the context held in the conversation. Also, on top, shows two token counters (input and output) of the whole conversation.
    - Tab 2 (queries): shows a history of the http queries sent in the conversation (with json formatting to be easy readable).
7. Add the number of tokens used (input and output) and response time below each response in the conversation.
8. Write tests and update `README.md` and `docs/architecture.md` (history rules, limits).
9. Mark stage 04 as `done` in `docs/roadmap.md`.

## Acceptance criteria
- `pytest` passes and includes tests for:
  - a request with several messages is forwarded to the (mocked) model server with all
    messages in the same order,
  - more than `MAX_MESSAGES` messages returns 422,
  - a message longer than `MAX_MESSAGE_CHARS` returns 422,
  - the limits can be overridden with environment variables,
  - `GET /api/config` returns the configured limits and contains no secrets
    (no API key, no server URL).
- Manual check in the browser with a real model server:
  1. Send "My name is Ana." then "What is my name?" -> the reply uses the name.
  2. Press **New chat**, ask "What is my name?" -> the model no longer knows it.
  3. Stop a response halfway, then send a follow-up -> the follow-up context includes the
     partial reply that was on screen.
  4. Trigger an error (stop the model server), then restart it and send a message -> the
     failed attempt is not duplicated in the context and no error text is sent to the model.
- With `MAX_MESSAGES=4`, a longer chat keeps working, only the last 4 messages are sent and the
  notice is shown.
- `docker compose up --build` from a clean checkout still works; the new variables are passed
  through the compose file.
- Stage 02 and 03 tests still pass.
- No hardcoded settings; `grep -rn "os.environ\|getenv" app/` still only matches `app/config.py`.

## Notes for the agent
- The server stays stateless: it does not store conversations in this stage.
- Keep the history logic in one small, well-named JS module or object so stage 5 and the later
  persistence stage can reuse it.
- When trimming context, never send a conversation that starts with an assistant message;
  start from a user message.
- Do not add dependencies or implement features from later stages.
- Write all code, comments and UI text in English.