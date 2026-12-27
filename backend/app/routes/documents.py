"""Document management endpoints: upload, list, process, and delete PDFs.

Uploaded files are stored under backend/storage/uploads/<document_id>.pdf so
user-supplied filenames can never trigger path traversal attacks. Metadata is
tracked in backend/storage/documents_registry.json (gitignored).
"""

import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

from fastapi import APIRouter, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse

from app.config import settings
from app.ingestion.pdf_extractor import PDFExtractionError, get_pdf_page_count
from app.models.schemas import (
    DocumentDeleteResponse,
    DocumentIndexResponse,
    DocumentInfo,
    DocumentListResponse,
    DocumentProcessResponse,
    DocumentUploadResponse,
)
from app.services.document_processing_service import (
    DocumentNotFoundError,
    InvalidDocumentIdError,
    _locate_document,
    load_registry,
    process_document,
    save_registry,
    validate_document_id,
)
from app.services.indexing_service import index_document
from app.vectorstore.chroma_store import VectorStoreError, delete_document_chunks
from app.vectorstore.embeddings import EmbeddingError

router = APIRouter(prefix="/api/documents", tags=["Documents"])

ALLOWED_CONTENT_TYPES = {"application/pdf", "application/octet-stream", ""}


def _sanitize_filename(raw_name: str) -> str:
    """Strip directory components and unsafe characters while keeping display name."""
    basename = Path(raw_name or "document.pdf").name
    cleaned = re.sub(r"[^\w.\- ()]", "_", basename).strip()
    return cleaned or "document.pdf"


def _load_registry() -> List[Dict[str, object]]:
    """Read uploaded document metadata via the shared processing service helper."""
    return load_registry()


def _save_registry(records: List[Dict[str, object]]) -> None:
    """Persist document metadata via the shared processing service helper."""
    save_registry(records)


@router.post(
    "/upload",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a PDF document",
)
async def upload_document(file: UploadFile = File(...)) -> DocumentUploadResponse:
    """Validate and safely store an uploaded PDF file."""
    safe_filename = _sanitize_filename(file.filename or "")

    # 1. Validate file extension
    if not safe_filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only PDF files (.pdf) are accepted.",
        )

    # 2. Validate MIME type header
    content_type = (file.content_type or "").lower()
    if content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported content type '{content_type}'. Please upload a PDF.",
        )

    # 3. Stream upload bytes in 1 MB chunks with early size cutoff
    max_bytes = settings.max_upload_size_bytes
    chunk_buffer = bytearray()
    try:
        while True:
            piece = await file.read(1024 * 1024)
            if not piece:
                break
            chunk_buffer.extend(piece)
            if len(chunk_buffer) > max_bytes:
                raise HTTPException(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    detail=f"File exceeds the {settings.max_upload_size_mb} MB upload limit.",
                )
    finally:
        await file.close()

    content = bytes(chunk_buffer)
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    # 4. Validate PDF magic bytes (%PDF-)
    if not content.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File content is not a valid PDF document.",
        )

    # 5. Save using a generated UUID filename to prevent path traversal
    settings.ensure_storage_dirs()
    document_id = str(uuid.uuid4())
    stored_path = (settings.upload_dir / f"{document_id}.pdf").resolve()

    if stored_path.parent != settings.upload_dir.resolve():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid storage destination.",
        )

    stored_path.write_bytes(content)

    # Best-effort page count inspection via PyMuPDF
    page_count = None
    try:
        page_count = get_pdf_page_count(stored_path)
    except Exception:
        page_count = None

    uploaded_at = datetime.now(timezone.utc).isoformat()
    record = {
        "document_id": document_id,
        "filename": safe_filename,
        "stored_filename": stored_path.name,
        "size_bytes": len(content),
        "page_count": page_count,
        "status": "uploaded",
        "uploaded_at": uploaded_at,
    }

    records = _load_registry()
    records.insert(0, record)
    _save_registry(records)

    return DocumentUploadResponse(
        document_id=document_id,
        filename=safe_filename,
        size_bytes=len(content),
        status="uploaded",
        message="PDF saved successfully. Text extraction and vector indexing run in Phases 3–4.",
    )


