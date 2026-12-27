"""Private Supabase Storage helpers for NEXUS AI PDF documents.

All operations target the configured private bucket (default: `nexus-pdfs`).
Security guarantees:
- Validates object paths strictly to block path traversal (`..`, backslashes, leading `/`).
- Uses ONLY short-lived signed upload/download URLs — never permanent public URLs.
- Never logs or exposes Supabase credentials inside error messages.
"""

from typing import Any, Dict, Optional

from app.config import settings
from app.db.supabase_client import (
    SupabaseClientError,
    SupabaseConfigurationError,
    get_supabase_client,
    scrub_supabase_secret,
)


class SupabaseStorageError(RuntimeError):
    """Raised safely when a Supabase Storage operation fails."""


def _resolve_bucket(bucket: Optional[str] = None) -> str:
    """Resolve and validate the private storage bucket name."""
    target = (bucket or settings.supabase_storage_bucket or "").strip()
    if not target:
        raise SupabaseConfigurationError(
            "SUPABASE_STORAGE_BUCKET must be configured to a non-empty private bucket name."
        )
    return target


def _validate_storage_path(storage_path: str) -> str:
    """Ensure the object key is safe and free of path traversal segments."""
    if not isinstance(storage_path, str):
        raise ValueError("Storage path must be a non-empty string.")
    cleaned = storage_path.strip()
    if not cleaned:
        raise ValueError("Storage path cannot be empty.")
    if cleaned.startswith("/") or "\\" in cleaned:
        raise ValueError("Storage path must be a relative POSIX key without leading slashes.")
    if any(part in ("", ".", "..") for part in cleaned.split("/")):
        raise ValueError("Storage path contains invalid or traversal segments.")
    return cleaned


def _extract_signed_url(response: Any) -> str:
    """Extract a signed URL string from Supabase SDK dict/object responses."""
    if isinstance(response, str) and response.strip():
        return response.strip()
    if isinstance(response, dict):
        for key in ("signedURL", "signed_url", "signedUrl", "url"):
            value = response.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    for attr in ("signed_url", "signedURL", "url"):
        value = getattr(response, attr, None)
        if isinstance(value, str) and value.strip():
            return value.strip()
    raise SupabaseStorageError("Supabase Storage response did not include a signed URL.")


def create_signed_upload_url(
    storage_path: str,
    bucket: Optional[str] = None,
    client: Optional[Any] = None,
) -> Dict[str, Any]:
    """Generate a short-lived signed URL for uploading a PDF directly to private storage."""
    clean_path = _validate_storage_path(storage_path)
    target_bucket = _resolve_bucket(bucket)
    supabase = client if client is not None else get_supabase_client()

    try:
        response = supabase.storage.from_(target_bucket).create_signed_upload_url(
            clean_path
        )
    except (SupabaseConfigurationError, SupabaseClientError):
        raise
    except Exception as exc:
        safe_msg = scrub_supabase_secret(str(exc))
        raise SupabaseStorageError(
            f"Failed to create signed upload URL ({type(exc).__name__}): {safe_msg}"
        ) from exc

    signed_url = _extract_signed_url(response)
    token = response.get("token") if isinstance(response, dict) else getattr(response, "token", None)
    returned_path = (
        response.get("path", clean_path)
        if isinstance(response, dict)
        else getattr(response, "path", clean_path)
    )

    return {
        "signed_url": signed_url,
        "token": str(token) if token else None,
        "path": str(returned_path or clean_path),
        "bucket": target_bucket,
    }


def create_signed_download_url(
    storage_path: str,
    expires_in: Optional[int] = None,
    bucket: Optional[str] = None,
    client: Optional[Any] = None,
) -> str:
    """Generate a short-lived signed URL for private inline PDF preview/download.

    Never creates or returns a permanent public URL.
    """
    clean_path = _validate_storage_path(storage_path)
    target_bucket = _resolve_bucket(bucket)
    ttl = settings.signed_url_ttl_seconds if expires_in is None else int(expires_in)
    if ttl <= 0:
        raise ValueError("Signed URL expiration (expires_in) must be a positive integer.")

    supabase = client if client is not None else get_supabase_client()

    try:
        response = supabase.storage.from_(target_bucket).create_signed_url(
            clean_path, ttl
        )
    except (SupabaseConfigurationError, SupabaseClientError):
        raise
    except Exception as exc:
        safe_msg = scrub_supabase_secret(str(exc))
        raise SupabaseStorageError(
            f"Failed to create signed download URL ({type(exc).__name__}): {safe_msg}"
        ) from exc

    return _extract_signed_url(response)


def download_pdf_bytes(
    storage_path: str,
    bucket: Optional[str] = None,
    client: Optional[Any] = None,
) -> bytes:
    """Download a stored PDF object from the private bucket directly into memory."""
    clean_path = _validate_storage_path(storage_path)
    target_bucket = _resolve_bucket(bucket)
    supabase = client if client is not None else get_supabase_client()

    try:
        data = supabase.storage.from_(target_bucket).download(clean_path)
    except (SupabaseConfigurationError, SupabaseClientError):
        raise
    except Exception as exc:
        safe_msg = scrub_supabase_secret(str(exc))
        raise SupabaseStorageError(
            f"Failed to download PDF from storage ({type(exc).__name__}): {safe_msg}"
        ) from exc

    if not isinstance(data, (bytes, bytearray)) or len(data) == 0:
        raise SupabaseStorageError(
            f"Downloaded PDF object '{clean_path}' is empty or invalid."
        )

    return bytes(data)


def upload_pdf_bytes(
    storage_path: str,
    data: bytes,
    bucket: Optional[str] = None,
    client: Optional[Any] = None,
) -> str:
    """Upload PDF bytes directly to the private bucket (used for small-file fallback)."""
    clean_path = _validate_storage_path(storage_path)
    if not isinstance(data, (bytes, bytearray)) or len(data) == 0:
        raise ValueError("PDF byte payload cannot be empty.")
    target_bucket = _resolve_bucket(bucket)
    supabase = client if client is not None else get_supabase_client()

    try:
        supabase.storage.from_(target_bucket).upload(
            path=clean_path,
            file=bytes(data),
            file_options={"content-type": "application/pdf", "upsert": "true"},
        )
    except (SupabaseConfigurationError, SupabaseClientError):
        raise
    except Exception as exc:
        safe_msg = scrub_supabase_secret(str(exc))
        raise SupabaseStorageError(
            f"Failed to upload PDF to storage ({type(exc).__name__}): {safe_msg}"
        ) from exc

    return clean_path


def delete_pdf_object(
    storage_path: str,
    bucket: Optional[str] = None,
    client: Optional[Any] = None,
) -> bool:
    """Delete a PDF object from the private bucket.

    Returns True when a deletion response is received without error.
    """
    clean_path = _validate_storage_path(storage_path)
    target_bucket = _resolve_bucket(bucket)
    supabase = client if client is not None else get_supabase_client()

    try:
        result = supabase.storage.from_(target_bucket).remove([clean_path])
    except (SupabaseConfigurationError, SupabaseClientError):
        raise
    except Exception as exc:
        safe_msg = scrub_supabase_secret(str(exc))
        raise SupabaseStorageError(
            f"Failed to delete PDF from storage ({type(exc).__name__}): {safe_msg}"
        ) from exc

    if isinstance(result, list):
        return len(result) > 0
    return bool(result)
