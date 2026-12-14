"""Centralized application and AI model configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_DIR = Path(__file__).resolve().parents[2]
_REPO_ROOT = _BACKEND_DIR.parent


class Settings(BaseSettings):
    """Application settings with safe defaults and environment-variable overrides."""

    model_config = SettingsConfigDict(
        env_file=(_REPO_ROOT / ".env", _BACKEND_DIR / ".env", ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "AI CareerMatch"
    app_version: str = "0.1.0"
    app_env: Literal["development", "testing", "staging", "production"] = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    backend_cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )

    # Persistence
    database_url: str = "sqlite:///./ai_careermatch.db"

    # Security (override jwt_secret_key in production via environment variables)
    jwt_secret_key: str = "dev-insecure-change-me"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    # File upload & PDF extraction constraints
    max_resume_size_mb: int = 5
    max_pdf_pages: int = 50
    min_extracted_chars_for_text_pdf: int = 30
    allowed_resume_extensions: list[str] = Field(default_factory=lambda: [".pdf"])
    allowed_resume_content_types: list[str] = Field(
        default_factory=lambda: [
            "application/pdf",
            "application/x-pdf",
            "application/octet-stream",
        ]
    )
    upload_dir: str = "uploads"

    # AI Engine configuration (isolated from business logic; LLM is optional)
    embedding_model_name: str = "sentence-transformers/all-MiniLM-L6-v2"
    enable_semantic_matching: bool = True
    llm_provider: Literal["none", "openai", "gemini"] = "none"
    llm_api_key: str | None = None

    @property
    def max_resume_size_bytes(self) -> int:
        """Maximum allowed resume upload size in bytes."""
        return self.max_resume_size_mb * 1024 * 1024


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()

