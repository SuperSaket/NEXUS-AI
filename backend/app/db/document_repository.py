"""Supabase PostgreSQL repository for the `public.documents` metadata table.

Mirrors the dictionary shape previously stored in `documents_registry.json` so
document routes, processing, indexing, and evaluation remain backward compatible.

Security guarantees:
- Uses only the backend-only service-role Supabase client.
- Validates UUID document IDs before querying.
- Never logs or exposes credentials in errors.
"""

import uuid
from typing import Any, Dict, List, Optional

from app.db.supabase_client import (
    SupabaseClientError,
    SupabaseConfigurationError,
    get_supabase_client,
    scrub_supabase_secret,
)

DOCUMENTS_TABLE = "documents"
_ALLOWED_COLUMNS = {
    "document_id",
    "owner_id",
    "filename",
    "storage_path",
    "size_bytes",
    "page_count",
    "extracted_pages",
    "total_chunks",
    "indexed_chunks",
    "status",
    "uploaded_at",
    "processed_at",
    "indexed_at",
}


class DocumentRepositoryError(RuntimeError):
    """Raised safely when a `public.documents` database operation fails."""


def _validate_uuid(document_id: str) -> str:
    try:
        return str(uuid.UUID(str(document_id).strip()))
    except (ValueError, AttributeError) as exc:
        raise ValueError("Invalid document_id format.") from exc


def _get_client(client: Optional[Any] = None):
    return client if client is not None else get_supabase_client()


def _wrap_error(prefix: str, exc: Exception) -> DocumentRepositoryError:
    safe_msg = scrub_supabase_secret(str(exc))
    return DocumentRepositoryError(f"{prefix} ({type(exc).__name__}): {safe_msg}")


def _filter_payload(record: Dict[str, Any]) -> Dict[str, Any]:
    """Keep only valid `public.documents` columns and map legacy keys cleanly."""
    payload: Dict[str, Any] = {}
    for key, value in record.items():
        if key == "stored_filename" and "storage_path" not in record:
            payload["storage_path"] = str(value)
        elif key in _ALLOWED_COLUMNS:
            payload[key] = value
    return payload


def _normalize_row(row: Dict[str, Any]) -> Dict[str, Any]:
    """Ensure rows returned from Supabase include consistent legacy-friendly fields."""
    item = dict(row)
    storage_path = str(item.get("storage_path") or f"{item.get('document_id', '')}.pdf")
    item["storage_path"] = storage_path
    item.setdefault("stored_filename", storage_path)
    return item


def create_document_record(
    record: Dict[str, Any],
    client: Optional[Any] = None,
) -> Dict[str, Any]:
    """Insert a new metadata row into `public.documents`."""
    payload = _filter_payload(record)
    payload["document_id"] = _validate_uuid(str(payload.get("document_id") or ""))
    if payload.get("owner_id") is not None:
        payload["owner_id"] = _validate_uuid(str(payload["owner_id"]))
    supabase = _get_client(client)

    try:
        response = supabase.table(DOCUMENTS_TABLE).insert(payload).execute()
        rows = getattr(response, "data", None) or []
        return _normalize_row(rows[0] if rows else payload)
    except (SupabaseConfigurationError, SupabaseClientError):
        raise
    except Exception as exc:
        raise _wrap_error("Failed to create document record in Supabase", exc) from exc


def list_document_records(
    owner_id: Optional[str] = None,
    client: Optional[Any] = None,
) -> List[Dict[str, Any]]:
    """Return document metadata records ordered newest-first, scoped by owner_id when set."""
    supabase = _get_client(client)
    try:
        query = supabase.table(DOCUMENTS_TABLE).select("*")
        if owner_id is not None:
            query = query.eq("owner_id", _validate_uuid(owner_id))
        response = query.order("uploaded_at", desc=True).execute()
        rows = getattr(response, "data", None) or []
        return [_normalize_row(row) for row in rows]
    except (SupabaseConfigurationError, SupabaseClientError):
        raise
    except Exception as exc:
        raise _wrap_error("Failed to list document records from Supabase", exc) from exc


def get_document_record(
    document_id: str,
    owner_id: Optional[str] = None,
    client: Optional[Any] = None,
) -> Optional[Dict[str, Any]]:
    """Fetch a single document metadata row by UUID (and owner_id when set)."""
    valid_id = _validate_uuid(document_id)
    supabase = _get_client(client)
    try:
        query = (
            supabase.table(DOCUMENTS_TABLE)
            .select("*")
            .eq("document_id", valid_id)
        )
        if owner_id is not None:
            query = query.eq("owner_id", _validate_uuid(owner_id))
        response = query.limit(1).execute()
        rows = getattr(response, "data", None) or []
        return _normalize_row(rows[0]) if rows else None
    except (SupabaseConfigurationError, SupabaseClientError):
        raise
    except Exception as exc:
        raise _wrap_error(
            f"Failed to fetch document record '{valid_id}'", exc
        ) from exc


def update_document_record(
    document_id: str,
    updates: Dict[str, Any],
    owner_id: Optional[str] = None,
    client: Optional[Any] = None,
) -> Optional[Dict[str, Any]]:
    """Update status/processing/indexing fields on a `public.documents` row.

    Ownership (`owner_id`) can never be overwritten through updates.
    """
    valid_id = _validate_uuid(document_id)
    payload = _filter_payload(updates)
    payload.pop("document_id", None)
    payload.pop("owner_id", None)
    if not payload:
        return get_document_record(valid_id, owner_id=owner_id, client=client)

    supabase = _get_client(client)
    try:
        query = (
            supabase.table(DOCUMENTS_TABLE)
            .update(payload)
            .eq("document_id", valid_id)
        )
        if owner_id is not None:
            query = query.eq("owner_id", _validate_uuid(owner_id))
        response = query.execute()
        rows = getattr(response, "data", None) or []
        return _normalize_row(rows[0]) if rows else None
    except (SupabaseConfigurationError, SupabaseClientError):
        raise
    except Exception as exc:
        raise _wrap_error(
            f"Failed to update document record '{valid_id}'", exc
        ) from exc


def delete_document_record(
    document_id: str,
    owner_id: Optional[str] = None,
    client: Optional[Any] = None,
) -> bool:
    """Delete a document metadata row from `public.documents` (scoped by owner_id when set)."""
    valid_id = _validate_uuid(document_id)
    supabase = _get_client(client)
    try:
        query = (
            supabase.table(DOCUMENTS_TABLE)
            .delete()
            .eq("document_id", valid_id)
        )
        if owner_id is not None:
            query = query.eq("owner_id", _validate_uuid(owner_id))
        response = query.execute()
        rows = getattr(response, "data", None) or []
        return len(rows) > 0
    except (SupabaseConfigurationError, SupabaseClientError):
        raise
    except Exception as exc:
        raise _wrap_error(
            f"Failed to delete document record '{valid_id}'", exc
        ) from exc
