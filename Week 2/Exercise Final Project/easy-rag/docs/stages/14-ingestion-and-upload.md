# Stage 14 - Ingestion and upload API

## Goal
Uploading a document to an agent ingests it: convert to Markdown, store the original and the Markdown so they
can be linked, chunk it with the agent's settings, and insert the chunks into the agent's collection with their
metadata.

Covers: FR-10.

## Scope (in)
- **Dependencies and configuration:** `markitdown` (with the extras for PDF, DOCX, PPTX and XLSX) and
  `python-multipart`; new variables `MAX_UPLOAD_MB` (default `20`) and `MAX_CHUNKS_PER_DOCUMENT` (default `500`),
  added to config, `.env.example`, compose, requirements and README.
  `GET /api/config` also returns `max_upload_mb` and `allowed_extensions`.
- `app/services/chunking.py` (pure functions, no framework):
  `chunk_markdown(text, strategy, size, overlap, heading_level) -> list[Chunk]`.
  - `chars`: sliding window of `size` characters sharing `overlap`, so a fact cut at a boundary survives whole in
    one chunk; blank chunks are dropped.
  - `sections`: cut at headings of level `heading_level` or shallower; each chunk starts with its heading; text before
    the first heading is its own chunk. Sections larger than 4 times `size` are sub-split with the `chars` strategy.
  - Invalid parameters raise `ValueError`.
- `app/services/conversion.py`: `convert_to_markdown(path) -> str` with markitdown.
  - Supported extensions: `.pdf .docx .pptx .xlsx .html .htm .txt .md .csv`.
  - An empty result raises an English error such as `No text could be extracted from this file (scanned documents
    need OCR, which is not supported).`
- `app/services/ingestion.py`: `ingest_document(agent, filename, content)`:
  1. validate extension and size (`MAX_UPLOAD_MB`);
  2. give the document an id and save the original at
     `DATA_DIR/static/documents/<agent_id>/<doc_id>/original/<safe filename>` (filenames sanitised, no paths);
  3. convert, write `<doc_id>/<stem>.md`, and take the title from the first `#` heading, else the file name;
  4. chunk with the agent's settings and reject documents above `MAX_CHUNKS_PER_DOCUMENT`;
  5. **embed all chunks in one batch first**, so an embeddings failure aborts before the vector store is touched,
     then insert them through the adapter, with a cache so inserts do not embed twice;
  6. record the `documents` row last.
  Chunk metadata (scalar values only): `source` (= document id), `doc_url`, `md_url`, `title`, `filename`,
  `chunk_number`, `chunking_strategy`, `chunking_params` (for example `size=800,overlap=100`) and `ingested_at`.
  A per-agent lock prevents two ingestions into the same collection at once.
- **API** (sync handlers, so they run in the thread pool):
  - `POST /api/agents/{id}/documents`: multipart with one `file`; 201 with the document summary
    (`id`, `filename`, `title`, `doc_url`, `md_url`, `size_bytes`, `chunk_count`, `chunking_strategy`,
    `chunking_params`, `ingested_at`). The UI sends one request per file.
  - `GET /api/agents/{id}/documents`: list, newest first.
  - Errors, all with `{"detail": "..."}`: unknown agent 404, file too large 413, unsupported type 415, empty or
    no extractable text, too many chunks 422, embeddings failures 502/504.
- Tests with the fake embedder and temporary folders, and docs updates.

## Out of scope
- Retrieval in chat (stage 15) and any UI (stage 16).
- OCR for scanned documents, background jobs or progress streaming.
- Deleting or replacing individual documents.

## Tasks
1. Add the dependencies and the two variables; expose the upload limits in `GET /api/config`.
2. Implement `chunking.py` and `conversion.py` with their tests.
3. Implement `ingestion.py` including the batch pre-embedding and the lock.
4. Add the two endpoints and the error mapping.
5. Write tests; update `README.md` (curl examples) and `docs/architecture.md` (ingestion flow); mark the stage `done`.

## Acceptance criteria
- `pytest` passes and includes tests for:
  - `chars`: window and overlap boundaries, last short chunk, no blank chunks;
  - `sections`: levels, the intro chunk, a document without headings, oversized sections;
  - invalid chunking parameters;
  - conversion of `.md`, `.txt`, `.html` and `.csv`, and an empty result being rejected;
  - uploading stores the original and the Markdown, both reachable through `/static`, with the expected metadata
    and `chunk_count` equal to the collection size;
  - two uploads with the same file name produce two documents; filenames are sanitised;
  - 404, 413, 415 and 422 cases; the chunk limit;
  - an embeddings failure leaves no row, no chunks and no half-written collection;
  - the API key never appears in errors or logs.
- Manual check with Ollama: upload a Markdown, a PDF and a DOCX to an agent; the chunk counts are plausible and the
  links to the original and to the Markdown open.
- `grep -rn "os.environ\|getenv" app/` still only matches `app/config.py`.
- `docker compose up --build` works; uploads survive `docker compose down` and `up`.

## Notes for the agent
- The vector library has no delete: that is why everything that can fail runs before the first insert.
- Chroma metadata only accepts strings, numbers and booleans.
- Every variable, field and message is in English.
- Do not change the chat flow or the legacy document endpoints.
- Write all code, comments and UI text in English.
