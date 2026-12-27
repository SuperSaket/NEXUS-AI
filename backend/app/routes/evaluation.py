"""Read-only RAG Evaluation endpoints reporting genuine live measurements.

Zero Gemini API calls are made here — stats come directly from the local
document registry, storage files, and persistent ChromaDB collection, while
retrieval benchmarks measure live Sentence Transformers + ChromaDB latency
and cosine similarity scores.
"""

import time
from typing import Dict, List

from fastapi import APIRouter, Depends, HTTPException, status

from app.auth.security import AuthenticatedUser, get_current_user
from app.config import settings
from app.db.pgvector_store import PgVectorStoreError
from app.db.supabase_client import SupabaseClientError, SupabaseConfigurationError
from app.models.schemas import (
    EvaluationDocumentStats,
    EvaluationStatsResponse,
    RetrievalEvalRequest,
    RetrievalEvalResponse,
    RetrievalEvalResult,
)
from app.services.document_processing_service import load_registry
from app.services.storage_provider import (
    active_collection_name,
    active_embedding_model,
    generate_query_embedding,
    get_all_chunk_metadatas,
    get_vector_storage_bytes,
    search_similar_chunks,
)
from app.vectorstore.chroma_store import VectorStoreError
from app.vectorstore.embeddings import EmbeddingError
from app.vectorstore.gemini_embeddings import (
    GeminiEmbeddingError,
    GeminiEmbeddingQuotaError,
)

router = APIRouter(prefix="/api/evaluation", tags=["Evaluation"])


def _safe_file_size(path) -> int:
    try:
        return int(path.stat().st_size) if path.exists() else 0
    except OSError:
        return 0


@router.get(
    "/stats",
    response_model=EvaluationStatsResponse,
    summary="Get genuine live RAG library and ChromaDB metrics",
)
def get_evaluation_stats(
    current_user: AuthenticatedUser | None = Depends(get_current_user),
) -> EvaluationStatsResponse:
    """Compute real counts, word averages, and storage sizes scoped to the current user."""
    owner_id = current_user.user_id if current_user is not None else None
    registry = load_registry(owner_id=owner_id)

    vector_counts: Dict[str, int] = {}
    word_totals: Dict[str, int] = {}
    total_vectors = 0
    total_indexed_words = 0

    try:
        metadatas = get_all_chunk_metadatas(owner_id=owner_id)
        for meta in metadatas:
            if not meta:
                continue
            doc_id = str(meta.get("document_id") or "")
            wc = int(meta.get("word_count") or 0)
            vector_counts[doc_id] = vector_counts.get(doc_id, 0) + 1
            word_totals[doc_id] = word_totals.get(doc_id, 0) + wc
            total_vectors += 1
            total_indexed_words += wc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to read vector store statistics ({type(exc).__name__}).",
        ) from exc

    uploads_storage_bytes = 0
    indexed_documents = 0
    processed_documents = 0
    uploaded_documents = 0
    empty_documents = 0
    per_document: List[EvaluationDocumentStats] = []

    for rec in registry:
        doc_id = str(rec.get("document_id") or "")
        doc_status = str(rec.get("status") or "uploaded").lower()
        size_bytes = int(rec.get("size_bytes") or 0)
        uploads_storage_bytes += size_bytes

        if doc_status == "indexed":
            indexed_documents += 1
        elif doc_status == "processed":
            processed_documents += 1
        elif doc_status in ("processed_empty", "indexed_empty"):
            empty_documents += 1
        else:
            uploaded_documents += 1

        v_count = vector_counts.get(doc_id, 0)
        w_total = word_totals.get(doc_id, 0)
        avg_words = round(w_total / v_count, 1) if v_count > 0 else 0.0

        per_document.append(
            EvaluationDocumentStats(
                document_id=doc_id,
                filename=str(rec.get("filename") or "Unknown"),
                status=doc_status,
                page_count=rec.get("page_count"),
                size_bytes=size_bytes,
                vector_count=v_count,
                total_words=w_total,
                avg_words_per_chunk=avg_words,
            )
        )

    try:
        chroma_storage_bytes = get_vector_storage_bytes()
    except Exception:
        chroma_storage_bytes = 0
    global_avg_words = (
        round(total_indexed_words / total_vectors, 1) if total_vectors > 0 else 0.0
    )

    return EvaluationStatsResponse(
        total_documents=len(registry),
        indexed_documents=indexed_documents,
        processed_documents=processed_documents,
        uploaded_documents=uploaded_documents,
        empty_documents=empty_documents,
        total_vectors=total_vectors,
        total_indexed_words=total_indexed_words,
        avg_words_per_chunk=global_avg_words,
        uploads_storage_bytes=uploads_storage_bytes,
        chroma_storage_bytes=chroma_storage_bytes,
        collection_name=active_collection_name(),
        embedding_model=active_embedding_model(),
        gemini_model=settings.gemini_model,
        gemini_configured=settings.gemini_configured,
        chunk_size_words=settings.chunk_size,
        chunk_overlap_words=settings.chunk_overlap,
        min_relevance_score=settings.min_relevance_score,
        per_document=per_document,
    )


