# Stage 03 - Streaming

## Goal
Replies appear in the UI token by token as the model produces them, instead of all at
once. The API streams the model server's output to the browser using Server-Sent Events
(SSE), and the user can stop a response that is still being generated.

Covers: FR-2, NFR-4.

## Scope (in)
- `app/services/llm_client.py`: add an async generator method that calls
  `POST {MODELS_API_URL}/chat/completions` with `stream: true` and yields the text
  deltas as they arrive (parsing the upstream `data: {...}` lines and the final `data: [DONE]`).
  - Keep the non-streaming method from stage 02 working.
  - Same auth, timeout and credential-handling rules as stage 02.
- `app/routers/chat.py`: add `POST /api/chat/stream` returning `text/event-stream`
  (FastAPI `StreamingResponse`). The request body is the same as `/api/chat`.
- SSE event format sent to the browser (one JSON object per `data:` line):
  - `{"type": "delta", "content": "text chunk"}` for each chunk
  - `{"type": "done"}` when the model finishes
  - `{"type": "error", "detail": "human readable message"}` if something fails mid-stream
- Errors that happen **before** streaming starts (validation, no model configured, model
  server unreachable, upstream 401/403/5xx) keep returning normal JSON errors with the
  status codes defined in stage 02. Errors **after** streaming has started are sent as an
  `error` event, since the HTTP status can no longer change.
- Response headers that avoid buffering: `Cache-Control: no-cache` and
  `X-Accel-Buffering: no`.
- If the browser disconnects, the API stops reading from the model server and closes the
  upstream request (no wasted generation).
- Web UI changes (`web/js/app.js`, small CSS/HTML tweaks):
  - Use `fetch` with a streaming reader (`response.body.getReader()`), not `EventSource`
    (it only supports GET).
  - Parse SSE events incrementally, handling events split across chunks.
  - Append deltas to the assistant message as they arrive (via `textContent`).
  - Auto-scroll while streaming, unless the user has scrolled up.
  - A **Stop** button (replaces Send while streaming) that aborts the request with
    `AbortController`; the partial text stays on screen.
  - Errors (pre-stream JSON errors and `error` events) are shown as in stage 02.
- Tests with the model server mocked (no real network calls).
- `docs/architecture.md` updated with the streaming flow and the SSE event format.

## Out of scope
- Conversation history (stage 04); the UI still sends only the latest user message.
- Model selection (stage 05) and markdown rendering (stage 06).
- Token usage statistics, retries, reconnection of interrupted streams.
- Removing `/api/chat`; the non-streaming endpoint stays (useful for tests and scripts).

## Tasks
1. Extend `llm_client.py` with the streaming generator and the upstream SSE parser
   (ignore keep-alive/comment lines and empty deltas).
2. Add `POST /api/chat/stream` and the SSE event encoding in the router.
3. Handle client disconnects and mid-stream upstream failures.
4. Write tests (see acceptance criteria) with a mocked streaming upstream.
5. Update the UI: streaming reader, incremental rendering, Stop button, auto-scroll.
6. Update `README.md` (`curl -N` example) and `docs/architecture.md`.
7. Mark stage 03 as `done` in `docs/roadmap.md`.

## Acceptance criteria
- `pytest` passes and includes tests for:
  - a mocked upstream stream producing several chunks results in the same sequence of
    `delta` events followed by one `done` event,
  - the `[DONE]` marker and keep-alive lines are not forwarded as content,
  - pre-stream failures (unreachable server, upstream 401, upstream 500, invalid body)
    return JSON errors with the stage 02 status codes,
  - an upstream failure after some chunks produces an `error` event after the deltas,
  - the API key never appears in events or logs.
- With a real model server:
  ```
  curl -N -X POST http://localhost:8000/api/chat/stream \
    -H "Content-Type: application/json" \
    -d '{"model":"<model>","messages":[{"role":"user","content":"Count from 1 to 20"}]}'
  ```
  prints `data:` lines progressively (not all at the end).
- In the browser, text appears progressively; pressing **Stop** ends the generation, keeps the
  partial reply and re-enables the input; the model server stops generating (check its logs).
- Stopping the model server mid-response shows a readable error without breaking the UI.
- `docker compose up --build` from a clean checkout still works and streaming is not
  buffered in the container.
- `/api/chat` (stage 02) still passes its tests.
- No hardcoded settings; `grep -rn "os.environ\|getenv" app/` still only matches `app/config.py`.

## Notes for the agent
- Do not read the whole upstream response before sending; yield each chunk as soon as it arrives.
- Keep SSE parsing and encoding in small, separately tested helper functions.
- Do not add dependencies unless strictly necessary (`httpx` already supports streaming).
- Do not implement features from later stages.
- Write all code, comments and UI text in English.