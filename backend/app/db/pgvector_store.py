"""Supabase PostgreSQL + pgvector store matching ChromaDB's service contract.

Targets the existing Supabase database objects:
- Table: `public.document_chunks`
- RPC:   `public.match_document_chunks(query_embedding, match_count, filter_document_ids)`
- RPC:   `public.get_vector_storage_bytes()`
- Extension: `pgvector` (v0.8.2 in `extensions` schema) with 768-D vectors.

Security guarantees:
- Uses the backend-only service-role Supabase client (never publishable/anon key).
- Never logs, prints, or exposes credentials inside error messages.
"""

import json
import uuid
from typing import Any, Dict, List, Optional

from app.config import settings
from app.db.supabase_client import (
    SupabaseClientError,
    SupabaseConfigurationError,
    get_supabase_client,
    scrub_supabase_secret,
)

CHUNKS_TABLE = "document_chunks"
DOCUMENTS_TABLE = "documents"
MATCH_RPC = "match_document_chunks"
STORAGE_BYTES_RPC = "get_vector_storage_bytes"
DEFAULT_UPSERT_BATCH_SIZE = 100


def _get_owned_document_ids(
    owner_id: str,
    document_ids: Optional[List[str]] = None,
    client: Optional[Any] = None,
) -> List[str]:
    """Return document UUIDs owned by `owner_id`, optionally intersected with `document_ids`."""
    valid_owner = _validate_uuid(owner_id)
    supabase = _get_client(client)
    try:
        query = (
            supabase.table(DOCUMENTS_TABLE)
            .select("document_id")
            .eq("owner_id", valid_owner)
        )
        if document_ids:
            clean_ids = [_validate_uuid(doc_id) for doc_id in document_ids]
            if len(clean_ids) == 1:
                query = query.eq("document_id", clean_ids[0])
            else:
                query = query.in_("document_id", clean_ids)
        response = query.execute()
        rows = getattr(response, "data", None) or []
        return [str(r.get("document_id")) for r in rows if r.get("document_id")]
    except (SupabaseConfigurationError, SupabaseClientError):
        raise
    except Exception as exc:
        raise _wrap_error("Failed to verify owned document IDs", exc) from exc


class PgVectorStoreError(RuntimeError):
    """Raised safely when Supabase pgvector operations fail."""


def _validate_uuid(value: str) -> str:
    try:
        return str(uuid.UUID(str(value).strip()))
    except (ValueError, AttributeError) as exc:
        raise ValueError("Invalid document_id format.") from exc


def _validate_embedding(vector: List[float], expected_dim: Optional[int] = None) -> List[float]:
    if not isinstance(vector, (list, tuple)) or len(vector) == 0:
        raise ValueError("Embedding vector cannot be empty.")
    target_dim = settings.embedding_dimensions if expected_dim is None else int(expected_dim)
    if len(vector) != target_dim:
        raise ValueError(
            f"Embedding dimension mismatch: expected {target_dim}, got {len(vector)}."
        )
    return [float(v) for v in vector]


def _parse_stored_vector(raw: Any) -> Optional[List[float]]:
    """Convert pgvector list or stringified '[0.1, 0.2, ...]' into a float list."""
    if raw is None:
        return None
    if isinstance(raw, (list, tuple)):
        return [float(v) for v in raw]
    if isinstance(raw, str):
        text = raw.strip()
        if text.startswith("[") and text.endswith("]"):
            try:
                parsed = json.loads(text)
                if isinstance(parsed, list):
                    return [float(v) for v in parsed]
            except (json.JSONDecodeError, ValueError, TypeError):
                return None
    return None


def _get_client(client: Optional[Any] = None):
    return client if client is not None else get_supabase_client()


def _wrap_error(prefix: str, exc: Exception) -> PgVectorStoreError:
    safe_msg = scrub_supabase_secret(str(exc))
    return PgVectorStoreError(f"{prefix} ({type(exc).__name__}): {safe_msg}")


