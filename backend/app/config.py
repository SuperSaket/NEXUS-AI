"""Centralized environment and path configuration for the NEXUS AI backend."""

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

from dotenv import load_dotenv

# Base paths resolved relative to backend/ so commands work from any directory.
BACKEND_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BACKEND_DIR / ".env"

# Load variables from backend/.env if present.
load_dotenv(dotenv_path=ENV_FILE)


def _parse_cors_origins(raw: str) -> List[str]:
    """Convert a comma-separated origin string into a cleaned list."""
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


@dataclass(frozen=True)
class Settings:
    """Immutable application settings loaded from environment variables."""

    app_name: str = os.getenv("APP_NAME", "NEXUS AI API")
    app_version: str = os.getenv("APP_VERSION", "0.2.0")
    app_env: str = os.getenv("APP_ENV", "development")

    host: str = os.getenv("HOST", "127.0.0.1")
    port: int = int(os.getenv("PORT", "8000"))

    cors_origins: List[str] = field(
        default_factory=lambda: _parse_cors_origins(
            os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
        )
    )

    # Active backend storage/vector/embedding provider ("local" or "supabase").
    storage_backend: str = os.getenv("STORAGE_BACKEND", "local").strip().lower()

    # Google Gemini configuration (never sent to frontend responses).
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
    gemini_embedding_model: str = os.getenv(
        "GEMINI_EMBEDDING_MODEL", "gemini-embedding-001"
    ).strip()
    embedding_dimensions: int = int(os.getenv("EMBEDDING_DIMENSIONS", "768"))

    # Supabase configuration (service role key is strictly backend-only).
    supabase_url: str = os.getenv("SUPABASE_URL", "").strip()
    supabase_service_role_key: str = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    supabase_storage_bucket: str = os.getenv(
        "SUPABASE_STORAGE_BUCKET", "nexus-pdfs"
    ).strip()
    signed_url_ttl_seconds: int = int(os.getenv("SIGNED_URL_TTL_SECONDS", "300"))

    # Authentication feature flag (keep false until frontend auth cutover is ready).
    auth_enabled: bool = os.getenv("AUTH_ENABLED", "false").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    supabase_jwt_issuer: str = os.getenv("SUPABASE_JWT_ISSUER", "").strip()
    supabase_jwks_url: str = os.getenv("SUPABASE_JWKS_URL", "").strip()

    # Retrieval gating threshold (recalibrate when switching embedding models).
    min_relevance_score: float = float(os.getenv("MIN_RELEVANCE_SCORE", "0.15"))

    # Embeddings & ChromaDB configuration (legacy local stack kept until cutover).
    embedding_model: str = os.getenv(
        "EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2"
    ).strip()
    chroma_collection_name: str = os.getenv(
        "CHROMA_COLLECTION_NAME", "nexus_documents"
    ).strip()

    # Upload & chunking settings.
    max_upload_size_mb: int = int(os.getenv("MAX_UPLOAD_SIZE_MB", "25"))
    chunk_size: int = int(os.getenv("CHUNK_SIZE", "800"))
    chunk_overlap: int = int(os.getenv("CHUNK_OVERLAP", "120"))

    # Storage paths.
    storage_dir: Path = BACKEND_DIR / "storage"
    upload_dir: Path = BACKEND_DIR / "storage" / "uploads"
    chroma_dir: Path = BACKEND_DIR / "storage" / "chroma"
    registry_path: Path = BACKEND_DIR / "storage" / "documents_registry.json"

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def gemini_configured(self) -> bool:
        """Boolean indicator only; never expose the API key itself."""
        return bool(self.gemini_api_key)

    @property
    def supabase_configured(self) -> bool:
        """Boolean indicator only; never expose Supabase credentials."""
        return bool(self.supabase_url and self.supabase_service_role_key)

    @property
    def use_supabase(self) -> bool:
        """Return True when Supabase Storage, Postgres, and pgvector are active."""
        return (self.storage_backend or "local").strip().lower() == "supabase"

    @property
    def resolved_jwt_issuer(self) -> str:
        """Return configured Supabase JWT issuer, defaulting to {SUPABASE_URL}/auth/v1."""
        if self.supabase_jwt_issuer:
            return self.supabase_jwt_issuer.rstrip("/")
        if self.supabase_url:
            return f"{self.supabase_url.rstrip('/')}/auth/v1"
        return ""

    @property
    def resolved_jwks_url(self) -> str:
        """Return configured JWKS URL, defaulting to Supabase Auth's public JWKS endpoint."""
        if self.supabase_jwks_url:
            return self.supabase_jwks_url
        issuer = self.resolved_jwt_issuer
        return f"{issuer}/.well-known/jwks.json" if issuer else ""

    def ensure_storage_dirs(self) -> None:
        """Guarantee that local upload and vector storage directories exist."""
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.chroma_dir.mkdir(parents=True, exist_ok=True)


settings = Settings()
