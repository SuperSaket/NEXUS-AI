"""Sentence Transformers embedding generator.

Uses sentence-transformers/all-MiniLM-L6-v2 (configured in app/config.py).
The model is loaded lazily once and cached in memory so subsequent requests
never reload the model weights.
"""

from typing import List, Optional

from app.config import settings

_model_instance = None
_loaded_model_name: Optional[str] = None


class EmbeddingError(RuntimeError):
    """Raised safely when the embedding model fails to load or encode input."""


def get_embedding_model(model_name: Optional[str] = None):
    """Load and cache the configured SentenceTransformer model lazily."""
    global _model_instance, _loaded_model_name
    target_model = (model_name or settings.embedding_model).strip()

    if _model_instance is not None and _loaded_model_name == target_model:
        return _model_instance

    try:
        from sentence_transformers import SentenceTransformer

        _model_instance = SentenceTransformer(target_model)
        _loaded_model_name = target_model
        return _model_instance
    except Exception as exc:
        raise EmbeddingError(
            f"Failed to load embedding model '{target_model}' ({type(exc).__name__})."
        ) from exc


def generate_embeddings(texts: List[str]) -> List[List[float]]:
    """Generate L2-normalized dense embeddings for a list of document chunks."""
    if not texts:
        return []

    cleaned_texts = [str(text).strip() for text in texts]
    if any(not text for text in cleaned_texts):
        raise ValueError("Cannot generate embeddings for empty text entries.")

    model = get_embedding_model()
    try:
        vectors = model.encode(
            cleaned_texts,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return vectors.tolist()
    except Exception as exc:
        raise EmbeddingError(
            f"Failed to generate chunk embeddings ({type(exc).__name__})."
        ) from exc


def generate_query_embedding(query: str) -> List[float]:
    """Generate an L2-normalized embedding for a user query using the same model."""
    cleaned = (query or "").strip()
    if not cleaned:
        raise ValueError("Query text cannot be empty.")

    model = get_embedding_model()
    try:
        vector = model.encode(
            [cleaned],
            normalize_embeddings=True,
            show_progress_bar=False,
        )[0]
        return vector.tolist()
    except Exception as exc:
        raise EmbeddingError(
            f"Failed to generate query embedding ({type(exc).__name__})."
        ) from exc
