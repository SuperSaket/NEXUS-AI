"""Runtime provider adapter switching between local (ChromaDB + MiniLM)
and cloud (Supabase pgvector + Gemini embeddings) backends.

Controlled strictly by `STORAGE_BACKEND` in `app/config.py`:
- `"local"` (default): existing ChromaDB + Sentence Transformers + JSON registry.
- `"supabase"`: private Supabase Storage + Postgres + pgvector + gemini-embedding-001.

Keeping this dispatch layer isolated allows both backends to coexist cleanly
without duplicating branching logic across routes and services.
"""

from typing import Dict, List, Optional

from app.config import settings
from app.db import pgvector_store
from app.db.supabase_client import get_supabase_client
from app.vectorstore import chroma_store, embeddings, gemini_embeddings


def is_supabase_mode() -> bool:
    return settings.use_supabase


def active_embedding_model() -> str:
    return (
        settings.gemini_embedding_model
        if is_supabase_mode()
        else settings.embedding_model
    )


def active_collection_name() -> str:
    return (
        pgvector_store.CHUNKS_TABLE
        if is_supabase_mode()
        else settings.chroma_collection_name
    )


def generate_document_embeddings(texts: List[str]) -> List[List[float]]:
    if is_supabase_mode():
        return gemini_embeddings.generate_gemini_embeddings(texts)
    return embeddings.generate_embeddings(texts)


def generate_query_embedding(query: str) -> List[float]:
    if is_supabase_mode():
        return gemini_embeddings.generate_gemini_query_embedding(query)
    return embeddings.generate_query_embedding(query)


def count_document_chunks(
    document_id: Optional[str] = None,
    document_ids: Optional[List[str]] = None,
    owner_id: Optional[str] = None,
) -> int:
    if is_supabase_mode():
        return pgvector_store.count_document_chunks(
            document_id=document_id,
            document_ids=document_ids,
            owner_id=owner_id,
        )
    return chroma_store.count_document_chunks(
        document_id=document_id, document_ids=document_ids
    )


def list_indexed_documents(
    document_ids: Optional[List[str]] = None,
    owner_id: Optional[str] = None,
) -> List[Dict[str, str]]:
    if is_supabase_mode():
        return pgvector_store.list_indexed_documents(
            document_ids=document_ids, owner_id=owner_id
        )
    return chroma_store.list_indexed_documents(document_ids=document_ids)


def get_first_page_chunk(
    document_id: str,
    query_embedding: Optional[List[float]] = None,
    owner_id: Optional[str] = None,
) -> Optional[Dict[str, object]]:
    if is_supabase_mode():
        return pgvector_store.get_first_page_chunk(
            document_id=document_id,
            query_embedding=query_embedding,
            owner_id=owner_id,
        )
    return chroma_store.get_first_page_chunk(
        document_id=document_id, query_embedding=query_embedding
    )


def search_similar_chunks(
    query_embedding: List[float],
    top_k: int = 5,
    document_ids: Optional[List[str]] = None,
    owner_id: Optional[str] = None,
) -> List[Dict[str, object]]:
    if is_supabase_mode():
        return pgvector_store.search_similar_chunks(
            query_embedding=query_embedding,
            top_k=top_k,
            document_ids=document_ids,
            owner_id=owner_id,
        )
    return chroma_store.search_similar_chunks(
        query_embedding=query_embedding,
        top_k=top_k,
        document_ids=document_ids,
    )


def replace_document_chunks(
    document_id: str,
    chunks: List[Dict[str, object]],
    chunk_embeddings: List[List[float]],
) -> int:
    if is_supabase_mode():
        return pgvector_store.replace_document_chunks(
            document_id=document_id,
            chunks=chunks,
            embeddings=chunk_embeddings,
        )
    return chroma_store.replace_document_chunks(
        document_id=document_id,
        chunks=chunks,
        embeddings=chunk_embeddings,
    )


def delete_document_chunks(document_id: str) -> int:
    if is_supabase_mode():
        return pgvector_store.delete_document_chunks(document_id)
    return chroma_store.delete_document_chunks(document_id)


def get_all_chunk_metadatas(owner_id: Optional[str] = None) -> List[Dict[str, object]]:
    """Return lightweight metadata dicts for stored chunks (scoped by owner_id when set)."""
    if is_supabase_mode():
        supabase = get_supabase_client()
        query = supabase.table(pgvector_store.CHUNKS_TABLE).select(
            "document_id, word_count"
        )
        if owner_id is not None:
            owned_ids = pgvector_store._get_owned_document_ids(
                owner_id, client=supabase
            )
            if not owned_ids:
                return []
            if len(owned_ids) == 1:
                query = query.eq("document_id", owned_ids[0])
            else:
                query = query.in_("document_id", owned_ids)
        response = query.execute()
        return getattr(response, "data", None) or []

    if not chroma_store._db_exists():
        return []
    collection = chroma_store.get_collection()
    data = collection.get(include=["metadatas"])
    return [m for m in (data.get("metadatas") or []) if m]


def get_vector_storage_bytes() -> int:
    if is_supabase_mode():
        return pgvector_store.get_vector_storage_bytes()
    db_file = settings.chroma_dir / "chroma.sqlite3"
    try:
        return int(db_file.stat().st_size) if db_file.exists() else 0
    except OSError:
        return 0
