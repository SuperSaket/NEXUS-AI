"""FastAPI application entry point for NEXUS AI."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import settings
from app.routes import chat, documents, evaluation, health, search


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Ensure local storage folders exist before handling requests (local mode only)."""
    if not settings.use_supabase:
        settings.ensure_storage_dirs()
    yield


# Hide interactive API documentation in production when authentication is enabled.
_hide_api_docs = (
    settings.app_env.strip().lower() == "production" and settings.auth_enabled
)

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=(
        "Modular FastAPI backend for NEXUS AI — Intelligent Document Research Assistant. "
        "Provides PDF upload, extraction, word-based chunking, Sentence Transformers embeddings, "
        "persistent ChromaDB vector search, and grounded Google Gemini RAG chat."
    ),
    docs_url=None if _hide_api_docs else "/docs",
    redoc_url=None if _hide_api_docs else "/redoc",
    openapi_url=None if _hide_api_docs else "/openapi.json",
    lifespan=lifespan,
)

# Allow the local Vite React frontend to call this API during development.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
    """Return a clean JSON error response without exposing secrets or tracebacks."""
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "detail": "An unexpected internal server error occurred.",
            "error_type": type(exc).__name__,
        },
    )


# Register modular API routers.
app.include_router(health.router)
app.include_router(documents.router)
app.include_router(search.router)
app.include_router(chat.router)
app.include_router(evaluation.router)


@app.get("/", tags=["Root"], summary="API welcome message")
async def root():
    return {
        "name": settings.app_name,
        "version": settings.app_version,
        "phase": "Phase 8 — RAG Backend & API",
        "docs": "/docs",
        "health": "/api/health",
    }