def _row_from_chunk(chunk: Dict[str, object], embedding: List[float]) -> Dict[str, object]:
    """Build a `public.document_chunks` row preserving all chunk metadata."""
    meta = dict(chunk.get("metadata") or {})
    chunk_id = str(chunk.get("chunk_id") or "").strip()
    if not chunk_id:
        raise ValueError("Chunk is missing a required 'chunk_id'.")

    document_id = _validate_uuid(str(meta.get("document_id") or ""))
    content = str(chunk.get("text") if "text" in chunk else chunk.get("content") or "")
    filename = str(meta.get("filename") or "Unknown document").strip()
    page_number = int(meta.get("page_number") or 0)
    chunk_index = int(meta.get("chunk_index") or 0)
    word_count = int(meta.get("word_count") or (len(content.split()) if content else 0))
    char_count = int(meta.get("char_count") or len(content))

    return {
        "chunk_id": chunk_id,
        "document_id": document_id,
        "filename": filename,
        "page_number": page_number,
        "chunk_index": chunk_index,
        "word_count": word_count,
        "char_count": char_count,
        "content": content,
        "embedding": _validate_embedding(embedding),
    }


def _match_from_row(row: Dict[str, Any]) -> Dict[str, object]:
    """Normalize a Supabase RPC / table row into NEXUS AI's retrieval dict format."""
    content = str(row.get("content") if "content" in row else row.get("text") or "")

    raw_score = row.get("score")
    if raw_score is None:
        raw_score = row.get("similarity")

    raw_distance = row.get("distance")
    if raw_distance is None and raw_score is not None:
        distance_val = round(max(0.0, 1.0 - float(raw_score)), 4)
    elif raw_distance is not None:
        distance_val = round(max(0.0, float(raw_distance)), 4)
    else:
        distance_val = 0.0

    if raw_score is not None:
        score_val = round(max(0.0, float(raw_score)), 4)
    else:
        score_val = round(max(0.0, 1.0 - distance_val), 4)

    return {
        "chunk_id": str(row.get("chunk_id") or ""),
        "text": content,
        "metadata": {
            "document_id": str(row.get("document_id") or ""),
            "filename": str(row.get("filename") or "Unknown document"),
            "page_number": int(row.get("page_number") or 0),
            "chunk_index": int(row.get("chunk_index") or 0),
            "word_count": int(row.get("word_count") or 0),
            "char_count": int(row.get("char_count") or 0),
        },
        "distance": distance_val,
        "score": score_val,
    }


def add_document_chunks(
    chunks: List[Dict[str, object]],
    embeddings: List[List[float]],
    client: Optional[Any] = None,
    batch_size: int = DEFAULT_UPSERT_BATCH_SIZE,
) -> int:
    """Upsert chunk texts, 768-D embeddings, and metadata into `public.document_chunks`."""
    if not chunks:
        return 0
    if len(chunks) != len(embeddings):
        raise ValueError("Number of chunks and embeddings must match.")
    if batch_size <= 0:
        raise ValueError("batch_size must be a positive integer.")

    rows = [
        _row_from_chunk(chunk, emb) for chunk, emb in zip(chunks, embeddings)
    ]
    supabase = _get_client(client)

    try:
        for start in range(0, len(rows), batch_size):
            batch = rows[start : start + batch_size]
            supabase.table(CHUNKS_TABLE).upsert(
                batch, on_conflict="chunk_id"
            ).execute()
    except (SupabaseConfigurationError, SupabaseClientError):
        raise
    except Exception as exc:
        raise _wrap_error("Failed to upsert chunks into Supabase pgvector", exc) from exc

    return len(rows)


def delete_document_chunks(
    document_id: str,
    client: Optional[Any] = None,
) -> int:
    """Delete all stored chunks for a specific document_id and return deleted count."""
    valid_id = _validate_uuid(document_id)
    supabase = _get_client(client)

    try:
        response = (
            supabase.table(CHUNKS_TABLE)
            .delete()
            .eq("document_id", valid_id)
            .execute()
        )
        rows = getattr(response, "data", None) or []
        return len(rows)
    except (SupabaseConfigurationError, SupabaseClientError):
        raise
    except Exception as exc:
        raise _wrap_error(
            f"Failed to delete chunks for document '{valid_id}'", exc
        ) from exc


def replace_document_chunks(
    document_id: str,
    chunks: List[Dict[str, object]],
    embeddings: List[List[float]],
    client: Optional[Any] = None,
    batch_size: int = DEFAULT_UPSERT_BATCH_SIZE,
) -> int:
    """Atomically replace a single document's chunks without touching other documents."""
    if len(chunks) != len(embeddings):
        raise ValueError("Number of chunks and embeddings must match.")

    delete_document_chunks(document_id, client=client)
    if not chunks:
        return 0
    return add_document_chunks(
        chunks, embeddings, client=client, batch_size=batch_size
    )


