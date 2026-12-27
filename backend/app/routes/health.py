"""Health check endpoint confirming backend availability and config status."""

from fastapi import APIRouter

from app.config import settings
from app.models.schemas import HealthResponse

router = APIRouter(prefix="/api", tags=["Health"])


@router.get("/health", response_model=HealthResponse, summary="Check backend health")
async def health_check() -> HealthResponse:
    """Confirm the FastAPI service is running and report safe status flags."""
    storage_ready = (
        settings.supabase_configured
        if settings.use_supabase
        else (settings.upload_dir.exists() and settings.chroma_dir.exists())
    )
    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        version=settings.app_version,
        phase="Phase 8 — RAG Backend & API",
        environment=settings.app_env,
        storage_ready=storage_ready,
        gemini_configured=settings.gemini_configured,
        gemini_model=settings.gemini_model,
    )
