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
- Visual identity (brand assets in `web/`):
  - `web/img/logo-mark.svg`: the small mark (a "Y" inside a chat bubble with sparkles), shown in the header
    before the "Easy RAG" title;
  - `web/img/logo-full.svg`: the full logo (mark, "YACGPT" and the tagline "Yet Another ChatGPT"), shown
    centered in the empty state with the "No messages yet" text below it;
  - `web/favicon.svg`: the mark on a rounded white square, linked from `index.html`.
  - All three are hand-made SVGs: scalable, no external files or dependencies.
- Soft UI redesign (CSS and layout only; the information shown does not change):
  - a soft, blurred background with a frosted translucent card floating over it;
  - the chat is a white elevated panel inside the card, with its own header (brand, **New chat**, **Hide
    details**), pill-shaped buttons and rounded message bubbles;
  - the details sidebar has no panel of its own: it blends into the card background, with translucent counters
    and entries;
  - the composer is a pill-shaped input with an icon-only send button (paper-plane icon). The button is white
    while the input is empty, turns to the accent colour once there is text, becomes a red stop square while
    streaming, and plays a short (about 300 ms) animation when a message is sent, disabled when the user
    prefers reduced motion;
  - responsive: below about 60rem the sidebar moves under the chat and the card uses the full width.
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
6. Add a details sidebar to the right (collapsible with the **Hide/Show details** button, resizable by dragging its edge or with the arrow keys). It is a single view, without tabs:
    - Fixed at the top: two cumulative token counters (input and output) for the whole conversation, and a context summary such as `Sending all 4 messages · 341 chars` (or `Sending the last N of M messages` when the context is trimmed), with the size of the serialized context in readable units.
    - Below it, a scrollable log of the HTTP queries sent in the conversation, **newest first**. Each entry is collapsible (`<details>`), the newest one starts expanded so its whole JSON is visible without scrolling, and the JSON is syntax highlighted (keys, strings, numbers, booleans and `null`) with all content escaped.
    - Counters, summary and log reset on **New chat**.
7. Add the number of tokens used (input and output) and the response time below each response in the conversation.
    - The API asks the model server for usage with `stream_options: {"include_usage": true}` (retried once without it if the server answers 400) and forwards it as a `{"type": "usage", "prompt_tokens": N, "completion_tokens": N}` SSE event before `done`.
    - When the server reports no usage, the UI estimates the counts from the text length and marks them with `~` (counters and per-reply line, with a tooltip explaining it).
8. Add the logo assets (mark, full logo, favicon) and use them in the header, the empty state and the browser tab.
9. Apply the soft UI redesign and the new composer (icon-only send button with idle state and send animation).
10. Write tests and update `README.md` and `docs/architecture.md` (history rules, limits).
11. Mark stage 04 as `done` in `docs/roadmap.md`.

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
- The header shows the logo mark, the tab shows the favicon, and the empty chat shows the full logo centered with
  the "No messages yet" text under it; the full logo disappears once the first message is sent.
- The send button is white with an empty input and coloured with text; sending plays the short animation and
  streaming shows the red stop square.
- The redesigned page has no horizontal or page-level scrollbar on desktop, keeps working on a narrow screen
  (sidebar below the chat), and the browser console shows no errors.
- The sidebar keeps the token counters and context summary fixed while the query log scrolls; after two
  messages the log has two entries, the newest first and expanded, the older one collapsed, with highlighted
  JSON. It can be hidden, resized, and is emptied by **New chat**.
- Each reply shows `In N · Out N tokens · X s`; counts are exact when the server reports usage and marked
  with `~` when estimated. `pytest` covers the `usage` event and the retry without `stream_options` on HTTP 400.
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