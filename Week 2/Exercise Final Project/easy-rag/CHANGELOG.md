# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Stage 12, retrieval foundations: `collections-manager` as a path dependency on
  `libs/collections-manager`, an OpenAI-compatible embeddings client
  (`EMBED_MODEL`, `EMBEDDINGS_API_URL`, `EMBEDDINGS_API_KEY`) and a vector store
  adapter that keeps each agent's collection in `DATA_DIR/collections`.
- Uploaded documents are served from `/static` with `nosniff`, HTML/SVG as
  attachments and Markdown as plain text.
- Tests for the embeddings client, the vector adapter and the static mount, with
  a deterministic fake embedder and a hermetic environment.
- Stage 13, agent RAG settings: each agent stores its chunking and retrieval
  settings (strategy, size, overlap, heading level, top-K, threshold), defaulting
  to the new `CHUNK_*` and `RETRIEVAL_*` environment variables and overridable per
  agent; `GET /api/config` publishes both sets of defaults. Agents also get a
  `documents` table, a `document_count` and a fixed `embed_model`. Deleting an
  agent removes its documents, vector collection and files. The SQLite schema is
  migrated additively for stage 12 databases.

- Stage 14, ingestion and upload: `POST /api/agents/{id}/documents` converts a
  file with markitdown, stores the original and its Markdown under `/static`,
  chunks it with the agent's settings (`chars` or `sections`) and inserts the
  chunks with their provenance; `GET` lists the agent's documents. New
  `MAX_UPLOAD_MB` and `MAX_CHUNKS_PER_DOCUMENT` limits. Chunks are embedded in
  one batch before insertion, so embeddings failures leave nothing behind.

- Stage 15, retrieval chat: agent questions are embedded and answered from the
  top-K chunks above the agent's threshold, with a `sources` SSE event (and a
  `sources` object in `/api/chat`) carrying the provenance and the closest hit.
  Below the threshold the assistant refuses without calling the model. Orphan
  chunks are ignored and the whole-document prompt is gone from the chat path.

- Stage 16, RAG UI: the agent dialog edits the retrieval and chunking settings
  with the global defaults, a keyboard-accessible drop area accepts several
  files with per-file validation, and upload progress lives in a popup with a
  Cancel remaining action. Saving closes the form, runs the uploads and then
  shows a result modal with an OK icon and an Accept button. Saved documents
  are listed with links, chunk counts and strategy; their Markdown opens
  rendered in a modal, as does the retrieved chunk behind each source, and a
  trash button deletes one document (row, files and chunks) with the red delete
  styling, and all destructive confirmations use an in-app red dialog instead of
  the browser's native confirm. Agent answers show a collapsible `Sources (N)` panel and refusals
  show the closest match with a muted style. The agent dialog, upload popup,
  preview modal and chat use a single scroll context each. The single-document
  endpoints, `MAX_DOCUMENT_CHARS`, the `DocumentInput` schema and the retired
  database columns are gone.

## [0.1.0] - 2026-12-07

First version of Easy RAG, started as a copy of the YACGPT project (version
1.0.1 plus the agents feature, stages 01-11) and renamed.

### Added

- Chat with any OpenAI-compatible model server (Ollama by default): streaming
  replies, conversation context, model picker with running indicators and
  vision detection, image attachments and Markdown rendering.
- Agents: a name, a system prompt, a prompt template with `{context}` and
  `{user_input}`, and one plain-text document, stored in SQLite under
  `DATA_DIR`. Chatting with an agent fills the template with the whole document
  on every turn.
- Agent UI: selector, "Manage agents" dialog and a prompt inspector that shows
  the prompt actually sent, with a collapsible document and token usage.
- Details sidebar with token counters and a request/response log, the last used
  model remembered in the browser, and prompt history with Up/Down.
- New Easy RAG branding: handwritten "easy" with a modern "RAG", new mark and
  favicon.
- Docker: non-root image and a named volume (`easy-rag-data`) for the agents.
