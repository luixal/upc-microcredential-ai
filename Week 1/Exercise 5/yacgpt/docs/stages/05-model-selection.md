# Stage 05 - Model selection

> Written after the implementation, to keep the stage history complete. Released in 0.1.0.

## Goal
The user picks which model answers from a dropdown inside the composer, and every reply shows which
model produced it. The catalogue comes from the model server, with running models highlighted.

Covers: FR-5.

## Scope (in)
- `app/services/llm_client.py`: `LLMClient.list_models()` calls `GET {MODELS_API_URL}/models` with the same
  auth, timeout and error mapping as chat (unreachable and upstream errors -> 502, timeout -> 504,
  unexpected body -> 502). Entries without a string `id` are skipped.
- **Running flag (best effort):** when the base URL ends in `/v1`, Ollama's `GET /api/ps` is queried with a
  short timeout (at most 2 s) and without credentials. Any failure simply means "not running".
- `app/routers/models.py`: `GET /api/models` -> `{"models": [{"id": "...", "running": true}]}`.
- `GET /api/config` also returns `default_model` (public, no secrets).
- `get_llm_client` moves to `app/dependencies.py` so several routers share it.
- Composer model picker (right end of the input pill, same rounded shape):
  - custom listbox, not a native `<select>`, so each option can show a coloured dot (green = running,
    grey = not running); `role="listbox"`, `aria-selected`, running state in the `aria-label`;
  - shows `DEFAULT_MODEL` for an empty conversation and keeps the last selection while the chat goes on;
    **New chat** resets it to the default;
  - the selected id is sent as `model` in every chat request;
  - arrow keys and Escape work, clicking outside closes it; status texts for loading, error and empty lists.
- The catalogue is refetched after every reply (unless the menu is open) so the dots stay current; a failed
  refresh keeps the last known list.
- Each reply shows the model that generated it after the token counts and time
  (`In 2 · Out 5 tokens · 0.8 s · model: llama3`). The model is captured when the request starts.
- The sidebar log shows **Request** and **Response** blocks per entry. The response is a normalized JSON:
  `status` (`done` | `stopped` | `error`), `model`, `message`, `usage` (with `estimated: true` when guessed),
  `duration_ms` and `error` when it failed. While streaming it shows "Waiting for response...".
- Tests with a mocked model server and docs updates.

## Out of scope
- Image support and model capabilities (stage 06).
- Pulling, deleting or configuring models.
- Remembering the selected model across reloads.
- Per-agent default models.

## Tasks
1. Add `list_models()`, the running-model lookup and the `/api/models` router.
2. Add `default_model` to `GET /api/config` and move `get_llm_client` to `app/dependencies.py`.
3. Build the picker (HTML, CSS, JS) and send `model` with each request.
4. Show the model in each reply and add the request/response blocks to the sidebar log.
5. Refresh the catalogue after each reply.
6. Write tests; update `README.md` and `docs/architecture.md`; mark the stage `done`.

## Acceptance criteria
- `pytest` passes and includes tests for: the model list with running flags, `/api/ps` missing or failing,
  non-`/v1` base URLs, entries without id, upstream 401, unreachable server, invalid payload, and
  `default_model` in the public config without secrets.
- In the browser with a mocked server: the default model is preselected, the menu lists every model with the
  right dots, choosing one changes `model` in the request log, and **New chat** restores the default.
- After a reply with a previously stopped model, its dot turns green without reloading the page.
- Each reply shows its model; the request log shows both request and response JSON, also for stopped and
  failed requests.
- `grep -rn "os.environ\|getenv" app/` still only matches `app/config.py`.

## Notes for the agent
- The running check must never block the model list: keep the timeout short and swallow its failures.
- Do not expose the model server URL or key to the browser.
- Write all code, comments and UI text in English.