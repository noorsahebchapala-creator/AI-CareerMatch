
"""Pydantic schemas for PDF resume upload and extracted text review."""

from typing import Literal

from pydantic import BaseModel, Field


class ResumePageText(BaseModel):
    """Extracted text details for a single PDF page."""

    page_number: int = Field(..., ge=1)
    character_count: int = Field(..., ge=0)
    text: str


class ResumeUploadResponse(BaseModel):
    """Response returned after processing a PDF resume."""

    resume_id: str
    filename: str
    file_size_bytes: int = Field(..., ge=1)
    content_hash_sha256: str

    page_count: int = Field(..., ge=1)
    character_count: int = Field(..., ge=0)
    word_count: int = Field(..., ge=0)

    extraction_status: Literal["success", "scanned_or_low_text"]
    is_scanned_or_low_text: bool
    warning: str | None = None

    extracted_text: str
    pages: list[ResumePageText]

    name: str | None = None
    email: str | None = None
    phone: str | None = None
    skills: list[str] = Field(default_factory=list)
    education: str | None = None
    projects: str | None = None
    experience: str | None = None
