# Stage 16 - RAG UI

## Goal
Everything the backend can do becomes usable from the page: configure retrieval and chunking per agent, drop
several documents at once, and see where each answer came from, with a link to the original document.

Covers: FR-10, FR-11, FR-12, FR-13.

## Scope (in)
- **Agent dialog, settings section** ("Retrieval and chunking"):
  - fields `Top K`, `Similarity threshold`, `Chunking strategy` (`chars` or `sections`), `Chunk size`,
    `Chunk overlap` and `Heading level`; the fields that do not apply to the chosen strategy are disabled;
  - new agents start with the defaults from `GET /api/config`; existing agents show their saved values;
  - validation mirrors the server and the messages are readable; a note says chunking applies to documents
    uploaded after saving.
- **Agent dialog, documents section**:
  - a **drop area** (dashed, keyboard accessible, `Drag files here or click to select`) that also opens the file
    chooser on click, Enter or Space, and accepts **several files** (drag and drop or the chooser);
  - client-side checks for extension and size from `GET /api/config`, with a per-file error;
  - files are uploaded one request at a time, each with its own status row (`queued`, `ingesting...`,
    `done · N chunks`, or the error message) announced to screen readers;
  - for an agent that is not saved yet, the files are queued and uploaded right after **Save**;
  - the saved documents are listed: file name (link to the original), `Markdown` link, chunk count, strategy and date;
    a note says documents are removed together with the agent, and the delete confirmation mentions them.
- **Answer sources**: under each agent answer a collapsible `Sources (N)` block; each row shows the position, the
  document title as a link to its `/static` URL (new tab), a `Markdown` link, the chunk number, the similarity,
  and a toggle to read the chunk text. Links are only built for URLs that start with `/static/`.
- **Refusal**: a refused answer gets its own muted style and a line such as
  `Closest match: <title>, chunk 3, similarity 0.47 (threshold 0.55)`, with no token counts.
- **Inspector and strip**: the collapsed block of the prompt inspector is labelled `Retrieved context · N chunks`;
  the agent strip and the selector show the document count and the "no documents yet" hint; the context summary
  says it includes retrieved context.
- **Legacy removal**: delete the single-document UI and its server side: `PUT/DELETE /api/agents/{id}/document`,
  the unused columns and code, `MAX_DOCUMENT_CHARS` and `max_document_chars`, and the tests and docs that mention
  them.
- All user-controlled text (titles, file names, chunk text) is rendered with `textContent`.

## Out of scope
- Deleting or replacing individual documents, re-ingesting, editing chunks.
- Progress bars inside a single file's ingestion.
- Showing the sources of past conversations after a reload (the history is in memory).

## Tasks
1. Add the settings fields and their validation to the agent dialog.
2. Build the drop area, the queue with per-file status and the document list.
3. Add the sources block and the refusal style to the answers; handle the `sources` event.
4. Adapt the prompt inspector, the strip, the selector and the context summary.
5. Remove the legacy single-document code, endpoint, variable and tests.
6. Update `README.md` and `docs/architecture.md`; mark the stage `done`.

## Acceptance criteria
- `pytest` passes after the legacy removal and `node --check` passes for all JS files.
- In the browser, with Ollama or a mocked model server:
  1. Create an agent changing K, the threshold and the chunking, drop three files at once and save: the queue uploads
     them in order and the list shows their chunk counts.
  2. Ask a question only one document answers: the sources point to that document and the links open the original
     and the Markdown.
  3. Ask something none covers: the answer is the refusal, with the closest match line.
  4. Lowering K or raising the threshold changes the sources of the next question.
  5. A file with an unsupported extension, or over the size limit, is rejected with a readable message and the rest
     continue.
  6. Deleting the agent removes it from the list and its files.
- Keyboard use works for the drop area and the dialog; the console shows no errors.
- A document whose title contains HTML is shown as text.
- Without an agent, chat, model picker, images and sidebar behave as before.

## Notes for the agent
- Every label, field name and message is in English.
- Reuse the existing helpers (`errorMessage`, `formatSize`, the clipboard helper) and keep the new code in small
  modules instead of growing `app.js`.
- Do not change the backend contract except for the legacy removal.
- Write all code, comments and UI text in English.
