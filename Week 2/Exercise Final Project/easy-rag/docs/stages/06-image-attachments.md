# Stage 06 - Image attachments

> Written after the implementation, to keep the stage history complete. Released in 1.0.0.

## Goal
First multimodal support: the user attaches images to a message, from a button or by dragging them into the
conversation, and only when the selected model can read them.

Covers: FR-9 (images as chat input).

## Scope (in)
- `app/schemas.py`: a message `content` is either a string or a list of OpenAI-style parts:
  `{"type": "text", "text": "..."}` and `{"type": "image_url", "image_url": {"url": "..."}}`.
  Empty lists, empty text parts and unknown part types -> 422. Parts are forwarded to the model unchanged.
- `MAX_MESSAGE_CHARS` counts the **text** of a message only, so base64 images never trip it.
- `GET /api/models` adds `supports_images` per model: `true`, `false` or `null` (unknown).
  - Best effort through Ollama's `POST /api/show` (`capabilities` contains `"vision"`), only when the base URL
    ends in `/v1`; short timeout, no credentials, run in parallel for all models.
  - Any failure or missing data gives `null`, never an error.
- Composer image button at the left end of the input pill, styled like the model picker:
  - opens the file chooser (`image/*`, multiple); up to 4 images per message, 10 MB each;
  - large images are downscaled in the browser (longest side 1400 px, JPEG quality 0.85);
  - thumbnails with a remove button appear above the input and are cleared after sending and on **New chat**;
  - dragging files over the conversation highlights it, and dropping adds them.
- Capability handling: the button is disabled with a tooltip when `supports_images` is `false` for the selected
  model; dropping files then shows a readable error. With `null` it stays enabled and the model server decides.
- The user bubble shows the thumbnails; the message is sent as `[text part, image parts...]`. A text part is
  still required.
- The sidebar request log redacts base64 data (`data:image/png;base64,...`); the context size is shown in
  readable units (`15.1 kB`); token estimates use the text only.
- Tests with a mocked model server and docs updates.

## Out of scope
- Audio, video, PDF or other attachments.
- Uploading images to the server or storing them.
- Image generation.
- Combining images with agents (reconsidered in the agents stages).

## Tasks
1. Extend the message schema and the char-limit check.
2. Add `supports_images` to the model list.
3. Build the button, previews, drag and drop, downscaling and capability handling.
4. Render thumbnails in user messages and redact base64 in the log.
5. Write tests; update `README.md` and `docs/architecture.md`; mark the stage `done`.

## Acceptance criteria
- `pytest` passes and includes tests for: a multimodal message forwarded unchanged, image parts not counting
  toward `MAX_MESSAGE_CHARS`, long text parts still rejected, invalid content (empty list, empty text, unknown
  type) -> 422, and `supports_images` true/false/null cases including failing lookups.
- In the browser with a mocked server: the button is disabled for a model without vision and enabled for one
  with it; picking or dropping an image shows a thumbnail; the model receives the image part; the thumbnail
  stays in the sent message; the log shows `data:image/...;base64,...` instead of the payload.
- Dropping an image while the selected model has no vision shows an error and attaches nothing.
- More than 4 images or a file over 10 MB are rejected with a readable message.
- Chats without images behave exactly as before.

## Notes for the agent
- Capability detection must never block or break the model list.
- Do not add dependencies; use `FileReader` and a canvas for the downscale.
- Write all code, comments and UI text in English.