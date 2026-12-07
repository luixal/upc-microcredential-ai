"""Model catalogue endpoint."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.dependencies import get_llm_client
from app.services.llm_client import LLMClient

router = APIRouter(prefix="/api", tags=["models"])


class ModelOption(BaseModel):
    """One model exposed by the model server."""

    id: str
    running: bool
    supports_images: bool | None


class ModelsResponse(BaseModel):
    """Body of ``GET /api/models``."""

    models: list[ModelOption]


@router.get("/models", response_model=ModelsResponse)
async def models(client: LLMClient = Depends(get_llm_client)) -> ModelsResponse:
    """Proxy the model server's model list (FR-5)."""
    catalogue = await client.list_models()
    return ModelsResponse(
        models=[
            ModelOption(
                id=model.id,
                running=model.running,
                supports_images=model.supports_images,
            )
            for model in catalogue
        ]
    )