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

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse

from app.auth.security import AuthenticatedUser, get_current_user
from app.config import settings
from app.db.document_repository import (
    DocumentRepositoryError,
    create_document_record,
    delete_document_record,
    update_document_record,
)
from app.db.pgvector_store import PgVectorStoreError
from app.db.supabase_client import SupabaseClientError, SupabaseConfigurationError
from app.ingestion.pdf_extractor import (
    PDFExtractionError,
    get_pdf_page_count,
    get_pdf_page_count_bytes,
)
from app.models.schemas import (
    DocumentDeleteResponse,
    DocumentFileUrlResponse,
    DocumentIndexResponse,
    DocumentInfo,
    DocumentListResponse,
    DocumentProcessResponse,
    DocumentUploadResponse,
    UploadUrlRequest,
    UploadUrlResponse,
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
from app.services.storage_provider import delete_document_chunks
from app.storage.supabase_storage import (
    SupabaseStorageError,
    create_signed_download_url,
    create_signed_upload_url,
    delete_pdf_object,
    download_pdf_bytes,
    upload_pdf_bytes,
)
from app.vectorstore.chroma_store import VectorStoreError
from app.vectorstore.embeddings import EmbeddingError
from app.vectorstore.gemini_embeddings import (
    GeminiEmbeddingAuthError,
    GeminiEmbeddingConfigError,
    GeminiEmbeddingError,
    GeminiEmbeddingQuotaError,
)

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
    "/upload-url",
    response_model=UploadUrlResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Request a short-lived signed URL for direct PDF upload to private Supabase Storage",
)
def request_signed_upload_url(
    payload: UploadUrlRequest,
    current_user: AuthenticatedUser | None = Depends(get_current_user),
) -> UploadUrlResponse:
    """Create a pending document row and return a private signed upload URL."""
    if not settings.use_supabase:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Signed upload URLs require STORAGE_BACKEND=supabase.",
        )

    safe_filename = _sanitize_filename(payload.filename)
    if not safe_filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only PDF files (.pdf) are accepted.",
        )

    content_type = (payload.content_type or "application/pdf").lower()
    if content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported content type '{content_type}'. Please upload a PDF.",
        )

    if payload.size_bytes > settings.max_upload_size_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File exceeds the {settings.max_upload_size_mb} MB upload limit.",
        )

    owner_id = current_user.user_id if current_user is not None else None
    document_id = str(uuid.uuid4())
    # New authenticated uploads live under <owner_id>/<document_id>.pdf; legacy
    # PDFs remain readable at their existing flat storage_path from Postgres.
    storage_path = f"{owner_id}/{document_id}.pdf" if owner_id else f"{document_id}.pdf"
    uploaded_at = datetime.now(timezone.utc).isoformat()

    record_payload: Dict[str, object] = {
        "document_id": document_id,
        "filename": safe_filename,
        "storage_path": storage_path,
        "size_bytes": int(payload.size_bytes),
        "page_count": None,
        "status": "pending_upload",
        "uploaded_at": uploaded_at,
    }
    if owner_id is not None:
        record_payload["owner_id"] = owner_id

    try:
        signed = create_signed_upload_url(storage_path)
        create_document_record(record_payload)
    except SupabaseConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        )
    except (SupabaseClientError, SupabaseStorageError, DocumentRepositoryError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        )

    return UploadUrlResponse(
        document_id=document_id,
        filename=safe_filename,
        storage_path=str(signed["path"]),
        bucket=str(signed["bucket"]),
        signed_url=str(signed["signed_url"]),
        token=signed.get("token"),
        expires_in=settings.signed_url_ttl_seconds,
        status="pending_upload",
        message="Upload the PDF directly to signed_url, then call /api/documents/{document_id}/confirm.",
    )


