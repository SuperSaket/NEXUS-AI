"""Gemini API embedding service using the official google-genai Python SDK.

Uses `gemini-embedding-001` (configurable via GEMINI_EMBEDDING_MODEL) with
Matryoshka Representation Learning output dimensionality set to 768 (configurable
via EMBEDDING_DIMENSIONS) so vectors fit natively inside Supabase pgvector's
standard HNSW cosine index (limit: 2,000 dims).

Security & reliability guarantees:
- Reuses the backend's Gemini client (reads GEMINI_API_KEY strictly from settings).
- Never logs, prints, or returns the API key (even inside error messages).
- L2-normalizes every vector in pure Python (recommended by Google for
  output_dimensionality < 3072) without requiring NumPy or PyTorch.
- Verifies exact dimensionality on every returned vector.
- Retries transient and rate-limit errors with bounded exponential backoff.
"""

import math
import time
from typing import Callable, List, Optional

from app.config import settings
from app.services.llm_service import LLMConfigurationError, gemini_service

DEFAULT_BATCH_SIZE = 32
DEFAULT_MAX_RETRIES = 3
DEFAULT_BASE_RETRY_DELAY = 1.0


class GeminiEmbeddingError(RuntimeError):
    """Base safe error raised when Gemini embedding generation fails."""


class GeminiEmbeddingConfigError(GeminiEmbeddingError):
    """Raised when GEMINI_API_KEY or embedding dimensions are invalid/missing."""


class GeminiEmbeddingAuthError(GeminiEmbeddingError):
    """Raised when Gemini rejects the configured API key."""


class GeminiEmbeddingQuotaError(GeminiEmbeddingError):
    """Raised when Gemini rate limits or quota are exhausted."""


def _scrub_secret(message: str) -> str:
    """Ensure the configured GEMINI_API_KEY can never leak in error messages."""
    key = settings.gemini_api_key.strip()
    if key and key in message:
        return message.replace(key, "[REDACTED]")
    return message


def _normalize_l2(vector: List[float]) -> List[float]:
    """L2-normalize a float vector in pure Python so cosine distance == dot product."""
    floats = [float(v) for v in vector]
    norm = math.sqrt(sum(v * v for v in floats))
    if norm == 0.0 or not math.isfinite(norm):
        raise GeminiEmbeddingError("Gemini returned a zero or non-finite embedding vector.")
    return [v / norm for v in floats]


def _resolve_dimensions(dimensions: Optional[int] = None) -> int:
    dim = settings.embedding_dimensions if dimensions is None else int(dimensions)
    if dim <= 0:
        raise GeminiEmbeddingConfigError("EMBEDDING_DIMENSIONS must be a positive integer.")
    return dim


def _is_retryable_error(exc: Exception) -> bool:
    status_code = getattr(exc, "code", None)
    if status_code in (429, 500, 502, 503, 504):
        return True
    text = str(exc).upper()
    return any(
        token in text
        for token in (
            "RESOURCE_EXHAUSTED",
            "RATE_LIMIT",
            "QUOTA",
            "UNAVAILABLE",
            "DEADLINE_EXCEEDED",
            "TIMEOUT",
            "TIMED OUT",
        )
    )


def _classify_error(exc: Exception, model_name: str) -> GeminiEmbeddingError:
    status_code = getattr(exc, "code", None)
    raw = _scrub_secret(str(exc)).upper()

    if (
        status_code in (401, 403)
        or "API_KEY_INVALID" in raw
        or "PERMISSION_DENIED" in raw
        or "UNAUTHENTICATED" in raw
    ):
        return GeminiEmbeddingAuthError(
            "Gemini rejected the configured API key for embeddings. "
            "Check GEMINI_API_KEY in backend/.env."
        )

    if status_code == 429 or "RESOURCE_EXHAUSTED" in raw or "QUOTA" in raw:
        return GeminiEmbeddingQuotaError(
            "Gemini embedding API quota or rate limit was exceeded. Please try again shortly."
        )

    if status_code == 404 or ("MODEL" in raw and "NOT_FOUND" in raw):
        return GeminiEmbeddingError(
            f"Configured Gemini embedding model '{model_name}' is unavailable or invalid."
        )

    return GeminiEmbeddingError(
        f"Gemini embedding request failed safely ({type(exc).__name__})."
    )


def _get_client(explicit_client=None):
    if explicit_client is not None:
        return explicit_client
    try:
        return gemini_service._get_client()
    except LLMConfigurationError as exc:
        raise GeminiEmbeddingConfigError(str(exc)) from exc


