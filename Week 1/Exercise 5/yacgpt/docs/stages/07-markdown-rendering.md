# Stage 07 - Markdown rendering

> Written after the implementation, to keep the stage history complete. Released in 1.0.1.

## Goal
Assistant replies are rendered as Markdown (headings, lists, tables, code blocks...) while they stream, without
adding dependencies and without letting the model inject HTML.

Covers: NFR-5 (UI polish).

## Scope (in)
- `web/js/markdown.js`: a dependency-free renderer exposing `renderMarkdown(source) -> html string`.
  - Block syntax: headings `#`-`######`, paragraphs (single newlines become `<br>`), unordered and ordered
    lists, blockquotes (rendered recursively), horizontal rules, GFM tables, and fenced code blocks
    (``` or `~~~`) with an optional language.
  - Inline syntax: `**bold**`, `__bold__`, `*italic*`, `_italic_`, `~~strike~~`, `` `code` `` and
    `[text](url)` links.
  - Code blocks render as a dark block with the language label and a **Copy** button.
- Security:
  - the source is HTML-escaped **before** any markup is generated, so raw HTML from the model is shown as text;
  - links are limited to `http:`, `https:` and `mailto:`; anything else is shown as plain text;
  - links open in a new tab with `rel="noopener noreferrer"`;
  - inline code and links are protected by placeholders so their content is not re-processed.
- Integration in `web/js/app.js`:
  - only assistant replies are rendered as Markdown; user messages, errors and the "Thinking..." text stay
    plain text (`textContent`);
  - while streaming, re-renders are coalesced with `requestAnimationFrame`; a final render happens when the
    stream ends or is stopped;
  - the conversation history and the sidebar log keep the raw Markdown text;
  - the Copy button uses the Clipboard API with an `execCommand` fallback and shows "Copied" briefly.
- Styles for headings, lists, quotes, tables, inline code and code blocks in the existing soft UI.
- Docs updates.

## Out of scope
- Syntax highlighting inside code blocks.
- Nested lists, task lists, footnotes, math, diagrams.
- Markdown images and raw HTML passthrough.
- Rendering Markdown in user messages.

## Tasks
1. Implement `markdown.js` with the escaping and link rules.
2. Load it in `index.html` before `app.js` and render assistant replies with it, including the streaming and
   final renders and the Copy button.
3. Add the Markdown and code block styles.
4. Update `README.md` and `docs/architecture.md`; mark the stage `done`.

## Acceptance criteria
- No backend change is required and `pytest` still passes.
- Rendering a sample with heading, bold, italic, strike, inline code, list, table, quote, fenced code, a valid
  link and a `javascript:` link produces the expected elements; the `javascript:` link is plain text.
- A reply containing `<img src=x onerror=alert(1)>` shows that text literally and creates no element.
- Markdown renders progressively while streaming without flicker, and stopping a reply leaves it rendered.
- **Copy** puts the code of its block in the clipboard.
- The user's message `**not bold**` is displayed literally.
- `node --check` passes for all JS files and the browser console shows no errors.

## Notes for the agent
- Do not add a Markdown or sanitizer library.
- Escape first, then add markup; never insert unescaped model text into `innerHTML`.
- Write all code, comments and UI text in English.