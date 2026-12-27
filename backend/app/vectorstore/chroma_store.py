"""Persistent local ChromaDB vector store wrapper.

Stores document chunks, normalized embeddings, and complete source metadata
under backend/storage/chroma/ in the `nexus_documents` collection.
"""

import logging
from typing import Dict, List, Optional

from app.config import settings

# Suppress harmless chromadb 0.6.x / posthog version-mismatch telemetry log noise.
logging.getLogger("chromadb.telemetry.product.posthog").setLevel(logging.CRITICAL)

_chroma_client = None


class VectorStoreError(RuntimeError):
    """Raised safely when ChromaDB operations fail."""


def _db_exists() -> bool:
    """Return True if a persistent ChromaDB SQLite file already exists on disk."""
    return (settings.chroma_dir / "chroma.sqlite3").exists()


def get_chroma_client():
    """Return a cached PersistentClient pointed at backend/storage/chroma/."""
    global _chroma_client
    if _chroma_client is None:
        try:
            import chromadb
            from chromadb.config import Settings as ChromaSettings

            settings.ensure_storage_dirs()
            _chroma_client = chromadb.PersistentClient(
                path=str(settings.chroma_dir),
                settings=ChromaSettings(anonymized_telemetry=False),
            )
        except Exception as exc:
            raise VectorStoreError(
                f"Failed to initialize ChromaDB persistent client ({type(exc).__name__})."
            ) from exc
    return _chroma_client


def get_collection(collection_name: Optional[str] = None):
    """Retrieve or create the ChromaDB collection for NEXUS AI document chunks."""
    client = get_chroma_client()
    name = (collection_name or settings.chroma_collection_name).strip()
    try:
        return client.get_or_create_collection(
            name=name,
            metadata={"hnsw:space": "cosine"},
        )
    except Exception as exc:
        raise VectorStoreError(
            f"Failed to access ChromaDB collection '{name}' ({type(exc).__name__})."
        ) from exc


def add_document_chunks(
    chunks: List[Dict[str, object]],
    embeddings: List[List[float]],
) -> int:
    """Upsert chunk texts, embeddings, and metadata inside ChromaDB."""
    if not chunks:
        return 0
    if len(chunks) != len(embeddings):
        raise ValueError("Number of chunks and embeddings must match.")

    collection = get_collection()
    try:
        collection.upsert(
            ids=[str(chunk["chunk_id"]) for chunk in chunks],
            documents=[str(chunk["text"]) for chunk in chunks],
            embeddings=embeddings,
            metadatas=[dict(chunk["metadata"]) for chunk in chunks],
        )
    except Exception as exc:
        raise VectorStoreError(
            f"Failed to store chunks in ChromaDB ({type(exc).__name__})."
        ) from exc
    return len(chunks)


def replace_document_chunks(
    document_id: str,
    chunks: List[Dict[str, object]],
    embeddings: List[List[float]],
) -> int:
    """Replace all chunks for a single document without affecting other documents.

    Deleting only the target document's prior vectors guarantees that reindexing
    never leaves stale duplicate records even if chunk counts change.
    """
    if len(chunks) != len(embeddings):
        raise ValueError("Number of chunks and embeddings must match.")

    delete_document_chunks(document_id)
    if not chunks:
        return 0
    return add_document_chunks(chunks, embeddings)


def count_document_chunks(
    document_id: Optional[str] = None,
    document_ids: Optional[List[str]] = None,
) -> int:
    """Count total stored vectors, optionally scoped to one or more document IDs."""
    if not _db_exists():
        return 0
    collection = get_collection()
    if document_ids:
        if len(document_ids) == 1:
            existing = collection.get(where={"document_id": document_ids[0]}, include=[])
        else:
            existing = collection.get(
                where={"document_id": {"$in": document_ids}},
                include=[],
            )
        return len(existing.get("ids") or [])
    if document_id:
        existing = collection.get(where={"document_id": document_id}, include=[])
        return len(existing.get("ids") or [])
    return int(collection.count())


def list_indexed_documents(
    document_ids: Optional[List[str]] = None,
) -> List[Dict[str, str]]:
    """Return unique indexed documents ({document_id, filename}) stored in ChromaDB."""
    if not _db_exists():
        return []
    collection = get_collection()
    where_filter = None
    if document_ids:
        where_filter = (
            {"document_id": document_ids[0]}
            if len(document_ids) == 1
            else {"document_id": {"$in": document_ids}}
        )
    data = collection.get(where=where_filter, include=["metadatas"])
    seen = {}
    for meta in data.get("metadatas") or []:
        if not meta:
            continue
        doc_id = str(meta.get("document_id") or "").strip()
        filename = str(meta.get("filename") or "Unknown document").strip()
        if doc_id and doc_id not in seen:
            seen[doc_id] = filename
    return [
        {"document_id": doc_id, "filename": filename}
        for doc_id, filename in seen.items()
    ]


