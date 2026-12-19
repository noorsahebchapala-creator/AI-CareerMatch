
"""Aggregated v1 API router."""

from fastapi import APIRouter

from app.api.v1 import health, resumes, jobs, auth, admin

api_router = APIRouter()

api_router.include_router(health.router)
api_router.include_router(resumes.router)
api_router.include_router(jobs.router)
api_router.include_router(auth.router)
api_router.include_router(admin.router)
