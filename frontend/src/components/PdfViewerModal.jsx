import { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  FileText,
  Loader2,
  RefreshCw,
  X,
} from 'lucide-react';
import { getDocumentSignedUrl, withPdfPageFragment } from '../services/api';

/**
 * In-app PDF preview modal with direct page navigation and optional
 * citation excerpt header. Fetches a short-lived signed URL via `?format=json`
 * in Supabase mode (falling back cleanly to inline URL in local mode) so
 * `#page=N` fragments are preserved across browsers.
 */
export default function PdfViewerModal({
  open,
  documentId,
  filename = 'Document.pdf',
  initialPage = 1,
  totalPages = null,
  excerpt = '',
  onClose,
}) {
  const [page, setPage] = useState(Math.max(1, Number(initialPage) || 1));
  const [pageInput, setPageInput] = useState(String(Math.max(1, Number(initialPage) || 1)));
  const [baseUrl, setBaseUrl] = useState('');
  const [loadingUrl, setLoadingUrl] = useState(false);
  const [urlError, setUrlError] = useState('');

  const fetchPreviewUrl = useCallback(async (docId, signal) => {
    setLoadingUrl(true);
    setUrlError('');
    setBaseUrl('');
    try {
      const info = await getDocumentSignedUrl(docId, { signal });
      if (!signal?.aborted) {
        setBaseUrl(info.url);
      }
    } catch (err) {
      if (err?.name !== 'AbortError' && !signal?.aborted) {
        setUrlError(err.message || 'Unable to load PDF preview URL.');
      }
    } finally {
      if (!signal?.aborted) {
        setLoadingUrl(false);
      }
    }
  }, []);

  useEffect(() => {
    if (!open || !documentId) return undefined;
    const next = Math.max(1, Number(initialPage) || 1);
    setPage(next);
    setPageInput(String(next));

    const controller = new AbortController();
    fetchPreviewUrl(documentId, controller.signal);
    return () => controller.abort();
  }, [open, documentId, initialPage, fetchPreviewUrl]);

  useEffect(() => {
    if (!open) return undefined;
    const handleKey = (event) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', handleKey);
    return () => window.removeEventListener('keydown', handleKey);
  }, [open, onClose]);

  if (!open || !documentId) return null;

  const maxPage = totalPages && totalPages > 0 ? totalPages : null;
  const pdfUrl = baseUrl ? withPdfPageFragment(baseUrl, page) : '';

  const goToPage = (target) => {
    const parsed = Math.max(1, Number(target) || 1);
    const clamped = maxPage ? Math.min(parsed, maxPage) : parsed;
    setPage(clamped);
    setPageInput(String(clamped));
  };

  const handlePageSubmit = (event) => {
    event.preventDefault();
    goToPage(pageInput);
  };

  return (
    <div
      className="modal-backdrop"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label={`PDF viewer for ${filename}`}
    >
      <div className="pdf-modal-panel" onClick={(e) => e.stopPropagation()}>
        <div className="pdf-modal-header">
          <div className="pdf-modal-title-group">
            <FileText size={17} style={{ color: 'var(--accent)', flexShrink: 0 }} />
            <div style={{ minWidth: 0 }}>
              <h3 className="pdf-modal-title" title={filename}>
                {filename}
              </h3>
              <span className="pdf-modal-subtitle">
                Page {page}
                {maxPage ? ` of ${maxPage}` : ''}
              </span>
            </div>
          </div>

          <div className="pdf-modal-controls">
            <button
              type="button"
              className="icon-btn"
              onClick={() => goToPage(page - 1)}
              disabled={page <= 1}
              aria-label="Previous page"
              title="Previous page"
            >
              <ChevronLeft size={17} />
            </button>

            <form onSubmit={handlePageSubmit} className="pdf-page-form">
              <input
                type="number"
                min={1}
                max={maxPage || undefined}
                value={pageInput}
                onChange={(e) => setPageInput(e.target.value)}
                onBlur={() => goToPage(pageInput)}
                className="pdf-page-input"
                aria-label="Jump to page number"
              />
              {maxPage && <span className="pdf-page-total">/ {maxPage}</span>}
            </form>

            <button
              type="button"
              className="icon-btn"
              onClick={() => goToPage(page + 1)}
              disabled={Boolean(maxPage && page >= maxPage)}
              aria-label="Next page"
              title="Next page"
            >
              <ChevronRight size={17} />
            </button>

            {pdfUrl ? (
              <a
                href={pdfUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="icon-btn"
                aria-label="Open PDF in new tab"
                title="Open in new tab"
              >
                <ExternalLink size={16} />
              </a>
            ) : (
              <button
                type="button"
                className="icon-btn"
                disabled
                aria-label="Open PDF in new tab"
                title="Preview loading"
              >
                <ExternalLink size={16} />
              </button>
            )}

            <button
              type="button"
              className="icon-btn"
              onClick={onClose}
              aria-label="Close PDF viewer"
              title="Close"
            >
              <X size={18} />
            </button>
          </div>
        </div>

        {excerpt && (
          <div className="pdf-excerpt-strip">
            <span className="pdf-excerpt-label">Cited Excerpt (p. {initialPage}):</span>{' '}
            <span className="pdf-excerpt-text">“{excerpt}”</span>
          </div>
        )}

        <div className="pdf-frame-wrap">
          {loadingUrl ? (
            <div className="docs-empty" style={{ margin: 'auto' }}>
              <p style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                <Loader2 size={16} className="chat-spin-icon" />
                Loading secure PDF preview…
              </p>
            </div>
          ) : urlError ? (
            <div className="docs-empty" style={{ margin: 'auto' }}>
              <p
                role="alert"
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 8,
                  color: 'var(--danger)',
                  marginBottom: 12,
                }}
              >
                <AlertCircle size={16} />
                {urlError}
              </p>
              <div>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => fetchPreviewUrl(documentId)}
                >
                  <RefreshCw size={14} />
                  <span>Retry Preview</span>
                </button>
              </div>
            </div>
          ) : pdfUrl ? (
            <iframe
              key={`${documentId}-p${page}-${baseUrl}`}
              src={pdfUrl}
              title={`${filename} — Page ${page}`}
              className="pdf-frame"
            />
          ) : null}
        </div>
      </div>
    </div>
  );
}
