"""Schemas for job description matching."""

from pydantic import BaseModel, Field


class JobMatchRequest(BaseModel):
    """Input required to compare a resume with a job description."""

    resume_skills: list[str] = Field(
        ...,
        min_length=1,
        description="Skills extracted from the uploaded resume.",
    )

    job_title: str = Field(
        default="Software Developer",
        min_length=1,
    )

    job_description: str = Field(
        ...,
        min_length=20,
        description="Complete job description.",
    )


class JobMatchResponse(BaseModel):
    """Resume and job matching result."""

    job_title: str
    match_percentage: float
    matched_skills: list[str]
    missing_skills: list[str]
    required_skills: list[str]
    recommendations: list[str]
    message: str