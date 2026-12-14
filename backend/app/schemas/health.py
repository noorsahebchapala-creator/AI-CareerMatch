"""Health and readiness response schemas."""

from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Response payload for service health checks."""

    status: Literal["ok"]
    service: str
    version: str
    environment: str
    semantic_matching_enabled: bool
    llm_provider: str

