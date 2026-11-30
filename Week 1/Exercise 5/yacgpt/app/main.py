"""FastAPI application factory."""

import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.config import Settings, get_settings

WEB_DIR = Path(__file__).resolve().parent.parent / "web"

logger = logging.getLogger(__name__)


def configure_logging(level: str) -> None:
    """Configure root logging from the ``LOG_LEVEL`` setting."""
    logging.basicConfig(
        level=level.upper(),
        format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the FastAPI application.

    Accepting ``settings`` keeps tests independent from the environment.
    """
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(title="YACGPT", version=__version__)

    @app.get("/health")
    async def health() -> dict[str, str]:
        """Report that the service is up (FR-7)."""
        return {"status": "ok"}

    # Mounted last so it cannot shadow API routes.
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")

    logger.info("YACGPT ready, serving static files from %s", WEB_DIR)
    return app


app = create_app()