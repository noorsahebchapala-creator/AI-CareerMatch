"""Shared FastAPI dependencies for configuration and request context."""

from fastapi import Request

from app.core.config import Settings, get_settings


def get_app_settings(request: Request) -> Settings:
    """Return app-scoped settings so test overrides propagate to endpoints."""
    settings = getattr(request.app.state, "settings", None)
    if isinstance(settings, Settings):
        return settings
    return get_settings()