def get_first_page_chunk(
    document_id: str,
    query_embedding: Optional[List[float]] = None,
) -> Optional[Dict[str, object]]:
    """Return the first indexed chunk (preferring page 1) for a document, if present.

    When `query_embedding` is supplied, computes the real cosine similarity score
    from the stored ChromaDB vector so pinned overview citations never show 0.0.
    """
    if not _db_exists():
        return None
    collection = get_collection()
    include_fields = ["documents", "metadatas"]
    if query_embedding is not None:
        include_fields.append("embeddings")

    data = collection.get(
        where={"document_id": document_id},
        include=include_fields,
    )
    ids = data.get("ids") or []
    docs = data.get("documents") or []
    metas = data.get("metadatas") or []
    embs = data.get("embeddings")
    if not ids:
        return None

    candidates = []
    for idx_i, (cid, doc_text, meta) in enumerate(zip(ids, docs, metas)):
        meta_dict = meta or {}
        score = 0.0
        distance = 0.0
        if query_embedding is not None and embs is not None and len(embs) > idx_i:
            vec = embs[idx_i]
            dot = sum(float(a) * float(b) for a, b in zip(query_embedding, vec))
            score = round(max(0.0, dot), 4)
            distance = round(max(0.0, 1.0 - dot), 4)

        candidates.append(
            {
                "chunk_id": cid,
                "text": doc_text,
                "metadata": meta_dict,
                "distance": distance,
                "score": score,
                "_page": int(meta_dict.get("page_number") or 9999),
                "_idx": int(meta_dict.get("chunk_index") or 9999),
            }
        )
    best = min(candidates, key=lambda item: (item["_page"], item["_idx"]))
    best.pop("_page", None)
    best.pop("_idx", None)
    return best


def get_document_chunks(document_id: str) -> Dict[str, object]:
    """Retrieve stored IDs and metadata for a specific document (for inspection)."""
    if not _db_exists():
        return {"ids": [], "metadatas": []}
    collection = get_collection()
    return collection.get(where={"document_id": document_id}, include=["metadatas"])


def search_similar_chunks(
    query_embedding: List[float],
    top_k: int = 5,
    document_ids: Optional[List[str]] = None,
) -> List[Dict[str, object]]:
    """Query ChromaDB for the most relevant document chunks and their metadata.

    Returns real retrieved chunks and cosine similarity scores (1 - distance).
    Returns an empty list when nothing is indexed or no records match the filter.
    """
    if not query_embedding:
        raise ValueError("Query embedding cannot be empty.")
    if top_k <= 0:
        raise ValueError("top_k must be a positive integer.")
    if not _db_exists():
        return []

    collection = get_collection()
    where_filter = None

    if document_ids:
        if len(document_ids) == 1:
            where_filter = {"document_id": document_ids[0]}
        else:
            where_filter = {"document_id": {"$in": document_ids}}
        available = count_document_chunks(
            document_ids[0] if len(document_ids) == 1 else None
        )
        if len(document_ids) > 1:
            matching = collection.get(where=where_filter, include=[])
            available = len(matching.get("ids") or [])
    else:
        available = int(collection.count())

    if available == 0:
        return []

    effective_k = min(top_k, available)
    try:
        results = collection.query(
            query_embeddings=[query_embedding],
            n_results=effective_k,
            where=where_filter,
            include=["documents", "metadatas", "distances"],
        )
    except Exception as exc:
        raise VectorStoreError(
            f"Semantic search query failed ({type(exc).__name__})."
        ) from exc

    ids = (results.get("ids") or [[]])[0]
    documents = (results.get("documents") or [[]])[0]
    metadatas = (results.get("metadatas") or [[]])[0]
    distances = (results.get("distances") or [[]])[0]

    matches: List[Dict[str, object]] = []
    for chunk_id, doc_text, metadata, distance in zip(
        ids, documents, metadatas, distances
    ):
        dist_val = float(distance)
        similarity = round(max(0.0, 1.0 - dist_val), 4)
        matches.append(
            {
                "chunk_id": chunk_id,
                "text": doc_text,
                "metadata": metadata or {},
                "distance": round(dist_val, 4),
                "score": similarity,
            }
        )
    return matches


def delete_document_chunks(document_id: str) -> int:
    """Delete all stored vector records belonging to a specific document_id.

    Returns the number of vector records removed. Returns 0 immediately if no
    persistent ChromaDB database exists yet.
    """
    if not _db_exists():
        return 0
    collection = get_collection()
    try:
        existing = collection.get(where={"document_id": document_id}, include=[])
        ids = existing.get("ids") or []
        if ids:
            collection.delete(ids=ids)
        return len(ids)
    except Exception as exc:
        raise VectorStoreError(
            f"Failed to delete chunks for document '{document_id}' ({type(exc).__name__})."
        ) from exc
