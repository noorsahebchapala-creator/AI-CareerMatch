"""FastAPI application factory and entrypoint configuration."""

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Handle application startup and shutdown lifecycle events."""
    settings: Settings = app.state.settings
    configure_logging(debug=settings.debug)
    yield


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    resolved_settings = settings or get_settings()

    application = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.app_version,
        description="AI-Powered Resume Analyzer & Intelligent Job Matching Platform",
        lifespan=lifespan,
    )
    application.state.settings = resolved_settings

    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.backend_cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.get("/", tags=["Root"], summary="API root metadata")
    def read_root() -> dict[str, str]:
        """Provide basic service identification and documentation links."""
        return {
            "service": resolved_settings.app_name,
            "version": resolved_settings.app_version,
            "docs_url": "/docs",
            "health_url": f"{resolved_settings.api_v1_prefix}/health",
        }

    application.include_router(api_router, prefix=resolved_settings.api_v1_prefix)
    return application


app = create_app()

