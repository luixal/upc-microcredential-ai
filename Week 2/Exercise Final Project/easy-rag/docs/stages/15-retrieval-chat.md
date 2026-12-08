# Stage 15 - Retrieval chat

## Goal
Chatting with an agent becomes grounded: every turn, the user's message is the query, the top-K chunks above the
similarity threshold are retrieved and formatted with their provenance, the same `{context}` / `{user_input}`
template is filled and sent. When nothing passes the threshold the assistant refuses honestly, without calling
the model.

Covers: FR-11, FR-12.

## Scope (in)
- `app/services/retrieval.py`:
  - `retrieve(agent, query)` searches the agent's collection with the **agent's** `top_k` and `threshold`
    (the agent's `embed_model` embeds the query) and returns the retrieved chunks plus the `closest` hit, which is
    the best one even when it is below the threshold. Hits whose `source` is not in the `documents` table are ignored.
  - Each chunk has: `n` (1-based position), `document_id`, `title`, `filename`, `doc_url`, `md_url`,
    `chunk_number`, `similarity`, `text`.
  - `format_context(chunks)` renders them for `{context}`, in English:
    ```
    [1] Source: "<title>" · chunk <number> · similarity <0.71>
    <chunk text>

    [2] Source: ...
    ```
- **Agent chat flow** (`/api/chat` and `/api/chat/stream`, `agent_id` present):
  - the agent must have at least one document, otherwise 409 `This agent has no documents yet.`;
  - the query is the text of the last user message (the history is not used for retrieval);
  - retrieval runs in the thread pool and before the response starts, so embeddings problems are normal JSON errors;
  - the upstream messages keep the stage 09 shape: system prompt, earlier turns untouched, last user message
    replaced by the filled template; images with an agent are still rejected;
  - the whole-document code (`document_text` in prompts, the single-document builder) is no longer used by chat.
- **Honest refusal:** with no chunk over the threshold the server does not call the model. The stream sends
  `sources` (empty, `refused: true`), one `delta` with the refusal text
  `I do not know: nothing in this agent's documents is relevant to your question.` and `done`.
  `/api/chat` returns the same text.
- **SSE events** (agent chats), in order: `sources`, `prompt`, `delta`..., `usage`, `done`.
  - `sources`: `{"type": "sources", "refused": false, "top_k": 4, "threshold": 0.55, "chunks": [...],
    "closest": {"title", "chunk_number", "similarity"} | null}`.
  - `prompt`: as before, but `context.start`/`context.end` now mark the formatted chunks block in the last message.
  - `/api/chat` responses gain an optional `sources` object with the same shape.
- Tests with the fake embedder and a mocked model server, and docs updates.

## Out of scope
- UI (stage 16), including removing the legacy single-document endpoints and `MAX_DOCUMENT_CHARS`.
- Query rewriting from the history, re-ranking, hybrid search.
- Streaming the refusal token by token.

## Tasks
1. Implement `retrieval.py` and the context formatter.
2. Switch the agent chat path to retrieval and add the 409 and refusal behaviours.
3. Add the `sources` event and the `sources` field of `/api/chat`; adapt the `prompt` event offsets.
4. Write tests; update `README.md` (curl `-N` example showing the events) and `docs/architecture.md`; mark the
   stage `done`.

## Acceptance criteria
- `pytest` passes and includes tests for:
  - with two documents on different topics, a question about one retrieves chunks only from it;
  - `top_k` limits the chunks and the threshold filters them; per-agent values change the result;
  - results are ordered by similarity and carry the provenance fields;
  - the filled prompt contains the formatted chunks and the question, only the last user message is replaced, and
    `context.start`/`context.end` slice exactly the formatted chunks;
  - below-threshold questions: no model request is made, the event sequence is `sources`, `delta`, `done`, and
    `closest` is reported;
  - 409 without documents, 404 for unknown agents, 422 for images, a last message that is not from the user;
  - an embeddings failure is a JSON 502 before streaming; orphan chunks are ignored;
  - the API key never appears in events or logs; requests without `agent_id` behave exactly as before.
- Manual check with Ollama and three documents: a question only one answers returns chunks from that document; a
  question none answers is refused; `prompt_tokens` stays small and does not grow with the number of documents.
- `grep -rn "os.environ\|getenv" app/` still only matches `app/config.py`.

## Notes for the agent
- Embed the query with the agent's `embed_model`, not the current `EMBED_MODEL`.
- Every field and message is in English.
- Do not touch the UI or the legacy endpoints in this stage.
- Write all code, comments and UI text in English.
