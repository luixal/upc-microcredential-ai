# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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