@router.post(
    "/run-retrieval",
    response_model=RetrievalEvalResponse,
    summary="Measure live retrieval accuracy, similarity scores, and latency",
)
def run_retrieval_evaluation(
    payload: RetrievalEvalRequest,
    current_user: AuthenticatedUser | None = Depends(get_current_user),
) -> RetrievalEvalResponse:
    """Run real embedding + vector searches scoped to the current user."""
    owner_id = current_user.user_id if current_user is not None else None

    results: List[RetrievalEvalResult] = []
    relevant_scores: List[float] = []
    irrelevant_scores: List[float] = []
    total_latency_ms = 0.0
    passed_cases = 0

    threshold = settings.min_relevance_score

    for case in payload.cases:
        question = case.question.strip()
        if not question:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Evaluation questions cannot be blank.",
            )

        start = time.perf_counter()
        try:
            q_vec = generate_query_embedding(question)
            matches = search_similar_chunks(
                query_embedding=q_vec,
                top_k=payload.top_k,
                owner_id=owner_id,
            )
        except GeminiEmbeddingQuotaError as exc:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=str(exc),
            ) from exc
        except SupabaseConfigurationError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc
        except (
            EmbeddingError,
            GeminiEmbeddingError,
            VectorStoreError,
            PgVectorStoreError,
            SupabaseClientError,
        ) as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=str(exc),
            ) from exc
        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
        total_latency_ms += elapsed_ms

        top = matches[0] if matches else None
        meta = (top.get("metadata") or {}) if top else {}
        top_score = float(top.get("score") or 0.0) if top else 0.0
        top_distance = float(top.get("distance")) if top and top.get("distance") is not None else None
        top_filename = str(meta.get("filename")) if top else None
        top_doc_id = str(meta.get("document_id")) if top else None
        top_page = int(meta.get("page_number")) if top and meta.get("page_number") is not None else None
        top_chunk_id = str(top.get("chunk_id")) if top else None
        cleared_gate = top_score >= threshold

        if case.should_find:
            relevant_scores.append(top_score)
            file_ok = (
                True
                if not case.expected_filename
                else (
                    top_filename is not None
                    and top_filename.lower() == case.expected_filename.strip().lower()
                )
            )
            page_ok = (
                True
                if case.expected_page is None
                else top_page == case.expected_page
            )
            passed = cleared_gate and file_ok and page_ok
        else:
            irrelevant_scores.append(top_score)
            passed = not cleared_gate

        if passed:
            passed_cases += 1

        results.append(
            RetrievalEvalResult(
                question=question,
                should_find=case.should_find,
                expected_filename=case.expected_filename,
                expected_page=case.expected_page,
                top_document_id=top_doc_id,
                top_filename=top_filename,
                top_page=top_page,
                top_chunk_id=top_chunk_id,
                top_score=round(top_score, 4),
                top_distance=round(top_distance, 4) if top_distance is not None else None,
                cleared_gate=cleared_gate,
                latency_ms=elapsed_ms,
                passed=passed,
            )
        )

    total_cases = len(results)
    pass_rate = round((passed_cases / total_cases) * 100.0, 1) if total_cases > 0 else 0.0
    avg_latency = round(total_latency_ms / total_cases, 2) if total_cases > 0 else 0.0
    avg_rel = (
        round(sum(relevant_scores) / len(relevant_scores), 4)
        if relevant_scores
        else None
    )
    avg_irrel = (
        round(sum(irrelevant_scores) / len(irrelevant_scores), 4)
        if irrelevant_scores
        else None
    )

    return RetrievalEvalResponse(
        total_cases=total_cases,
        passed_cases=passed_cases,
        pass_rate_pct=pass_rate,
        avg_latency_ms=avg_latency,
        avg_relevant_score=avg_rel,
        avg_irrelevant_score=avg_irrel,
        min_relevance_score=threshold,
        results=results,
    )
