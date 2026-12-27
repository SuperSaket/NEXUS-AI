import { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  AlertCircle,
  CheckCircle2,
  Database,
  FileText,
  Layers,
  MessageSquare,
  RefreshCw,
  Search,
  X,
} from 'lucide-react';
import MainLayout from '../layouts/MainLayout';
import UploadZone from '../components/UploadZone';
import DocumentCard from '../components/DocumentCard';
import ConfirmDialog from '../components/ConfirmDialog';
import PdfViewerModal from '../components/PdfViewerModal';
import { useDocuments } from '../hooks/useDocuments';
import { useChat } from '../hooks/useChat';

/**
 * Document Library connected live to FastAPI upload, process, index, list, and delete APIs.
 */
export default function Documents() {
  const navigate = useNavigate();
  const {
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
  } = useDocuments();
  const { createNewConversation } = useChat();

  const [query, setQuery] = useState('');
  const [previewDoc, setPreviewDoc] = useState(null);
  const [pdfViewerDoc, setPdfViewerDoc] = useState(null);
  const [pendingDeleteDoc, setPendingDeleteDoc] = useState(null);

  const filteredDocuments = useMemo(() => {
    const trimmed = query.trim().toLowerCase();
    if (!trimmed) return documents;
    return documents.filter((doc) => doc.name.toLowerCase().includes(trimmed));
  }, [documents, query]);

  const handleAskAboutDoc = (doc) => {
    const convId = createNewConversation(doc.id);
    setPreviewDoc(null);
    navigate(`/chat/${convId}`);
  };

  const confirmDelete = async () => {
    if (!pendingDeleteDoc) return;
    const docId = pendingDeleteDoc.id;
    setPendingDeleteDoc(null);
    await deleteDocument(docId);
    if (previewDoc?.id === docId) setPreviewDoc(null);
  };

  return (
    <MainLayout
      title="My Documents"
      headerActions={
        <button
          type="button"
          className="btn btn-subtle btn-sm"
          onClick={refreshDocuments}
          disabled={isLoadingDocs}
        >
          <RefreshCw size={14} />
          <span>Refresh</span>
        </button>
      }
    >
      <div className="page-container fade-up">
        <div className="page-hero">
          <div>
            <h2 className="page-title">Document Library</h2>
            <p className="page-subtitle">
              Upload PDFs to automatically extract text, split into chunks, and index
              vectors into the active vector store.
            </p>
          </div>
        </div>

        <UploadZone onFilesSelected={uploadFiles} />

        {(docsError || actionError) && (
          <div role="alert" className="alert-banner alert-danger" style={{ marginTop: 18 }}>
            <span className="alert-content">
              <AlertCircle size={16} style={{ flexShrink: 0 }} />
              {actionError || docsError}
            </span>
            <button
              type="button"
              className="btn btn-sm"
              style={{ color: 'inherit', padding: '4px 10px' }}
              onClick={() => {
                setActionError('');
                if (docsError) refreshDocuments();
              }}
            >
              {docsError ? 'Retry' : 'Dismiss'}
            </button>
          </div>
        )}

        {actionNotice && (
          <div role="status" className="alert-banner alert-success" style={{ marginTop: 18 }}>
            <span className="alert-content">
              <CheckCircle2 size={16} style={{ flexShrink: 0 }} />
              {actionNotice}
            </span>
            <button
              type="button"
              className="icon-btn"
              onClick={() => setActionNotice('')}
              aria-label="Dismiss message"
              style={{ width: 26, height: 26, color: 'inherit' }}
            >
              <X size={14} />
            </button>
          </div>
        )}

        <div className="docs-toolbar">
          <div className="docs-count">
            {isLoadingDocs
              ? 'Loading documents…'
              : `${filteredDocuments.length} document${
                  filteredDocuments.length === 1 ? '' : 's'
                }${query ? ' matching filter' : ' in library'}`}
          </div>

          <div className="docs-search">
            <Search size={15} style={{ color: 'var(--text-tertiary)' }} />
            <input
              type="text"
              placeholder="Search documents…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              aria-label="Search documents"
            />
          </div>
        </div>

        {isLoadingDocs && documents.length === 0 ? (
          <div className="docs-empty">
            <p>Connecting to FastAPI backend and loading documents…</p>
          </div>
        ) : filteredDocuments.length === 0 ? (
          <div className="docs-empty">
            <p>
              {query
                ? `No documents matched “${query}”.`
                : 'Your library is empty. Drop a PDF file above to upload and index it.'}
            </p>
          </div>
        ) : (
          <div className="docs-grid">
            {filteredDocuments.map((doc) => (
              <DocumentCard
                key={doc.id}
                document={doc}
                isBusy={busyDocumentIds.includes(doc.id)}
                onPreview={(selected) => setPreviewDoc(selected)}
                onAsk={handleAskAboutDoc}
                onProcess={processExistingDocument}
                onIndex={indexExistingDocument}
                onDelete={(docId) => {
                  const target = documents.find((d) => d.id === docId) || null;
                  setPendingDeleteDoc(target);
                }}
              />
            ))}
          </div>
        )}
      </div>

      {/* Document Details Modal */}
      {previewDoc && (
        <div
          className="modal-backdrop"
          onClick={() => setPreviewDoc(null)}
          role="dialog"
          aria-modal="true"
          aria-label={`Details for ${previewDoc.name}`}
        >
          <div className="modal-panel" onClick={(e) => e.stopPropagation()}>
            <div className="preview-modal-header">
              <div>
                <h3 className="preview-modal-title">{previewDoc.name}</h3>
                <p className="preview-modal-meta">
                  {formatFileSize(previewDoc.sizeBytes)}
                  {previewDoc.pages > 0 ? ` · ${previewDoc.pages} pages` : ''} · Status:{' '}
                  {previewDoc.status}
                </p>
              </div>
              <button
                type="button"
                className="icon-btn"
                onClick={() => setPreviewDoc(null)}
                aria-label="Close document details"
              >
                <X size={18} />
              </button>
            </div>

            <div className="preview-sheet">
              <div className="preview-sheet-label">Backend Record</div>
              <ul className="preview-outline-list">
                <li>
                  <strong>Document ID:</strong>{' '}
                  <code style={{ fontSize: 12 }}>{previewDoc.id}</code>
                </li>
                <li>
                  <strong>Status:</strong> {previewDoc.status}
                </li>
                <li>
                  <strong>Uploaded:</strong>{' '}
                  {previewDoc.uploadedAt
                    ? new Date(previewDoc.uploadedAt).toLocaleString()
                    : '—'}
                </li>
                {previewDoc.processingInfo && (
                  <>
                    <li>
                      <strong>Extracted Pages:</strong>{' '}
                      {previewDoc.processingInfo.extracted_pages} /{' '}
                      {previewDoc.processingInfo.total_pages}
                    </li>
                    <li>
                      <strong>Total Chunks:</strong>{' '}
                      {previewDoc.processingInfo.total_chunks}
                    </li>
                  </>
                )}
              </ul>
            </div>

            <div className="preview-sheet">
              <div className="preview-sheet-label">RAG Readiness</div>
              <p className="preview-sheet-text">
                {previewDoc.status === 'indexed'
                  ? 'This PDF is embedded and stored in the vector store. You can ask grounded questions filtered strictly to this document.'
                  : previewDoc.status === 'processed'
                  ? 'Text extraction and chunking are complete. Click Index to store vector embeddings for semantic search.'
                  : previewDoc.status === 'uploaded'
                  ? 'File is saved on the FastAPI backend. Click Process to extract text and chunk it, then Index to enable search.'
                  : 'No selectable text was found in this PDF (it may contain blank pages or scanned images).'}
              </p>
            </div>

            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10, flexWrap: 'wrap' }}>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => setPreviewDoc(null)}
              >
                Close
              </button>
              <button
                type="button"
                className="btn btn-subtle"
                onClick={() => {
                  const target = previewDoc;
                  setPreviewDoc(null);
                  setPdfViewerDoc(target);
                }}
              >
                <FileText size={15} />
                <span>Preview PDF</span>
              </button>
              {previewDoc.status === 'uploaded' && (
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={async () => {
                    const id = previewDoc.id;
                    setPreviewDoc(null);
                    await processExistingDocument(id);
                  }}
                >
                  <Layers size={15} />
                  <span>Process PDF</span>
                </button>
              )}
              {previewDoc.status === 'processed' && (
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={async () => {
                    const id = previewDoc.id;
                    setPreviewDoc(null);
                    await indexExistingDocument(id);
                  }}
                >
                  <Database size={15} />
                  <span>Index Vectors</span>
                </button>
              )}
              {previewDoc.status === 'indexed' && (
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => handleAskAboutDoc(previewDoc)}
                >
                  <MessageSquare size={15} />
                  <span>Ask about this document</span>
                </button>
              )}
            </div>
          </div>
        </div>
      )}

      <PdfViewerModal
        open={Boolean(pdfViewerDoc)}
        documentId={pdfViewerDoc?.id}
        filename={pdfViewerDoc?.name || 'Document.pdf'}
        initialPage={1}
        totalPages={pdfViewerDoc?.pages || null}
        onClose={() => setPdfViewerDoc(null)}
      />

      <ConfirmDialog
        open={Boolean(pendingDeleteDoc)}
        title="Delete Document?"
        description={
          pendingDeleteDoc
            ? `This will permanently delete “${pendingDeleteDoc.name}” from the backend and remove its associated vectors from the vector store.`
            : ''
        }
        confirmLabel="Delete Permanently"
        onConfirm={confirmDelete}
        onCancel={() => setPendingDeleteDoc(null)}
      />
    </MainLayout>
  );
}
