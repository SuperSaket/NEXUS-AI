"""Document processing service orchestrating PDF extraction and text chunking.

Pipeline (Phase 3 — no ChromaDB or Gemini calls yet):
1. Validate document_id format.
2. Locate the uploaded PDF safely in backend/storage/uploads/.
3. Extract text page by page with PyMuPDF (preserving 1-based page numbers).
4. Split extracted pages into overlapping word-based chunks with metadata.
5. Update document metadata status in the local JSON registry.
6. Return structured processing stats (never the full extracted PDF text).
"""

import json
import os
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from app.config import settings
from app.db.document_repository import (
    get_document_record,
    list_document_records,
    update_document_record,
)
from app.ingestion.chunker import chunk_document_pages
from app.ingestion.pdf_extractor import (
    PDFExtractionError,
    extract_pdf_bytes,
    extract_pdf_document,
)
from app.storage.supabase_storage import download_pdf_bytes

_registry_lock = threading.RLock()


class InvalidDocumentIdError(ValueError):
    """Raised when a document_id is not a valid UUID."""


class DocumentNotFoundError(LookupError):
    """Raised when a document record or its uploaded PDF file cannot be found."""


def validate_document_id(document_id: str) -> str:
    """Ensure document_id is a valid UUID string to prevent path injection."""
    try:
        parsed = uuid.UUID(str(document_id).strip())
        return str(parsed)
    except (ValueError, AttributeError) as exc:
        raise InvalidDocumentIdError("Invalid document_id format.") from exc


def load_registry(owner_id: Optional[str] = None) -> List[Dict[str, object]]:
    """Load document metadata from Supabase (cloud mode, scoped by owner_id) or local JSON."""
    if settings.use_supabase:
        return list_document_records(owner_id=owner_id)

    with _registry_lock:
        if not settings.registry_path.exists():
            return []
        try:
            data = json.loads(settings.registry_path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (json.JSONDecodeError, OSError):
            return []


def save_registry(records: List[Dict[str, object]]) -> None:
    """Atomically persist document metadata locally (unused in Supabase mode)."""
    if settings.use_supabase:
        return

    with _registry_lock:
        settings.ensure_storage_dirs()
        tmp_path: Path = settings.registry_path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(records, indent=2), encoding="utf-8")
        os.replace(tmp_path, settings.registry_path)


def _update_registry_record(
    document_id: str,
    updates: Dict[str, object],
    owner_id: Optional[str] = None,
) -> None:
    """Merge status/processing metadata updates in Supabase or the local JSON registry."""
    if settings.use_supabase:
        update_document_record(document_id, updates, owner_id=owner_id)
        return

    with _registry_lock:
        records = load_registry()
        updated = False
        for record in records:
            if record.get("document_id") == document_id:
                record.update(updates)
                updated = True
                break
        if updated:
            save_registry(records)


def _locate_document(
    document_id: str,
    owner_id: Optional[str] = None,
) -> Tuple[Dict[str, object], object]:
    """Locate document metadata (enforcing owner_id when set) and path/storage key."""
    if settings.use_supabase:
        target = get_document_record(document_id, owner_id=owner_id)
        if target is None:
            raise DocumentNotFoundError(f"Document '{document_id}' not found.")
        storage_path = str(target.get("storage_path") or f"{document_id}.pdf")
        return target, storage_path

    records = load_registry()
    target = next((r for r in records if r.get("document_id") == document_id), None)
    if target is None:
        raise DocumentNotFoundError(f"Document '{document_id}' not found.")

    stored_filename = str(target.get("stored_filename") or f"{document_id}.pdf")
    stored_path = (settings.upload_dir / stored_filename).resolve()

    if stored_path.parent != settings.upload_dir.resolve() or not stored_path.exists():
        raise DocumentNotFoundError(
            f"PDF file for document '{document_id}' is missing from storage."
        )

    return target, stored_path


def extract_and_chunk_document(
    document_id: str,
    chunk_size: Optional[int] = None,
    chunk_overlap: Optional[int] = None,
    owner_id: Optional[str] = None,
) -> Dict[str, object]:
    """Run full extraction and chunking for a stored PDF and return summary + chunks.

    Intended for internal service use (Phase 4 will pass `chunks` directly
    to Sentence Transformers + ChromaDB). API routes should return only the
    lightweight `summary` dictionary without the full extracted text.
    """
    valid_id = validate_document_id(document_id)
    record, stored_ref = _locate_document(valid_id, owner_id=owner_id)
    filename = str(record.get("filename", f"{valid_id}.pdf"))

    effective_size = chunk_size if chunk_size is not None else settings.chunk_size
    effective_overlap = (
        chunk_overlap if chunk_overlap is not None else settings.chunk_overlap
    )

    try:
        if settings.use_supabase:
            pdf_bytes = download_pdf_bytes(str(stored_ref))
            extraction = extract_pdf_bytes(pdf_bytes)
        else:
            extraction = extract_pdf_document(stored_ref)
        chunks = chunk_document_pages(
            pages=extraction["pages"],
            document_id=valid_id,
            filename=filename,
            chunk_size=effective_size,
            chunk_overlap=effective_overlap,
        )
    except PDFExtractionError:
        _update_registry_record(
            valid_id,
            {
                "status": "error",
                "processed_at": datetime.now(timezone.utc).isoformat(),
            },
            owner_id=owner_id,
        )
        raise

    total_pages = int(extraction["total_pages"])
    extracted_pages = int(extraction["extracted_pages"])
    empty_pages = list(extraction["empty_pages"])
    total_chars = int(extraction["total_characters"])
    total_chunks = len(chunks)

    if extracted_pages == 0:
        processing_status = "processed_empty"
        message = (
            "PDF processed, but no selectable text was found on any page "
            "(it may contain blank pages or scanned images)."
        )
    else:
        processing_status = "processed"
        message = (
            "PDF text extracted and chunked successfully. "
            "Ready for embedding generation and vector indexing."
        )

    _update_registry_record(
        valid_id,
        {
            "status": processing_status,
            "page_count": total_pages,
            "extracted_pages": extracted_pages,
            "total_chunks": total_chunks,
            "processed_at": datetime.now(timezone.utc).isoformat(),
        },
        owner_id=owner_id,
    )

    summary = {
        "document_id": valid_id,
        "filename": filename,
        "total_pages": total_pages,
        "extracted_pages": extracted_pages,
        "empty_pages": empty_pages,
        "total_extracted_characters": total_chars,
        "total_chunks": total_chunks,
        "chunk_size_words": effective_size,
        "chunk_overlap_words": effective_overlap,
        "processing_status": processing_status,
        "message": message,
    }

    return {
        "summary": summary,
        "chunks": chunks,
    }


def process_document(
    document_id: str,
    chunk_size: Optional[int] = None,
    chunk_overlap: Optional[int] = None,
    owner_id: Optional[str] = None,
) -> Dict[str, object]:
    """Process a stored PDF and return ONLY structured summary metadata."""
    result = extract_and_chunk_document(
        document_id=document_id,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        owner_id=owner_id,
    )
    return result["summary"]
