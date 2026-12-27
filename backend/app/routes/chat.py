"""Chat endpoint powered by the Phase 5 RAG pipeline and Google Gemini."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.auth.security import AuthenticatedUser, get_current_user
from app.db.pgvector_store import PgVectorStoreError
from app.db.supabase_client import SupabaseClientError, SupabaseConfigurationError
from app.models.schemas import ChatRequest, ChatResponse
from app.services.chat_service import handle_chat_request
from app.services.document_processing_service import InvalidDocumentIdError
from app.services.llm_service import (
    LLMAuthError,
    LLMConfigurationError,
    LLMModelError,
    LLMQuotaError,
    LLMServiceError,
)
from app.vectorstore.chroma_store import VectorStoreError
from app.vectorstore.embeddings import EmbeddingError
from app.vectorstore.gemini_embeddings import (
    GeminiEmbeddingAuthError,
    GeminiEmbeddingConfigError,
    GeminiEmbeddingError,
    GeminiEmbeddingQuotaError,
)

router = APIRouter(prefix="/api", tags=["Chat"])


@router.post(
    "/chat",
    response_model=ChatResponse,
    summary="Ask a grounded question across indexed documents (RAG + Gemini)",
)
def chat_endpoint(
    payload: ChatRequest,
    current_user: AuthenticatedUser | None = Depends(get_current_user),
) -> ChatResponse:
    """Retrieve relevant document chunks and generate a grounded Gemini answer."""
    if not payload.question.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Question cannot be blank.",
        )

    owner_id = current_user.user_id if current_user is not None else None

    try:
        return handle_chat_request(payload, owner_id=owner_id)
    except (InvalidDocumentIdError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )
    except (
        LLMConfigurationError,
        GeminiEmbeddingConfigError,
        SupabaseConfigurationError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        )
    except (LLMQuotaError, GeminiEmbeddingQuotaError) as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        )
    except (
        LLMAuthError,
        LLMModelError,
        LLMServiceError,
        GeminiEmbeddingAuthError,
        GeminiEmbeddingError,
    ) as exc:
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
