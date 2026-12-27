"""Semantic search endpoint powered by Sentence Transformers and ChromaDB."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.auth.security import AuthenticatedUser, get_current_user
from app.db.pgvector_store import PgVectorStoreError
from app.db.supabase_client import SupabaseClientError, SupabaseConfigurationError
from app.models.schemas import SearchRequest, SearchResponse, SearchResultItem
from app.services.document_processing_service import (
    InvalidDocumentIdError,
    validate_document_id,
)
from app.services.storage_provider import generate_query_embedding, search_similar_chunks
from app.vectorstore.chroma_store import VectorStoreError
from app.vectorstore.embeddings import EmbeddingError
from app.vectorstore.gemini_embeddings import (
    GeminiEmbeddingAuthError,
    GeminiEmbeddingConfigError,
    GeminiEmbeddingError,
    GeminiEmbeddingQuotaError,
)

router = APIRouter(prefix="/api", tags=["Search"])


@router.post(
    "/search",
    response_model=SearchResponse,
    summary="Semantic search across indexed document chunks",
)
def semantic_search(
    payload: SearchRequest,
    current_user: AuthenticatedUser | None = Depends(get_current_user),
) -> SearchResponse:
    """Embed a user question and retrieve the most relevant stored chunks."""
    question = payload.question.strip()
    if not question:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Question cannot be blank.",
        )

    owner_id = current_user.user_id if current_user is not None else None
    document_ids = None
    filtered_id = None
    if payload.document_id is not None and payload.document_id.strip():
        try:
            filtered_id = validate_document_id(payload.document_id)
            document_ids = [filtered_id]
        except InvalidDocumentIdError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            )

    try:
        query_embedding = generate_query_embedding(question)
        matches = search_similar_chunks(
            query_embedding=query_embedding,
            top_k=payload.top_k,
            document_ids=document_ids,
            owner_id=owner_id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )
    except (GeminiEmbeddingConfigError, SupabaseConfigurationError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        )
    except GeminiEmbeddingQuotaError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        )
    except (GeminiEmbeddingAuthError, GeminiEmbeddingError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        )
    except (
        EmbeddingError,
        VectorStoreError,
        PgVectorStoreError,
        SupabaseClientError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        )

    results = []
    for match in matches:
        meta = match.get("metadata") or {}
        results.append(
            SearchResultItem(
                chunk_id=str(match.get("chunk_id", "")),
                document_id=str(meta.get("document_id", "")),
                filename=str(meta.get("filename", "")),
                page_number=int(meta.get("page_number", 0)),
                chunk_index=int(meta.get("chunk_index", 0)),
                word_count=int(meta.get("word_count", 0)),
                char_count=int(meta.get("char_count", 0)),
                score=float(match.get("score", 0.0)),
                distance=float(match.get("distance", 0.0)),
                text=str(match.get("text", "")),
            )
        )

    return SearchResponse(
        question=question,
        document_id=filtered_id,
        top_k=payload.top_k,
        total_results=len(results),
        results=results,
    )
