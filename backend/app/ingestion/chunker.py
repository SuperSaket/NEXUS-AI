"""Word-based text chunking utilities preserving document and page metadata.

Default settings (configured in app/config.py and .env):
- CHUNK_SIZE = 800 words
- CHUNK_OVERLAP = 120 words

Splitting operates on whole words so no word is ever cut in half.
"""

from typing import Dict, List, Optional

from app.config import settings


def split_text_into_word_chunks(
    text: str,
    chunk_size: Optional[int] = None,
    chunk_overlap: Optional[int] = None,
) -> List[str]:
    """Split text into overlapping word-based chunks without breaking words.

    Example with chunk_size=800 and chunk_overlap=120:
    - Chunk 0 covers words [0..799]
    - Chunk 1 starts at word 680 (120-word overlap with Chunk 0)
    """
    size = chunk_size if chunk_size is not None else settings.chunk_size
    overlap = chunk_overlap if chunk_overlap is not None else settings.chunk_overlap

    if size <= 0:
        raise ValueError("chunk_size must be a positive integer.")
    if overlap < 0 or overlap >= size:
        raise ValueError("chunk_overlap must be >= 0 and smaller than chunk_size.")

    words = text.split()
    if not words:
        return []

    total_words = len(words)
    if total_words <= size:
        return [" ".join(words)]

    chunks: List[str] = []
    step = size - overlap
    start = 0

    while start < total_words:
        end = min(start + size, total_words)
        chunks.append(" ".join(words[start:end]))

        if end >= total_words:
            break
        start += step

    return chunks


def split_text_with_overlap(
    text: str,
    chunk_size: Optional[int] = None,
    chunk_overlap: Optional[int] = None,
) -> List[str]:
    """Backward-compatible alias for split_text_into_word_chunks."""
    return split_text_into_word_chunks(
        text=text,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )


def chunk_document_pages(
    pages: List[Dict[str, object]],
    document_id: str,
    filename: str,
    chunk_size: Optional[int] = None,
    chunk_overlap: Optional[int] = None,
) -> List[Dict[str, object]]:
    """Convert extracted PDF pages into metadata-rich chunk dictionaries.

    Empty pages are skipped automatically so no blank chunks are generated.

    Each returned item contains:
        - chunk_id: unique ID (e.g., "<document_id>-p1-c0")
        - text: chunk text content
        - metadata: {
            "document_id": str,
            "filename": str,
            "page_number": int,
            "chunk_index": int,
            "word_count": int,
            "char_count": int,
          }
    """
    if not document_id or not str(document_id).strip():
        raise ValueError("document_id is required to generate chunk metadata.")

    records: List[Dict[str, object]] = []
    global_index = 0

    for page in pages:
        page_number = int(page.get("page_number", 0))
        page_text = str(page.get("text", "")).strip()
        if not page_text:
            continue

        segments = split_text_into_word_chunks(
            text=page_text,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )

        for segment in segments:
            records.append(
                {
                    "chunk_id": f"{document_id}-p{page_number}-c{global_index}",
                    "text": segment,
                    "metadata": {
                        "document_id": document_id,
                        "filename": filename,
                        "page_number": page_number,
                        "chunk_index": global_index,
                        "word_count": len(segment.split()),
                        "char_count": len(segment),
                    },
                }
            )
            global_index += 1

    return records