@router.post(
    "/{document_id}/confirm",
    response_model=DocumentUploadResponse,
    summary="Confirm a direct Supabase Storage PDF upload and validate its contents",
)
def confirm_signed_upload(
    document_id: str,
    current_user: AuthenticatedUser | None = Depends(get_current_user),
) -> DocumentUploadResponse:
    """Verify the uploaded object in private storage is a valid non-empty PDF."""
    if not settings.use_supabase:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Upload confirmation requires STORAGE_BACKEND=supabase.",
        )

    owner_id = current_user.user_id if current_user is not None else None
    try:
        valid_id = validate_document_id(document_id)
        record, storage_ref = _locate_document(valid_id, owner_id=owner_id)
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
    except SupabaseConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        )
    except (SupabaseClientError, DocumentRepositoryError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        )

    storage_path = str(storage_ref)
    try:
        content = download_pdf_bytes(storage_path)
    except SupabaseStorageError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Uploaded PDF could not be verified in storage. {exc}",
        )

    if len(content) > settings.max_upload_size_bytes:
        try:
            delete_pdf_object(storage_path)
            delete_document_record(valid_id, owner_id=owner_id)
        except Exception:
            pass
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File exceeds the {settings.max_upload_size_mb} MB upload limit.",
        )

    if not content.startswith(b"%PDF-"):
        try:
            delete_pdf_object(storage_path)
            delete_document_record(valid_id, owner_id=owner_id)
        except Exception:
            pass
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded object is not a valid PDF document and was removed.",
        )

    page_count = None
    try:
        page_count = get_pdf_page_count_bytes(content)
    except Exception:
        page_count = None

    filename = str(record.get("filename") or f"{valid_id}.pdf")
    try:
        update_document_record(
            valid_id,
            {
                "status": "uploaded",
                "size_bytes": len(content),
                "page_count": page_count,
            },
            owner_id=owner_id,
        )
    except (SupabaseClientError, DocumentRepositoryError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        )

    return DocumentUploadResponse(
        document_id=valid_id,
        filename=filename,
        size_bytes=len(content),
        status="uploaded",
        message="PDF upload confirmed and verified. Ready to process and index.",
    )


@router.post(
    "/upload",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a PDF document",
)
async def upload_document(
    file: UploadFile = File(...),
    current_user: AuthenticatedUser | None = Depends(get_current_user),
) -> DocumentUploadResponse:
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

    # 5. Store via Supabase private bucket (cloud mode) or UUID local file (local mode)
    document_id = str(uuid.uuid4())
    uploaded_at = datetime.now(timezone.utc).isoformat()

    if settings.use_supabase:
        owner_id = current_user.user_id if current_user is not None else None
        storage_path = f"{owner_id}/{document_id}.pdf" if owner_id else f"{document_id}.pdf"
        page_count = None
        try:
            page_count = get_pdf_page_count_bytes(content)
        except Exception:
            page_count = None
        record_payload: Dict[str, object] = {
            "document_id": document_id,
            "filename": safe_filename,
            "storage_path": storage_path,
            "size_bytes": len(content),
            "page_count": page_count,
            "status": "uploaded",
            "uploaded_at": uploaded_at,
        }
        if owner_id is not None:
            record_payload["owner_id"] = owner_id
        try:
            upload_pdf_bytes(storage_path, content)
            create_document_record(record_payload)
        except SupabaseConfigurationError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            )
        except (SupabaseClientError, SupabaseStorageError, DocumentRepositoryError) as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=str(exc),
            )

        return DocumentUploadResponse(
            document_id=document_id,
            filename=safe_filename,
            size_bytes=len(content),
            status="uploaded",
            message="PDF saved to private Supabase Storage. Ready to process and index.",
        )

    settings.ensure_storage_dirs()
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
def list_documents(
    current_user: AuthenticatedUser | None = Depends(get_current_user),
) -> DocumentListResponse:
    """Return metadata for uploaded PDF documents scoped to the current user."""
    owner_id = current_user.user_id if current_user is not None else None
    records = load_registry(owner_id=owner_id)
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
    summary="Serve an uploaded PDF file inline (local) or redirect to a signed URL (Supabase)",
    responses={
        200: {"content": {"application/pdf": {}, "application/json": {}}},
        307: {"description": "Redirect to short-lived signed Supabase Storage URL"},
        400: {"description": "Invalid document_id format"},
        404: {"description": "Document or file not found"},
    },
)
def get_document_file(
    document_id: str,
    response_format: str = Query(default="redirect", alias="format"),
    current_user: AuthenticatedUser | None = Depends(get_current_user),
):
    """Safely serve a PDF inline locally or via a short-lived private signed URL."""
    owner_id = current_user.user_id if current_user is not None else None
    try:
        valid_id = validate_document_id(document_id)
        record, stored_ref = _locate_document(valid_id, owner_id=owner_id)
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
    except SupabaseConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        )
    except (SupabaseClientError, DocumentRepositoryError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        )

    safe_download_name = _sanitize_filename(str(record.get("filename") or "document.pdf"))

    if settings.use_supabase:
        try:
            signed_url = create_signed_download_url(
                str(stored_ref), expires_in=settings.signed_url_ttl_seconds
            )
        except SupabaseConfigurationError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            )
        except (SupabaseClientError, SupabaseStorageError) as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=str(exc),
            )

        if response_format.lower() == "json":
            payload = DocumentFileUrlResponse(
                document_id=valid_id,
                filename=safe_download_name,
                signed_url=signed_url,
                expires_in=settings.signed_url_ttl_seconds,
            )
            return JSONResponse(
                content=payload.model_dump(),
                headers={"Cache-Control": "private, no-store"},
            )

        return RedirectResponse(
            url=signed_url,
            status_code=status.HTTP_307_TEMPORARY_REDIRECT,
            headers={"Cache-Control": "private, no-store"},
        )

    return FileResponse(
        path=stored_ref,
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
def process_uploaded_document(
    document_id: str,
    current_user: AuthenticatedUser | None = Depends(get_current_user),
) -> DocumentProcessResponse:
    """Run PDF extraction and word-based overlapping chunking."""
    owner_id = current_user.user_id if current_user is not None else None
    try:
        summary = process_document(document_id, owner_id=owner_id)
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
    except SupabaseConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        )
    except (SupabaseClientError, SupabaseStorageError, DocumentRepositoryError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        )


