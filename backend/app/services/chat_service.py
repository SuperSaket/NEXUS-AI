"""Grounded RAG chat orchestration service with multi-PDF support.

Pipeline:
1. Validate question and optional document ID filter(s).
2. Check whether matching documents are indexed in ChromaDB.
3. Detect explicit filename mentions and multi-document overview/compare intents.
4. Retrieve balanced chunks across documents (avoiding one PDF crowding out others).
5. Apply MIN_RELEVANCE_SCORE gating for non-overview/non-mentioned queries so
   unrelated questions still return status='not_found' with empty sources=[].
6. Generate a concise, strictly grounded answer via Google Gemini (google-genai).
7. Return deduplicated citations strictly from the chunks Gemini actually used.
"""

import re
from typing import Dict, List, Optional, Tuple

from app.config import settings
from app.models.schemas import ChatRequest, ChatResponse, SourceCitation
from app.services.document_processing_service import validate_document_id
from app.services.llm_service import gemini_service
from app.services.storage_provider import (
    count_document_chunks,
    generate_query_embedding,
    get_first_page_chunk,
    list_indexed_documents,
    search_similar_chunks,
)

DEFAULT_EXCERPT_CHARS = 280
# Conservative floor so obviously unrelated queries return no sources without
# spending Gemini quota, while still keeping legitimate technical matches (e.g.
# "beta zero intercept" scored ~0.27 on ASSIGNMENT.pdf). Configurable via
# MIN_RELEVANCE_SCORE so it can be recalibrated for gemini-embedding-001.
MIN_RELEVANCE_SCORE = settings.min_relevance_score
MAX_MULTI_DOC_CONTEXT_CHUNKS = 12
MAX_MULTI_DOCS = 6

_MULTI_DOC_INTENT_RE = re.compile(
    r"\b("
    r"both (?:documents?|pdfs?|files?)|"
    r"all (?:the )?(?:uploaded |indexed )?(?:documents?|pdfs?|files?)|"
    r"each (?:document|pdf|file)|"
    r"every (?:document|pdf|file)|"
    r"multiple (?:documents?|pdfs?|files?)|"
    r"compare|comparison|contrast|differences? between|similarities between|"
    r"summarize (?:both|all|everything|the library|my documents|uploaded documents)|"
    r"overview of (?:all|both|my) (?:documents?|pdfs?|files?)|"
    r"what (?:are|is in) (?:all )?(?:the |my )?(?:uploaded |indexed )?(?:documents?|pdfs?|files?)"
    r")\b",
    re.IGNORECASE,
)


def _resolve_document_filter(request: ChatRequest) -> Optional[List[str]]:
    """Normalize and validate optional single or multiple document ID filters."""
    raw_ids: List[str] = []

    if request.document_id and request.document_id.strip():
        raw_ids.append(request.document_id.strip())
    if request.document_ids:
        raw_ids.extend(
            item.strip() for item in request.document_ids if item and item.strip()
        )

    if not raw_ids:
        return None

    validated: List[str] = []
    seen = set()
    for raw_id in raw_ids:
        clean_id = validate_document_id(raw_id)
        if clean_id not in seen:
            validated.append(clean_id)
            seen.add(clean_id)
    return validated


def _find_mentioned_documents(
    question: str,
    indexed_docs: List[Dict[str, str]],
) -> List[str]:
    """Find indexed document IDs whose filename (or stem) is mentioned in question."""
    q_lower = question.lower()
    mentioned: List[str] = []

    for doc in indexed_docs:
        doc_id = doc["document_id"]
        filename = doc["filename"].lower()
        stem = filename[:-4] if filename.endswith(".pdf") else filename

        full_match = bool(re.search(rf"(?<![\w.]){re.escape(filename)}(?![\w])", q_lower))
        stem_match = (
            len(stem) >= 3
            and bool(re.search(rf"(?<![\w.]){re.escape(stem)}(?![\w])", q_lower))
        )

        if (full_match or stem_match) and doc_id not in mentioned:
            mentioned.append(doc_id)

    return mentioned


def _is_multi_doc_overview_query(question: str) -> bool:
    """Return True when the user explicitly asks to compare/summarize multiple PDFs."""
    return bool(_MULTI_DOC_INTENT_RE.search(question))


def _merge_unique_chunks(chunks: List[Dict[str, object]]) -> List[Dict[str, object]]:
    """Deduplicate retrieved chunks by chunk_id, keeping the highest score."""
    by_id: Dict[str, Dict[str, object]] = {}
    for chunk in chunks:
        cid = str(chunk.get("chunk_id") or "")
        if not cid:
            continue
        existing = by_id.get(cid)
        if existing is None or float(chunk.get("score") or 0.0) > float(
            existing.get("score") or 0.0
        ):
            by_id[cid] = chunk
    return sorted(
        by_id.values(),
        key=lambda item: float(item.get("score") or 0.0),
        reverse=True,
    )


