"""Health and readiness probe endpoints."""

from fastapi import APIRouter, Depends

from app.api.deps import get_app_settings
from app.core.config import Settings
from app.schemas.health import HealthResponse

router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthResponse, summary="Service health check")
def health_check(settings: Settings = Depends(get_app_settings)) -> HealthResponse:
    """Return service status and non-sensitive runtime configuration metadata."""
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        semantic_matching_enabled=settings.enable_semantic_matching,
        llm_provider=settings.llm_provider,
    )