def _call_embed_with_retry(
    client,
    contents: List[str],
    model_name: str,
    task_type: str,
    dimensions: int,
    max_retries: int,
    base_delay: float,
    sleep_fn: Callable[[float], None],
) -> List[List[float]]:
    from google.genai import types

    config = types.EmbedContentConfig(
        task_type=task_type,
        output_dimensionality=dimensions,
    )

    last_exc: Optional[Exception] = None
    attempts = max(1, int(max_retries) + 1)

    for attempt in range(attempts):
        try:
            response = client.models.embed_content(
                model=model_name,
                contents=contents,
                config=config,
            )
            embeddings_raw = getattr(response, "embeddings", None)
            if embeddings_raw is None:
                raise GeminiEmbeddingError("Gemini embedding response contained no embeddings.")

            if len(embeddings_raw) != len(contents):
                raise GeminiEmbeddingError(
                    f"Embedding count mismatch: sent {len(contents)}, received {len(embeddings_raw)}."
                )

            normalized_batch: List[List[float]] = []
            for item in embeddings_raw:
                values = getattr(item, "values", None)
                if values is None:
                    raise GeminiEmbeddingError("Gemini embedding item is missing vector values.")
                if len(values) != dimensions:
                    raise GeminiEmbeddingError(
                        f"Unexpected embedding dimension: expected {dimensions}, got {len(values)}."
                    )
                normalized_batch.append(_normalize_l2(list(values)))
            return normalized_batch

        except GeminiEmbeddingError:
            raise
        except Exception as exc:
            last_exc = exc
            if attempt < attempts - 1 and _is_retryable_error(exc):
                delay = base_delay * (2 ** attempt)
                if delay > 0:
                    sleep_fn(delay)
                continue
            raise _classify_error(exc, model_name) from exc

    raise _classify_error(last_exc or RuntimeError("Unknown error"), model_name)


def generate_gemini_embeddings(
    texts: List[str],
    task_type: str = "RETRIEVAL_DOCUMENT",
    model_name: Optional[str] = None,
    dimensions: Optional[int] = None,
    batch_size: int = DEFAULT_BATCH_SIZE,
    max_retries: int = DEFAULT_MAX_RETRIES,
    base_delay: float = DEFAULT_BASE_RETRY_DELAY,
    client=None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> List[List[float]]:
    """Generate L2-normalized 768-D Gemini embeddings for a batch of texts."""
    if not texts:
        return []

    if batch_size <= 0:
        raise ValueError("batch_size must be a positive integer.")

    cleaned_texts = [str(text).strip() for text in texts]
    if any(not text for text in cleaned_texts):
        raise ValueError("Cannot generate embeddings for empty text entries.")

    resolved_model = (model_name or settings.gemini_embedding_model).strip()
    resolved_dim = _resolve_dimensions(dimensions)
    active_client = _get_client(client)

    all_vectors: List[List[float]] = []
    for start in range(0, len(cleaned_texts), batch_size):
        batch = cleaned_texts[start : start + batch_size]
        batch_vectors = _call_embed_with_retry(
            client=active_client,
            contents=batch,
            model_name=resolved_model,
            task_type=task_type,
            dimensions=resolved_dim,
            max_retries=max_retries,
            base_delay=base_delay,
            sleep_fn=sleep_fn,
        )
        all_vectors.extend(batch_vectors)

    return all_vectors


def generate_gemini_embedding(
    text: str,
    task_type: str = "RETRIEVAL_DOCUMENT",
    model_name: Optional[str] = None,
    dimensions: Optional[int] = None,
    max_retries: int = DEFAULT_MAX_RETRIES,
    base_delay: float = DEFAULT_BASE_RETRY_DELAY,
    client=None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> List[float]:
    """Generate a single L2-normalized 768-D Gemini embedding."""
    cleaned = (text or "").strip()
    if not cleaned:
        raise ValueError("Text cannot be empty.")

    vectors = generate_gemini_embeddings(
        texts=[cleaned],
        task_type=task_type,
        model_name=model_name,
        dimensions=dimensions,
        batch_size=1,
        max_retries=max_retries,
        base_delay=base_delay,
        client=client,
        sleep_fn=sleep_fn,
    )
    return vectors[0]


def generate_gemini_query_embedding(
    query: str,
    model_name: Optional[str] = None,
    dimensions: Optional[int] = None,
    max_retries: int = DEFAULT_MAX_RETRIES,
    base_delay: float = DEFAULT_BASE_RETRY_DELAY,
    client=None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> List[float]:
    """Generate an L2-normalized 768-D embedding optimized for search/chat queries."""
    cleaned = (query or "").strip()
    if not cleaned:
        raise ValueError("Query text cannot be empty.")

    return generate_gemini_embedding(
        text=cleaned,
        task_type="RETRIEVAL_QUERY",
        model_name=model_name,
        dimensions=dimensions,
        max_retries=max_retries,
        base_delay=base_delay,
        client=client,
        sleep_fn=sleep_fn,
    )