def count_document_chunks(
    document_id: Optional[str] = None,
    document_ids: Optional[List[str]] = None,
    owner_id: Optional[str] = None,
    client: Optional[Any] = None,
) -> int:
    """Count total stored chunk vectors, scoped by document ID(s) and owner_id when set."""
    supabase = _get_client(client)

    scoped_ids: Optional[List[str]] = None
    if owner_id is not None:
        requested = (
            document_ids
            if document_ids
            else ([document_id] if document_id else None)
        )
        scoped_ids = _get_owned_document_ids(owner_id, requested, client=supabase)
        if not scoped_ids:
            return 0
    elif document_ids:
        scoped_ids = [_validate_uuid(doc_id) for doc_id in document_ids]
    elif document_id:
        scoped_ids = [_validate_uuid(document_id)]

    try:
        query = supabase.table(CHUNKS_TABLE).select("chunk_id", count="exact")
        if scoped_ids:
            if len(scoped_ids) == 1:
                query = query.eq("document_id", scoped_ids[0])
            else:
                query = query.in_("document_id", scoped_ids)

        response = query.limit(1).execute()
        count = getattr(response, "count", None)
        if count is not None:
            return int(count)
        return len(getattr(response, "data", None) or [])
    except (SupabaseConfigurationError, SupabaseClientError):
        raise
    except Exception as exc:
        raise _wrap_error("Failed to count chunks in Supabase pgvector", exc) from exc


def list_indexed_documents(
    document_ids: Optional[List[str]] = None,
    owner_id: Optional[str] = None,
    client: Optional[Any] = None,
) -> List[Dict[str, str]]:
    """Return unique indexed documents ({document_id, filename}) scoped by owner_id when set."""
    supabase = _get_client(client)

    scoped_ids: Optional[List[str]] = None
    if owner_id is not None:
        scoped_ids = _get_owned_document_ids(owner_id, document_ids, client=supabase)
        if not scoped_ids:
            return []
    elif document_ids:
        scoped_ids = [_validate_uuid(doc_id) for doc_id in document_ids]

    try:
        query = supabase.table(CHUNKS_TABLE).select("document_id, filename")
        if scoped_ids:
            if len(scoped_ids) == 1:
                query = query.eq("document_id", scoped_ids[0])
            else:
                query = query.in_("document_id", scoped_ids)

        response = query.execute()
        rows = getattr(response, "data", None) or []
    except (SupabaseConfigurationError, SupabaseClientError):
        raise
    except Exception as exc:
        raise _wrap_error("Failed to list indexed documents from pgvector", exc) from exc

    seen: Dict[str, str] = {}
    for row in rows:
        doc_id = str(row.get("document_id") or "").strip()
        filename = str(row.get("filename") or "Unknown document").strip()
        if doc_id and doc_id not in seen:
            seen[doc_id] = filename
    return [
        {"document_id": doc_id, "filename": filename}
        for doc_id, filename in seen.items()
    ]


def get_first_page_chunk(
    document_id: str,
    query_embedding: Optional[List[float]] = None,
    owner_id: Optional[str] = None,
    client: Optional[Any] = None,
) -> Optional[Dict[str, object]]:
    """Return the first indexed chunk (preferring page 1) for an owned document."""
    valid_id = _validate_uuid(document_id)
    validated_query = (
        _validate_embedding(query_embedding) if query_embedding is not None else None
    )
    supabase = _get_client(client)

    if owner_id is not None:
        owned = _get_owned_document_ids(owner_id, [valid_id], client=supabase)
        if not owned:
            return None

    fields = "chunk_id, document_id, filename, page_number, chunk_index, word_count, char_count, content"
    if validated_query is not None:
        fields += ", embedding"

    try:
        response = (
            supabase.table(CHUNKS_TABLE)
            .select(fields)
            .eq("document_id", valid_id)
            .order("page_number", desc=False)
            .order("chunk_index", desc=False)
            .limit(1)
            .execute()
        )
        rows = getattr(response, "data", None) or []
    except (SupabaseConfigurationError, SupabaseClientError):
        raise
    except Exception as exc:
        raise _wrap_error(
            f"Failed to load first-page chunk for '{valid_id}'", exc
        ) from exc

    if not rows:
        return None

    row = rows[0]
    score = 0.0
    distance = 0.0
    if validated_query is not None:
        stored_vec = _parse_stored_vector(row.get("embedding"))
        if stored_vec is not None and len(stored_vec) == len(validated_query):
            dot = sum(a * b for a, b in zip(validated_query, stored_vec))
            score = round(max(0.0, dot), 4)
            distance = round(max(0.0, 1.0 - dot), 4)

    result = _match_from_row(row)
    result["score"] = score
    result["distance"] = distance
    return result


