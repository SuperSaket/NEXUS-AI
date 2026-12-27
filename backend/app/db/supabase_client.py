"""Lazy singleton Supabase client for backend-only database and storage access.

Security guarantees:
- Reads SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY strictly from settings/env.
- Never logs, prints, or exposes credential values (even in error messages).
- Imports the `supabase` SDK lazily so legacy local routes and tests work cleanly
  without requiring Supabase to be configured or installed upfront.
"""

from typing import Optional

from app.config import settings

_supabase_client = None
_client_signature = None


class SupabaseConfigurationError(RuntimeError):
    """Raised safely when required Supabase environment variables are missing or invalid."""


class SupabaseClientError(RuntimeError):
    """Raised safely when Supabase client initialization fails."""


def scrub_supabase_secret(message: str) -> str:
    """Replace any occurrence of the service role key inside an error message."""
    key = settings.supabase_service_role_key.strip()
    if key and key in message:
        return message.replace(key, "[REDACTED]")
    return message


def _validate_credentials(url: str, service_role_key: str) -> None:
    """Validate presence and basic shape of required Supabase settings."""
    missing = []
    if not url:
        missing.append("SUPABASE_URL")
    if not service_role_key:
        missing.append("SUPABASE_SERVICE_ROLE_KEY")
    if missing:
        joined = ", ".join(missing)
        raise SupabaseConfigurationError(
            f"Missing required Supabase environment variable(s): {joined}."
        )
    if not (url.startswith("https://") or url.startswith("http://")):
        raise SupabaseConfigurationError(
            "SUPABASE_URL must start with https:// or http://."
        )


def get_supabase_client(
    url: Optional[str] = None,
    service_role_key: Optional[str] = None,
):
    """Return a cached singleton Supabase client using backend-only credentials."""
    global _supabase_client, _client_signature

    resolved_url = (settings.supabase_url if url is None else url).strip()
    resolved_key = (
        settings.supabase_service_role_key
        if service_role_key is None
        else service_role_key
    ).strip()

    _validate_credentials(resolved_url, resolved_key)
    signature = (resolved_url, resolved_key)

    if _supabase_client is not None and _client_signature == signature:
        return _supabase_client

    try:
        from supabase import create_client
    except ImportError as exc:
        raise SupabaseClientError(
            "The 'supabase' Python package is not installed. "
            "Install it before enabling Supabase storage or pgvector."
        ) from exc

    try:
        _supabase_client = create_client(resolved_url, resolved_key)
        _client_signature = signature
        return _supabase_client
    except Exception as exc:
        safe_msg = scrub_supabase_secret(str(exc))
        raise SupabaseClientError(
            f"Failed to initialize Supabase client ({type(exc).__name__}): {safe_msg}"
        ) from exc


def reset_supabase_client() -> None:
    """Clear the cached singleton client (primarily for isolated unit tests)."""
    global _supabase_client, _client_signature
    _supabase_client = None
    _client_signature = None
