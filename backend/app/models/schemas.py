"""Pydantic schemas defining the exact contract for all API endpoints."""

from typing import List, Optional
from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str = Field(..., examples=["ok"])
    app_name: str
    version: str
    phase: str
    environment: str
    storage_ready: bool
    gemini_configured: bool
    gemini_model: str


class DocumentInfo(BaseModel):
    document_id: str
    filename: str
    size_bytes: int
    page_count: Optional[int] = None
    status: str = Field(..., description="Current processing state (e.g., uploaded, indexed)")
    uploaded_at: str


class DocumentUploadResponse(BaseModel):
    document_id: str
    filename: str
    size_bytes: int
    status: str
    message: str


class UploadUrlRequest(BaseModel):
    filename: str = Field(..., min_length=1, max_length=255)
    size_bytes: int = Field(..., gt=0)
    content_type: Optional[str] = Field(default="application/pdf")


class UploadUrlResponse(BaseModel):
    document_id: str
    filename: str
    storage_path: str
    bucket: str
    signed_url: str
    token: Optional[str] = None
    expires_in: int
    status: str
    message: str


class DocumentFileUrlResponse(BaseModel):
    document_id: str
    filename: str
    signed_url: str
    expires_in: int


class DocumentListResponse(BaseModel):
    documents: List[DocumentInfo]
    total: int


class DocumentDeleteResponse(BaseModel):
    document_id: str
    filename: Optional[str] = None
    file_deleted: bool
    vectors_deleted: int
    message: str


class DocumentProcessResponse(BaseModel):
    document_id: str
    filename: str
    total_pages: int
    extracted_pages: int
    empty_pages: List[int] = Field(default_factory=list)
    total_extracted_characters: int
    total_chunks: int
    chunk_size_words: int
    chunk_overlap_words: int
    processing_status: str
    message: str


class DocumentIndexResponse(BaseModel):
    document_id: str
    filename: str
    total_chunks: int
    indexed_chunks: int
    indexing_status: str
    message: str


class SearchRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=4000)
    document_id: Optional[str] = Field(
        default=None,
        description="Optional UUID to filter search to a single document.",
    )
    top_k: int = Field(
        default=5,
        ge=1,
        le=20,
        description="Maximum number of relevant chunks to return.",
    )


class SearchResultItem(BaseModel):
    chunk_id: str
    document_id: str
    filename: str
    page_number: int
    chunk_index: int
    word_count: int
    char_count: int
    score: float = Field(..., description="Cosine similarity score (1 - distance)")
    distance: float = Field(..., description="ChromaDB cosine distance")
    text: str


class SearchResponse(BaseModel):
    question: str
    document_id: Optional[str] = None
    top_k: int
    total_results: int
    results: List[SearchResultItem] = Field(default_factory=list)


class SourceCitation(BaseModel):
    document_id: str
    filename: str
    page_number: int
    chunk_id: str = Field(..., description="Unique ChromaDB chunk identifier")
    excerpt: str
    score: Optional[float] = None


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=4000)
    document_id: Optional[str] = Field(
        default=None,
        description="Optional single document UUID to restrict retrieval scope.",
    )
    document_ids: Optional[List[str]] = Field(
        default=None,
        description="Optional list of document IDs to restrict retrieval scope.",
    )
    top_k: int = Field(
        default=5,
        ge=1,
        le=12,
        description="Number of relevant chunks to retrieve from ChromaDB.",
    )


class ChatResponse(BaseModel):
    question: str
    answer: str
    status: str = Field(
        ...,
        description="e.g., success, not_found, no_documents, or no_context",
    )
    rag_enabled: bool
    gemini_model: str
    sources: List[SourceCitation] = Field(default_factory=list)
    retrieved_chunks_count: int = 0
    document_ids: Optional[List[str]] = None
    note: str


class EvaluationDocumentStats(BaseModel):
    document_id: str
    filename: str
    status: str
    page_count: Optional[int] = None
    size_bytes: int
    vector_count: int
    total_words: int
    avg_words_per_chunk: float


class EvaluationStatsResponse(BaseModel):
    total_documents: int
    indexed_documents: int
    processed_documents: int
    uploaded_documents: int
    empty_documents: int
    total_vectors: int
    total_indexed_words: int
    avg_words_per_chunk: float
    uploads_storage_bytes: int
    chroma_storage_bytes: int
    collection_name: str
    embedding_model: str
    gemini_model: str
    gemini_configured: bool
    chunk_size_words: int
    chunk_overlap_words: int
    min_relevance_score: float
    per_document: List[EvaluationDocumentStats] = Field(default_factory=list)


class RetrievalEvalCase(BaseModel):
    question: str = Field(..., min_length=1, max_length=1000)
    expected_filename: Optional[str] = None
    expected_page: Optional[int] = Field(default=None, ge=1)
    should_find: bool = True


class RetrievalEvalRequest(BaseModel):
    cases: List[RetrievalEvalCase] = Field(..., min_length=1, max_length=25)
    top_k: int = Field(default=5, ge=1, le=12)


class RetrievalEvalResult(BaseModel):
    question: str
    should_find: bool
    expected_filename: Optional[str] = None
    expected_page: Optional[int] = None
    top_document_id: Optional[str] = None
    top_filename: Optional[str] = None
    top_page: Optional[int] = None
    top_chunk_id: Optional[str] = None
    top_score: float
    top_distance: Optional[float] = None
    cleared_gate: bool
    latency_ms: float
    passed: bool


class RetrievalEvalResponse(BaseModel):
    total_cases: int
    passed_cases: int
    pass_rate_pct: float
    avg_latency_ms: float
    avg_relevant_score: Optional[float] = None
    avg_irrelevant_score: Optional[float] = None
    min_relevance_score: float
    results: List[RetrievalEvalResult] = Field(default_factory=list)
