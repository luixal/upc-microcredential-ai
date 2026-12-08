"""FastAPI application factory."""

import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.config import Settings, get_settings
from app.routers import chat
from app.routers.agents import router as agents_router
from app.routers.config import router as config_router
from app.routers.models import router as models_router
from app.services.embeddings import EmbeddingError
from app.services.ingestion import IngestionError
from app.services.llm_client import ModelServerError
from app.static_files import SafeStaticFiles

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

    app = FastAPI(title="Easy RAG", version=__version__)

    # Make the injected settings the ones the routers and dependencies receive.
    app.dependency_overrides[get_settings] = lambda: settings

    @app.exception_handler(ModelServerError)
    async def model_server_error_handler(
        request: Request, exc: ModelServerError
    ) -> JSONResponse:
        """Translate model server failures into ``{"detail": ...}`` responses."""
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    @app.exception_handler(EmbeddingError)
    async def embedding_error_handler(
        request: Request, exc: EmbeddingError
    ) -> JSONResponse:
        """Translate embeddings failures into ``{"detail": ...}`` responses."""
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    @app.exception_handler(IngestionError)
    async def ingestion_error_handler(
        request: Request, exc: IngestionError
    ) -> JSONResponse:
        """Translate ingestion failures into ``{"detail": ...}`` responses."""
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    @app.get("/health")
    async def health() -> dict[str, str]:
        """Report that the service is up (FR-7)."""
        return {"status": "ok"}

    app.include_router(chat.router)
    app.include_router(config_router)
    app.include_router(models_router)
    app.include_router(agents_router)

    # Uploaded documents (created on first upload; the app boots without it).
    app.mount(
        "/static",
        SafeStaticFiles(
            directory=Path(settings.data_dir) / "static", check_dir=False
        ),
        name="static",
    )

    # Mounted last so it cannot shadow API routes.
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")

    logger.info("Easy RAG ready, serving static files from %s", WEB_DIR)
    return app


app = create_app()