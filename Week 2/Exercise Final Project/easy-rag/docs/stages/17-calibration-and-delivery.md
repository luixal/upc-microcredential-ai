# Stage 17 - Calibration, Docker and delivery

## Goal
Make the system trustworthy and ready to hand in: choose sensible defaults for chunking, K and the threshold
from real measurements, prove the Docker deployment end to end, harden the rough edges, and leave everything needed
to write the report.

Covers: FR-11, FR-12, NFR-2, NFR-5.

## Scope (in)
- **Sample corpus** in `samples/`: three short, original documents on clearly different topics (for example a
  robot-company handbook, a product FAQ and a short biography), and `samples/questions.md` with questions, the
  document expected to answer each, and questions that none answers.
- **Calibration** with Ollama (`qwen3:1.7b` and `nomic-embed-text`):
  - record in `docs/rag-notes.md` the similarities of in-corpus and out-of-corpus questions, for the chunking
    strategies and sizes tried;
  - choose the default `CHUNK_STRATEGY`, `CHUNK_SIZE`, `CHUNK_OVERLAP`, `CHUNK_HEADING_LEVEL`, `RETRIEVAL_TOP_K` and
    `RETRIEVAL_THRESHOLD`, and update `.env.example`, config, compose and the docs, with one sentence on why each;
  - note where the threshold stops catching noise and where it starts starving real questions.
- **Optional live test:** tests marked `live` that call the real Ollama embeddings (relevant question above an
  unrelated one); skipped by default and documented.
- **Docker end to end:** `docker compose up --build` from a clean checkout; upload documents through the UI,
  ask grounded questions, restart with `docker compose down` and `up`, and check the documents, collections and
  `/static` links survive in the `easy-rag-data` volume and that the container runs as a non-root user.
- **Hardening:**
  - readable errors in the UI for embeddings problems (server down, model not pulled);
  - one log line per ingestion and per retrieval (counts and durations, never document or question text);
  - clear message when the embedding model is not available, pointing to `ollama pull`;
  - timeouts honoured for the embeddings calls;
  - README deployment section: ports, volumes, model setup, how to reach Ollama from the container, image size note.
- **Report notes** in `docs/report-notes.md`: a checklist for the course PDF (flow sketch text, chosen chunking, K and
  threshold with one reason each, what screenshots to take, how to measure `prompt_tokens` against Exercise 1).
  The report itself is written by the student.
- Release: bump the version, finalise `CHANGELOG.md` and mark all stages `done`.

## Out of scope
- New features, OCR, re-ranking, authentication.
- Writing the PDF report.

## Tasks
1. Create the sample corpus and questions.
2. Measure, choose and document the defaults; update every place they are declared.
3. Add the optional live test.
4. Run and fix the Docker end-to-end scenario.
5. Implement the hardening items and the README deployment section.
6. Write `docs/rag-notes.md` and `docs/report-notes.md`; bump the version and update the changelog and roadmap.

## Acceptance criteria
- `pytest` passes; the `live` tests pass against a local Ollama and are skipped otherwise.
- With the three sample documents and the default settings:
  - each in-corpus question retrieves chunks from the right document;
  - each out-of-corpus question is refused;
  - `prompt_tokens` is far below sending the whole documents.
- The Docker scenario works from a clean checkout and survives a restart.
- `docs/rag-notes.md` contains the measurements behind the defaults; `.env.example`, config, compose, requirements and
  README agree on every default.
- `grep -rn "os.environ\|getenv" app/` still only matches `app/config.py`, and no secret or document text appears
  in the logs.

## Notes for the agent
- Do not tune thresholds by guessing: measure and write the numbers down.
- Keep the samples original and short.
- Every variable, field and message is in English.
- Write all code, comments and UI text in English.