def _retrieve_balanced_context(
    query_embedding: List[float],
    target_doc_ids: List[str],
    top_k: int,
    include_first_page: bool,
    owner_id: Optional[str] = None,
) -> List[Dict[str, object]]:
    """Retrieve chunks evenly across multiple documents so none gets crowded out."""
    capped_ids = target_doc_ids[:MAX_MULTI_DOCS]
    per_doc_k = max(2, min(3, max(top_k, 4) // max(1, len(capped_ids)) + 1))

    owner_kwargs = {"owner_id": owner_id} if owner_id is not None else {}

    collected: List[Dict[str, object]] = []
    for doc_id in capped_ids:
        doc_matches = search_similar_chunks(
            query_embedding=query_embedding,
            top_k=per_doc_k,
            document_ids=[doc_id],
            **owner_kwargs,
        )
        collected.extend(doc_matches)

        if include_first_page:
            first_chunk = get_first_page_chunk(
                doc_id, query_embedding=query_embedding, **owner_kwargs
            )
            if first_chunk is not None:
                # Preserve real similarity score if the chunk was already retrieved.
                existing = next(
                    (c for c in doc_matches if c.get("chunk_id") == first_chunk.get("chunk_id")),
                    None,
                )
                if existing is None:
                    collected.append(first_chunk)

    merged = _merge_unique_chunks(collected)
    return merged[:MAX_MULTI_DOC_CONTEXT_CHUNKS]


def _make_excerpt(text: str, max_chars: int = DEFAULT_EXCERPT_CHARS) -> str:
    """Create a readable excerpt from the actual retrieved chunk text."""
    cleaned = " ".join(text.split())
    if len(cleaned) <= max_chars:
        return cleaned
    truncated = cleaned[:max_chars].rsplit(" ", 1)[0].strip()
    return f"{truncated}…"


def _deduplicate_sources(matches: List[Dict[str, object]]) -> List[SourceCitation]:
    """Build unique SourceCitation entries per (document_id, page_number)."""
    best_by_page: Dict[Tuple[str, int], Dict[str, object]] = {}

    for match in matches:
        meta = match.get("metadata") or {}
        doc_id = str(meta.get("document_id") or "")
        page_num = int(meta.get("page_number") or 0)
        key = (doc_id, page_num)
        score = float(match.get("score") or 0.0)

        existing = best_by_page.get(key)
        if existing is None or score > float(existing.get("score") or 0.0):
            best_by_page[key] = match

    sorted_matches = sorted(
        best_by_page.values(),
        key=lambda item: float(item.get("score") or 0.0),
        reverse=True,
    )

    citations: List[SourceCitation] = []
    for match in sorted_matches:
        meta = match.get("metadata") or {}
        citations.append(
            SourceCitation(
                document_id=str(meta.get("document_id") or ""),
                filename=str(meta.get("filename") or "Unknown document"),
                page_number=int(meta.get("page_number") or 0),
                chunk_id=str(match.get("chunk_id") or ""),
                excerpt=_make_excerpt(str(match.get("text") or "")),
                score=float(match.get("score") or 0.0),
            )
        )
    return citations


def handle_chat_request(
    request: ChatRequest,
    owner_id: Optional[str] = None,
) -> ChatResponse:
    """Execute the grounded RAG chat pipeline across single or multiple PDFs."""
    question = request.question.strip()
    if not question:
        raise ValueError("Question cannot be blank.")

    document_ids = _resolve_document_filter(request)
    owner_kwargs = {"owner_id": owner_id} if owner_id is not None else {}

    # 1. Verify indexed vectors exist accurately for single OR multiple IDs (and owner).
    total_available = count_document_chunks(document_ids=document_ids, **owner_kwargs)
    if total_available == 0:
        return ChatResponse(
            question=question,
            answer=(
                "No indexed documents are available to search yet. "
                "Please upload and index a PDF document before asking questions."
            ),
            status="no_documents",
            rag_enabled=True,
            gemini_model=gemini_service.model_name,
            sources=[],
            retrieved_chunks_count=0,
            document_ids=document_ids,
            note="No Gemini API call was made because no indexed chunks matched the scope.",
        )

    # 2. Identify active indexed documents, explicit filename mentions, & multi-doc intent.
    indexed_docs = list_indexed_documents(document_ids=document_ids, **owner_kwargs)
    available_doc_ids = [doc["document_id"] for doc in indexed_docs]
    mentioned_doc_ids = _find_mentioned_documents(question, indexed_docs)
    is_multi_overview = _is_multi_doc_overview_query(question) and len(available_doc_ids) >= 2

    query_embedding = generate_query_embedding(question)

    threshold = settings.min_relevance_score

    # 3. Retrieve context chunks:
    #    - Single doc filter (and no other mentions): standard search + strict floor.
    #    - Multi-doc overview/compare OR explicit filename mention(s): balanced per-doc
    #      retrieval including Page 1 overview chunks so no PDF gets crowded out.
    #    - General question across 2+ docs: balanced per-doc retrieval + strict floor
    #      so unrelated queries (e.g. FIFA World Cup) still short-circuit cleanly.
    if is_multi_overview:
        matches = _retrieve_balanced_context(
            query_embedding=query_embedding,
            target_doc_ids=available_doc_ids,
            top_k=request.top_k,
            include_first_page=True,
            **owner_kwargs,
        )
        relevant_matches = matches
        retrieval_mode = "multi_doc_overview"
    elif mentioned_doc_ids:
        # Combine global top matches (for non-mentioned parts of compound queries)
        # with guaranteed balanced retrieval from every explicitly mentioned PDF.
        global_matches = search_similar_chunks(
            query_embedding=query_embedding,
            top_k=request.top_k,
            document_ids=document_ids,
            **owner_kwargs,
        )
        global_relevant = [
            m for m in global_matches if float(m.get("score") or 0.0) >= threshold
        ]
        mentioned_matches = _retrieve_balanced_context(
            query_embedding=query_embedding,
            target_doc_ids=mentioned_doc_ids,
            top_k=request.top_k,
            include_first_page=True,
            **owner_kwargs,
        )
        relevant_matches = _merge_unique_chunks(global_relevant + mentioned_matches)[
            :MAX_MULTI_DOC_CONTEXT_CHUNKS
        ]
        matches = relevant_matches
        retrieval_mode = "filename_aware"
    elif len(available_doc_ids) >= 2:
        matches = _retrieve_balanced_context(
            query_embedding=query_embedding,
            target_doc_ids=available_doc_ids,
            top_k=request.top_k,
            include_first_page=False,
            **owner_kwargs,
        )
        relevant_matches = [
            m for m in matches if float(m.get("score") or 0.0) >= threshold
        ]
        retrieval_mode = "balanced_multi_doc"
    else:
        matches = search_similar_chunks(
            query_embedding=query_embedding,
            top_k=request.top_k,
            document_ids=document_ids,
            **owner_kwargs,
        )
        relevant_matches = [
            m for m in matches if float(m.get("score") or 0.0) >= threshold
        ]
        retrieval_mode = "single_doc"

    if not matches:
        return ChatResponse(
            question=question,
            answer=(
                "No relevant document passages were found for the selected scope. "
                "Try indexing the document or adjusting your question."
            ),
            status="no_context",
            rag_enabled=True,
            gemini_model=gemini_service.model_name,
            sources=[],
            retrieved_chunks_count=0,
            document_ids=document_ids,
            note="No Gemini API call was made because no context chunks were retrieved.",
        )

    if not relevant_matches:
        return ChatResponse(
            question=question,
            answer=(
                "I could not find this information in the uploaded documents. "
                "None of the indexed passages were sufficiently relevant to your question."
            ),
            status="not_found",
            rag_enabled=True,
            gemini_model=gemini_service.model_name,
            sources=[],
            retrieved_chunks_count=len(matches),
            document_ids=document_ids,
            note=(
                f"Filtered out {len(matches)} low-relevance chunk(s) below "
                f"score {threshold}. No Gemini API call was made."
            ),
        )

    # 4. Generate strictly grounded answer + exact supporting [Source N] indices.
    llm_result = gemini_service.generate_grounded_result(
        question=question,
        context_chunks=relevant_matches,
    )
    answer = str(llm_result["answer"])
    supported = bool(llm_result.get("supported", False))
    used_indices = list(llm_result.get("used_source_numbers") or [])

    scope_label = (
        f"Filtered to {len(document_ids)} document ID(s)."
        if document_ids
        else f"Searched all {len(available_doc_ids)} indexed document(s)."
    )

    if not supported or not used_indices:
        return ChatResponse(
            question=question,
            answer=answer,
            status="not_found",
            rag_enabled=True,
            gemini_model=gemini_service.model_name,
            sources=[],
            retrieved_chunks_count=len(relevant_matches),
            document_ids=document_ids,
            note=(
                f"{scope_label} Mode: {retrieval_mode}. Reviewed {len(relevant_matches)} "
                "chunk(s), but none supported an answer, so no sources were returned."
            ),
        )

    # 5. Return deduplicated citations strictly from the chunks Gemini actually used.
    used_matches = [
        relevant_matches[idx - 1]
        for idx in used_indices
        if 1 <= idx <= len(relevant_matches)
    ]
    sources = _deduplicate_sources(used_matches)

    return ChatResponse(
        question=question,
        answer=answer,
        status="success",
        rag_enabled=True,
        gemini_model=gemini_service.model_name,
        sources=sources,
        retrieved_chunks_count=len(relevant_matches),
        document_ids=document_ids,
        note=(
            f"{scope_label} Mode: {retrieval_mode}. Reviewed {len(relevant_matches)} "
            f"chunk(s), cited {len(sources)} supporting unique page(s)."
        ),
    )