def get_document_chunks(
    document_id: str,
    owner_id: Optional[str] = None,
    client: Optional[Any] = None,
) -> Dict[str, object]:
    """Retrieve stored chunk IDs and metadata for a specific owned document."""
    valid_id = _validate_uuid(document_id)
    supabase = _get_client(client)

    if owner_id is not None:
        owned = _get_owned_document_ids(owner_id, [valid_id], client=supabase)
        if not owned:
            return {"ids": [], "metadatas": []}

    try:
        response = (
            supabase.table(CHUNKS_TABLE)
            .select(
                "chunk_id, document_id, filename, page_number, chunk_index, word_count, char_count"
            )
            .eq("document_id", valid_id)
            .order("page_number", desc=False)
            .order("chunk_index", desc=False)
            .execute()
        )
        rows = getattr(response, "data", None) or []
    except (SupabaseConfigurationError, SupabaseClientError):
        raise
    except Exception as exc:
        raise _wrap_error(
            f"Failed to inspect chunks for document '{valid_id}'", exc
        ) from exc

    return {
        "ids": [str(r.get("chunk_id") or "") for r in rows],
        "metadatas": [
            {
                "document_id": str(r.get("document_id") or ""),
                "filename": str(r.get("filename") or ""),
                "page_number": int(r.get("page_number") or 0),
                "chunk_index": int(r.get("chunk_index") or 0),
                "word_count": int(r.get("word_count") or 0),
                "char_count": int(r.get("char_count") or 0),
            }
            for r in rows
        ],
    }


def search_similar_chunks(
    query_embedding: List[float],
    top_k: int = 5,
    document_ids: Optional[List[str]] = None,
    owner_id: Optional[str] = None,
    client: Optional[Any] = None,
) -> List[Dict[str, object]]:
    """Run cosine similarity search via `public.match_document_chunks` (4-arg ownership-aware RPC)."""
    validated_query = _validate_embedding(query_embedding)
    if top_k <= 0:
        raise ValueError("top_k must be a positive integer.")

    filter_ids: Optional[List[str]] = None
    if document_ids:
        filter_ids = [_validate_uuid(doc_id) for doc_id in document_ids]

    filter_owner: Optional[str] = (
        _validate_uuid(owner_id) if owner_id is not None else None
    )

    supabase = _get_client(client)
    params = {
        "query_embedding": validated_query,
        "match_count": int(top_k),
        "filter_document_ids": filter_ids,
        "filter_owner_id": filter_owner,
    }

    try:
        response = supabase.rpc(MATCH_RPC, params).execute()
        rows = getattr(response, "data", None) or []
    except (SupabaseConfigurationError, SupabaseClientError):
        raise
    except Exception as exc:
        raise _wrap_error("Supabase pgvector similarity search failed", exc) from exc

    return [_match_from_row(row) for row in rows]


def get_vector_storage_bytes(client: Optional[Any] = None) -> int:
    """Read total pgvector table storage bytes via `public.get_vector_storage_bytes()`."""
    supabase = _get_client(client)
    try:
        response = supabase.rpc(STORAGE_BYTES_RPC, {}).execute()
        data = getattr(response, "data", None)
    except (SupabaseConfigurationError, SupabaseClientError):
        raise
    except Exception as exc:
        raise _wrap_error("Failed to fetch vector storage size", exc) from exc

    if isinstance(data, (int, float)):
        return int(data)
    if isinstance(data, dict) and data:
        first_val = next(iter(data.values()))
        return int(first_val or 0)
    if isinstance(data, list) and data:
        first = data[0]
        if isinstance(first, dict) and first:
            return int(next(iter(first.values())) or 0)
        return int(first or 0)
    return 0