@router.get(
    "",
    response_model=DocumentListResponse,
    summary="List uploaded documents",
)
async def list_documents() -> DocumentListResponse:
    """Return metadata for all uploaded PDF documents."""
    records = _load_registry()
    documents = [
        DocumentInfo(
            document_id=str(item["document_id"]),
            filename=str(item["filename"]),
            size_bytes=int(item.get("size_bytes", 0)),
            page_count=item.get("page_count"),
            status=str(item.get("status", "uploaded")),
            uploaded_at=str(item.get("uploaded_at", "")),
        )
        for item in records
    ]
    return DocumentListResponse(documents=documents, total=len(documents))


@router.get(
    "/{document_id}/file",
    summary="Serve an uploaded PDF file inline for preview",
    responses={
        200: {"content": {"application/pdf": {}}},
        400: {"description": "Invalid document_id format"},
        404: {"description": "Document or file not found"},
    },
)
async def get_document_file(document_id: str) -> FileResponse:
    """Safely stream an uploaded PDF inline with strict path and header guards."""
    try:
        valid_id = validate_document_id(document_id)
        record, stored_path = _locate_document(valid_id)
    except InvalidDocumentIdError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )
    except DocumentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        )

    safe_download_name = _sanitize_filename(str(record.get("filename") or "document.pdf"))
    return FileResponse(
        path=stored_path,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{safe_download_name}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, max-age=300",
        },
    )


@router.post(
    "/{document_id}/process",
    response_model=DocumentProcessResponse,
    summary="Extract text and chunk an uploaded PDF document",
)
def process_uploaded_document(document_id: str) -> DocumentProcessResponse:
    """Run Phase 3 PDF extraction and word-based overlapping chunking."""
    try:
        summary = process_document(document_id)
        return DocumentProcessResponse(**summary)
    except InvalidDocumentIdError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )
    except DocumentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        )
    except PDFExtractionError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )


@router.post(
    "/{document_id}/index",
    response_model=DocumentIndexResponse,
    summary="Embed and index an uploaded PDF document into ChromaDB",
)
def index_uploaded_document(document_id: str) -> DocumentIndexResponse:
    """Run Phase 4 extraction, chunking, embedding generation, and vector storage."""
    try:
        result = index_document(document_id)
        return DocumentIndexResponse(**result)
    except InvalidDocumentIdError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )
    except DocumentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        )
    except PDFExtractionError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        )
    except (EmbeddingError, VectorStoreError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        )


@router.delete(
    "/{document_id}",
    response_model=DocumentDeleteResponse,
    summary="Delete a document and its vector records",
)
async def delete_document(document_id: str) -> DocumentDeleteResponse:
    """Delete an uploaded PDF file, its metadata record, and any ChromaDB vectors."""
    # Allow only UUID-like IDs to keep path resolution completely safe.
    try:
        uuid.UUID(document_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid document_id format.",
        )

    records = _load_registry()
    target = next((r for r in records if r.get("document_id") == document_id), None)
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{document_id}' not found.",
        )

    # Remove PDF file from disk if present
    stored_filename = str(target.get("stored_filename") or f"{document_id}.pdf")
    stored_path = (settings.upload_dir / stored_filename).resolve()
    file_deleted = False
    if stored_path.parent == settings.upload_dir.resolve() and stored_path.exists():
        stored_path.unlink()
        file_deleted = True

    # Remove associated vector records from ChromaDB (0 if not yet indexed)
    vectors_deleted = 0
    try:
        vectors_deleted = delete_document_chunks(document_id)
    except Exception:
        vectors_deleted = 0

    remaining = [r for r in records if r.get("document_id") != document_id]
    _save_registry(remaining)

    return DocumentDeleteResponse(
        document_id=document_id,
        filename=str(target.get("filename")),
        file_deleted=file_deleted,
        vectors_deleted=vectors_deleted,
        message="Document and any associated vector records deleted.",
    )
