"""Document indexing service connecting Phase 3 chunking with Phase 4 vector storage.

Pipeline:
1. Receive document_id.
2. Call Phase 3 extract_and_chunk_document(document_id).
3. Generate normalized embeddings with Sentence Transformers.
4. Atomically replace only this document's chunks in persistent ChromaDB.
5. Update document registry metadata (status & counts only — never full PDF text).
6. Return structured indexing results.
"""

from datetime import datetime, timezone
from typing import Dict, Optional

from app.db.pgvector_store import PgVectorStoreError
from app.ingestion.pdf_extractor import PDFExtractionError
from app.services.document_processing_service import (
    _update_registry_record,
    extract_and_chunk_document,
)
from app.services.storage_provider import (
    active_collection_name,
    generate_document_embeddings,
    replace_document_chunks,
)
from app.vectorstore.chroma_store import VectorStoreError
from app.vectorstore.embeddings import EmbeddingError
from app.vectorstore.gemini_embeddings import GeminiEmbeddingError


def index_document(
    document_id: str,
    owner_id: Optional[str] = None,
) -> Dict[str, object]:
    """Extract, chunk, embed, and persist a document's vectors in the vector store."""
    extraction_result = extract_and_chunk_document(document_id, owner_id=owner_id)
    summary = extraction_result["summary"]
    chunks = extraction_result["chunks"]

    valid_id = str(summary["document_id"])
    filename = str(summary["filename"])
    total_chunks = len(chunks)

    if total_chunks == 0:
        replace_document_chunks(valid_id, [], [])
        _update_registry_record(
            valid_id,
            {
                "status": "indexed_empty",
                "total_chunks": 0,
                "indexed_chunks": 0,
                "indexed_at": datetime.now(timezone.utc).isoformat(),
            },
            owner_id=owner_id,
        )
        return {
            "document_id": valid_id,
            "filename": filename,
            "total_chunks": 0,
            "indexed_chunks": 0,
            "indexing_status": "indexed_empty",
            "message": (
                "No text chunks were available to embed "
                "(document contains empty pages or scanned images)."
            ),
        }

    try:
        texts = [str(chunk["text"]) for chunk in chunks]
        embeddings = generate_document_embeddings(texts)
        indexed_count = replace_document_chunks(valid_id, chunks, embeddings)
    except (
        EmbeddingError,
        GeminiEmbeddingError,
        VectorStoreError,
        PgVectorStoreError,
        PDFExtractionError,
    ):
        _update_registry_record(
            valid_id,
            {
                "status": "index_error",
                "indexed_at": datetime.now(timezone.utc).isoformat(),
            },
            owner_id=owner_id,
        )
        raise

    _update_registry_record(
        valid_id,
        {
            "status": "indexed",
            "total_chunks": total_chunks,
            "indexed_chunks": indexed_count,
            "indexed_at": datetime.now(timezone.utc).isoformat(),
        },
        owner_id=owner_id,
    )

    store_label = active_collection_name()
    return {
        "document_id": valid_id,
        "filename": filename,
        "total_chunks": total_chunks,
        "indexed_chunks": indexed_count,
        "indexing_status": "indexed",
        "message": (
            f"Successfully embedded and stored {indexed_count} chunk(s) "
            f"in vector store ({store_label})."
        ),
    }
