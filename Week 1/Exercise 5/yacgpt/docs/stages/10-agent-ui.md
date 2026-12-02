# Stage 10 - Agent UI

## Goal
Users create and edit agents from the page, upload a text document for each one, and chat with the
selected agent. Without an agent the app behaves exactly as before.

Covers: FR-8.

## Scope (in)
- Header: an **agent selector** (pill style, consistent with the model picker) with "No agent" as default,
  plus a **Manage agents** button.
- **Manage agents** opens a `<dialog>`:
  - list of agents with the document name and size; a **New agent** button;
  - form with name, system prompt, prompt template (prefilled from `default_prompt_template` in
    `GET /api/config` for new agents), and a file picker (`.txt`, `.md`, `text/plain`);
  - the file is read in the browser with `file.text()` and sent to `PUT /api/agents/{id}/document`;
    the form shows the current document (name, size) and a **Remove document** action;
  - **Save** and **Delete** (with a confirmation); inline validation that mirrors the server rules
    (both placeholders present, `max_document_chars`) and shows server errors from `detail`;
  - closes with Escape, traps focus, returns focus to the opener.
- Choosing an agent starts a new chat (asking for confirmation when a conversation is in progress).
  A badge near the header shows `<agent name> · <document name> (<size>)`. The empty state says which
  agent you are talking to.
- Requests include `agent_id`. The client still keeps and sends only the raw user and assistant messages;
  it never builds the filled prompt.
- If the active agent has no document, show a hint and let the server's 409 message appear as a normal error.
- While an agent is active the image button is disabled with a tooltip ("Images are not supported with agents yet").
- If the active agent is deleted, fall back to "No agent" and start a new chat.
- The agent list is loaded at startup and refreshed after every save or delete. Failures show a readable message
  and leave the chat usable.
- All user-controlled text (agent names, document names) is rendered with `textContent`.
- Style follows the existing soft UI; the dialog works on small screens.

## Out of scope
- Showing the filled prompt in the sidebar (stage 11).
- Reordering, duplicating, importing or exporting agents.
- Remembering the selected agent across reloads (a reload starts with "No agent").
- Drag and drop of documents.

## Tasks
1. Add the agent selector, badge and **Manage agents** button to `web/index.html` and the CSS.
2. Create `web/js/agents.js` with the agent API calls and the dialog logic; keep `app.js` changes small.
3. Wire the selected agent into the chat request, new-chat handling, image button state and empty state.
4. Handle deletion, errors and the no-document case.
5. Update `README.md` and `docs/architecture.md`; mark the stage `done`.

## Acceptance criteria
- No backend change is required and `pytest` still passes.
- In the browser, with a real or mocked model server:
  1. Create an agent with the default template, upload a short text file, save it.
  2. Select it; a new chat starts and the badge shows the agent and document.
  3. Ask a question answered by the document -> correct answer. Ask something outside it -> the model says it
     does not know.
  4. Edit the template and the document, save, start a new chat -> the change takes effect.
  5. Delete the active agent -> the app falls back to "No agent" and plain chat still works.
- A template without `{context}` or `{user_input}` cannot be saved; the message says which one is missing.
- A document over the limit is rejected before upload, with a readable message.
- Keyboard use works: Escape closes the dialog and focus returns to the button that opened it.
- Without an agent selected, chat, model picker, images and sidebar behave exactly as in stage 06.
- `node --check` passes for all JS files and the browser console shows no errors.

## Notes for the agent
- Reuse the existing helpers (`errorMessage`, formatting) instead of duplicating them.
- Do not render agent data with `innerHTML`.
- Do not change backend endpoints; if something is missing, tell the user instead of improvising.
- Do not implement the prompt inspector; stage 11 does.
- Write all code, comments and UI text in English.