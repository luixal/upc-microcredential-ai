# Stage 11 - Prompt inspector

## Goal
Make RAG visible: when chatting with an agent, the page shows the filled-in prompt that was actually sent to the
model and the token usage, so you can watch the whole document being sent on every turn.

Covers: FR-8.

## Scope (in)
- Handle the stage 09 `prompt` SSE event in `web/js/app.js` and store it in the query log entry.
- Sidebar query entries for agent chats show a **Prompt sent** block instead of the client's JSON request:
  - the messages that went to the model, in order, each with its role label;
  - inside the final user message, the document part (using `context.start`/`context.end`) is collapsed into a
    `<details>` labelled `Document · N chars`, closed by default, scrollable (max height) when opened;
  - the text before and after the document (instructions, `Context:` markers, the question) stays visible;
  - a **Copy prompt** button copies the full filled prompt as plain text.
- Entries show a compact `prompt_tokens: N` chip from the `usage` event, so the number can be compared across
  turns at a glance (it should stay high and roughly constant).
- The context summary at the top of the sidebar shows the size of the real prompt once the `prompt` event
  arrives (for example `Sending 3 messages · 18.2 kB · includes document`).
- The response block of each entry is unchanged (normalized response JSON with usage).
- Non-agent chats keep the current JSON request block.
- All prompt text is rendered with `textContent` (it can contain arbitrary document text).
- README gets a short "Try it" section reproducing the exercise: answer from the document, fail outside it,
  and watch `prompt_tokens`.

## Out of scope
- Editing the prompt before sending, or replaying a request.
- Persisting the log across reloads.
- Token counting on the client (only server-reported usage and the existing estimates).
- Showing retrieved chunks (next week).

## Tasks
1. Parse and store the `prompt` event, including the context offsets, in the query entry.
2. Render the **Prompt sent** block with the collapsible document and the copy button.
3. Add the `prompt_tokens` chip and update the context summary for agent chats.
4. Keep the non-agent request block and redaction logic untouched.
5. Update `README.md` and `docs/architecture.md`; mark the stage `done`.

## Acceptance criteria
- No backend change is required and `pytest` still passes.
- In the browser with an agent that has a document:
  - after each message the newest entry shows the system prompt, earlier turns and the filled template, with the
    document collapsed and expandable;
  - the expanded document text equals the uploaded file;
  - Copy prompt puts the full filled prompt in the clipboard;
  - `prompt_tokens` appears on every turn and does not shrink when questions get shorter;
  - the context summary mentions the document and the larger size.
- A document containing `<script>` or HTML is displayed as text, never interpreted.
- Stopping a response or an upstream error still leaves a readable entry.
- Without an agent, the sidebar looks and behaves as in stage 06.
- `node --check` passes for all JS files and the browser console shows no errors.

## Notes for the agent
- Reuse the existing collapsible entry, JSON highlighting and copy helpers where possible.
- Keep the code in a small module (for example `web/js/inspector.js`) rather than growing `app.js` further.
- Do not add dependencies or backend features.
- Write all code, comments and UI text in English.