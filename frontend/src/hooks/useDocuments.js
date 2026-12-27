import { useCallback, useState } from 'react';
import { useAppContext } from '../context/AppContext';
import {
  confirmDocumentUpload as confirmDocumentUploadApi,
  deleteDocument as deleteDocumentApi,
  indexDocument as indexDocumentApi,
  processDocument as processDocumentApi,
  requestUploadUrl as requestUploadUrlApi,
  uploadDocument as uploadDocumentApi,
  uploadFileToSignedUrl,
} from '../services/api';

/**
 * Formats byte count into a clean human-readable label (e.g., "2.1 MB").
 */
export function formatFileSize(bytes) {
  if (!bytes || bytes <= 0) return '0 KB';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

/**
 * Custom hook encapsulating the real FastAPI document lifecycle:
 * Upload -> Extract & Chunk (Process) -> Embed & Store (Index) -> Delete.
 */
export function useDocuments() {
  const {
    documents,
    setDocuments,
    isLoadingDocs,
    docsError,
    refreshDocuments,
    logActivity,
    focusedDocumentId,
    setFocusedDocumentId,
  } = useAppContext();

  const [actionError, setActionError] = useState('');
  const [actionNotice, setActionNotice] = useState('');
  const [busyDocumentIds, setBusyDocumentIds] = useState([]);

  const setBusy = useCallback((docId, busy) => {
    setBusyDocumentIds((prev) =>
      busy ? (prev.includes(docId) ? prev : [...prev, docId]) : prev.filter((id) => id !== docId)
    );
  }, []);

  const uploadFiles = useCallback(
    async (files) => {
      const fileArray = Array.from(files || []);
      const accepted = [];
      const rejected = [];

      fileArray.forEach((file) => {
        const isPdf =
          file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf');
        if (!isPdf) {
          rejected.push(`${file.name} (only PDF files are supported)`);
          return;
        }
        accepted.push(file);
      });

      setActionError('');
      setActionNotice('');
      const uploadedIds = [];

      for (const file of accepted) {
        const tempId = `temp-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
        setDocuments((prev) => [
          {
            id: tempId,
            name: file.name,
            sizeBytes: file.size,
            pages: 0,
            status: 'uploading',
            progress: 20,
            uploadedAt: new Date().toISOString(),
          },
          ...prev,
        ]);

        let activeId = tempId;
        let createdPendingId = null;
        try {
          // Step 1: Prefer direct signed upload (request URL -> PUT -> confirm).
          // Fall back automatically to legacy /upload when backend runs in local mode (503).
          let uploaded = null;
          try {
            const signed = await requestUploadUrlApi({
              filename: file.name,
              sizeBytes: file.size,
              contentType: file.type || 'application/pdf',
            });
            createdPendingId = signed.document_id;
            activeId = signed.document_id;

            setDocuments((prev) =>
              prev.map((doc) =>
                doc.id === tempId
                  ? {
                      ...doc,
                      id: activeId,
                      name: signed.filename || file.name,
                      status: 'uploading',
                      progress: 32,
                    }
                  : doc
              )
            );
            setBusy(activeId, true);

            await uploadFileToSignedUrl(signed.signed_url, file);
            uploaded = await confirmDocumentUploadApi(activeId);
            createdPendingId = null;
          } catch (signedErr) {
            if (signedErr?.status === 503 && !createdPendingId) {
              // Backend is in local mode (STORAGE_BACKEND=local) -> use existing upload API
              uploaded = await uploadDocumentApi(file);
              activeId = uploaded.document_id;
              setBusy(activeId, true);
            } else {
              throw signedErr;
            }
          }

          setDocuments((prev) =>
            prev.map((doc) =>
              doc.id === tempId || doc.id === activeId
                ? {
                    ...doc,
                    id: activeId,
                    name: uploaded.filename,
                    sizeBytes: uploaded.size_bytes,
                    status: 'processing',
                    progress: 52,
                  }
                : doc
            )
          );

          // Step 2: Extract text & chunk with PyMuPDF
          const processed = await processDocumentApi(activeId);
          setDocuments((prev) =>
            prev.map((doc) =>
              doc.id === activeId
                ? {
                    ...doc,
                    pages: processed.total_pages,
                    status: 'indexing',
                    progress: 80,
                    processingInfo: processed,
                  }
                : doc
            )
          );

          // Step 3: Embed & store in active vector store (pgvector or ChromaDB)
          const indexed = await indexDocumentApi(activeId);
          setDocuments((prev) =>
            prev.map((doc) =>
              doc.id === activeId
                ? {
                    ...doc,
                    status: indexed.indexing_status || 'indexed',
                    progress: 100,
                    indexedChunks: indexed.indexed_chunks,
                  }
                : doc
            )
          );

          logActivity(
            'upload',
            `Indexed ${uploaded.filename}`,
            `${processed.total_pages} pages · ${indexed.indexed_chunks} chunks`
          );
          if (indexed.indexing_status === 'indexed') {
            uploadedIds.push(activeId);
          }
          setActionNotice(
            `Uploaded, processed, and indexed “${uploaded.filename}” (${indexed.indexed_chunks} chunk${
              indexed.indexed_chunks === 1 ? '' : 's'
            }).`
          );
        } catch (err) {
          if (createdPendingId) {
            try {
              await deleteDocumentApi(createdPendingId);
            } catch {
              // Best-effort cleanup of abandoned pending_upload record
            }
          }
          const message = err.message || `Failed to process ${file.name}.`;
          setActionError(message);
          setDocuments((prev) =>
            prev.filter((doc) => doc.id !== tempId && doc.id !== createdPendingId)
          );
          await refreshDocuments();
        } finally {
          setBusy(activeId, false);
        }
      }

      if (accepted.length > 0) {
        await refreshDocuments();
      }

      return { acceptedCount: accepted.length, rejected, uploadedIds };
    },
    [setDocuments, setBusy, logActivity, refreshDocuments]
  );

  const processExistingDocument = useCallback(
    async (docId) => {
      setActionError('');
      setActionNotice('');
      setBusy(docId, true);
      setDocuments((prev) =>
        prev.map((doc) =>
          doc.id === docId ? { ...doc, status: 'processing', progress: 50 } : doc
        )
      );
      try {
        const processed = await processDocumentApi(docId);
        setDocuments((prev) =>
          prev.map((doc) =>
            doc.id === docId
              ? {
                  ...doc,
                  pages: processed.total_pages,
                  status: processed.processing_status,
                  progress: undefined,
                  processingInfo: processed,
                }
              : doc
          )
        );
        logActivity(
          'process',
          `Processed ${processed.filename}`,
          `${processed.extracted_pages}/${processed.total_pages} pages · ${processed.total_chunks} chunks`
        );
        setActionNotice(
          `Processed “${processed.filename}”: ${processed.extracted_pages} extracted page(s), ${processed.total_chunks} chunk(s).`
        );
        await refreshDocuments();
      } catch (err) {
        setActionError(err.message || 'Document processing failed.');
        await refreshDocuments();
      } finally {
        setBusy(docId, false);
      }
    },
    [setDocuments, setBusy, logActivity, refreshDocuments]
  );

  const indexExistingDocument = useCallback(
    async (docId) => {
      setActionError('');
      setActionNotice('');
      setBusy(docId, true);
      setDocuments((prev) =>
        prev.map((doc) =>
          doc.id === docId ? { ...doc, status: 'indexing', progress: 78 } : doc
        )
      );
      try {
        const indexed = await indexDocumentApi(docId);
        setDocuments((prev) =>
          prev.map((doc) =>
            doc.id === docId
              ? {
                  ...doc,
                  status: indexed.indexing_status,
                  progress: 100,
                  indexedChunks: indexed.indexed_chunks,
                }
              : doc
          )
        );
        logActivity(
          'index',
          `Indexed ${indexed.filename}`,
          `${indexed.indexed_chunks} vector chunk(s) stored`
        );
        setActionNotice(
          `Indexed “${indexed.filename}” (${indexed.indexed_chunks} chunk(s) stored in vector store).`
        );
        await refreshDocuments();
      } catch (err) {
        setActionError(err.message || 'Document indexing failed.');
        await refreshDocuments();
      } finally {
        setBusy(docId, false);
      }
    },
    [setDocuments, setBusy, logActivity, refreshDocuments]
  );

  const deleteDocument = useCallback(
    async (docId) => {
      const target = documents.find((d) => d.id === docId);
      setActionError('');
      setActionNotice('');
      setBusy(docId, true);
      try {
        const result = await deleteDocumentApi(docId);
        setDocuments((prev) => prev.filter((doc) => doc.id !== docId));
        if (focusedDocumentId === docId) {
          setFocusedDocumentId(null);
        }
        logActivity(
          'delete',
          `Deleted ${result.filename || target?.name || 'document'}`,
          `${result.vectors_deleted} vector record(s) removed`
        );
        setActionNotice(
          `Deleted “${result.filename || target?.name || docId}” and ${result.vectors_deleted} vector record(s).`
        );
      } catch (err) {
        setActionError(err.message || 'Unable to delete document.');
      } finally {
        setBusy(docId, false);
      }
    },
    [documents, setDocuments, focusedDocumentId, setFocusedDocumentId, setBusy, logActivity]
  );

  return {
    documents,
    isLoadingDocs,
    docsError,
    actionError,
    actionNotice,
    setActionError,
    setActionNotice,
    busyDocumentIds,
    refreshDocuments,
    uploadFiles,
    processExistingDocument,
    indexExistingDocument,
    deleteDocument,
    formatFileSize,
  };
}
