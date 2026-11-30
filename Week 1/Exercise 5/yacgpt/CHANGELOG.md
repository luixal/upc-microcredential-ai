# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.0.1] - 2026-11-30

First release: the stage 01 skeleton. The app starts, reports its health and
serves a placeholder page; there is no chat functionality yet.

### Added

- FastAPI app factory (`create_app`) with `GET /health` returning
  `{"status": "ok"}` and static files from `web/` served at `/`.
- Placeholder frontend: `web/index.html`, `web/css/style.css`, `web/js/app.js`.
- Configuration via environment variables in `app/config.py`
  (`MODELS_API_URL`, `MODELS_API_KEY`, `DEFAULT_MODEL`, `REQUEST_TIMEOUT`,
  `HOST`, `PORT`, `LOG_LEVEL`), documented in `.env.example`.
- Logging configured from `LOG_LEVEL`; `python -m app` starts uvicorn using
  `HOST` and `PORT`.
- Docker support: non-root `python:3.12-slim` image and a `docker-compose.yml`
  with an optional `.env` and host access for an Ollama server running outside
  the container.
- Tests covering `/health`, the static routes and the settings (defaults,
  environment overrides, empty `DEFAULT_MODEL`, API key redaction).
- `README.md` with local, test and Docker instructions, and `docs/architecture.md`
  with the structure and stage 01 decisions.
- Troubleshooting note about browser-blocked ports such as `6666`
  (`ERR_UNSAFE_PORT`).