@router.post(
    "/{document_id}/index",
    response_model=DocumentIndexResponse,
    summary="Embed and index an uploaded PDF document into the vector store",
)
def index_uploaded_document(
    document_id: str,
    current_user: AuthenticatedUser | None = Depends(get_current_user),
) -> DocumentIndexResponse:
    """Run extraction, chunking, embedding generation, and vector storage."""
    owner_id = current_user.user_id if current_user is not None else None
    try:
        valid_id = validate_document_id(document_id)
        if owner_id is not None:
            _locate_document(valid_id, owner_id=owner_id)
        result = index_document(valid_id, owner_id=owner_id)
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
        SupabaseStorageError,
        DocumentRepositoryError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        )


@router.delete(
    "/{document_id}",
    response_model=DocumentDeleteResponse,
    summary="Delete a document and its vector records",
)
def delete_document(
    document_id: str,
    current_user: AuthenticatedUser | None = Depends(get_current_user),
) -> DocumentDeleteResponse:
    """Delete an uploaded PDF file, its metadata record, and any vector records."""
    # Allow only UUID-like IDs to keep path resolution completely safe.
    try:
        valid_id = validate_document_id(document_id)
    except InvalidDocumentIdError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid document_id format.",
        )

    owner_id = current_user.user_id if current_user is not None else None
    if settings.use_supabase:
        try:
            target, storage_ref = _locate_document(valid_id, owner_id=owner_id)
        except DocumentNotFoundError:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Document '{valid_id}' not found.",
            )
        except SupabaseConfigurationError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            )
        except (SupabaseClientError, DocumentRepositoryError) as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=str(exc),
            )

        file_deleted = False
        try:
            file_deleted = delete_pdf_object(str(storage_ref))
        except Exception:
            file_deleted = False

        vectors_deleted = 0
        try:
            vectors_deleted = delete_document_chunks(valid_id)
        except Exception:
            vectors_deleted = 0

        try:
            delete_document_record(valid_id, owner_id=owner_id)
        except (SupabaseClientError, DocumentRepositoryError) as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=str(exc),
            )

        return DocumentDeleteResponse(
            document_id=valid_id,
            filename=str(target.get("filename")),
            file_deleted=file_deleted,
            vectors_deleted=vectors_deleted,
            message="Document and any associated vector records deleted.",
        )

    records = _load_registry()
    target = next((r for r in records if r.get("document_id") == valid_id), None)
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{valid_id}' not found.",
        )

    # Remove PDF file from disk if present
    stored_filename = str(target.get("stored_filename") or f"{valid_id}.pdf")
    stored_path = (settings.upload_dir / stored_filename).resolve()
    file_deleted = False
    if stored_path.parent == settings.upload_dir.resolve() and stored_path.exists():
        stored_path.unlink()
        file_deleted = True

    # Remove associated vector records from ChromaDB (0 if not yet indexed)
    vectors_deleted = 0
    try:
        vectors_deleted = delete_document_chunks(valid_id)
    except Exception:
        vectors_deleted = 0

    remaining = [r for r in records if r.get("document_id") != valid_id]
    _save_registry(remaining)

    return DocumentDeleteResponse(
        document_id=valid_id,
        filename=str(target.get("filename")),
        file_deleted=file_deleted,
        vectors_deleted=vectors_deleted,
        message="Document and any associated vector records deleted.",
    )
