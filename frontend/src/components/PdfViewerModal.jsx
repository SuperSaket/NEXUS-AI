import { useEffect, useState } from 'react';
import { ChevronLeft, ChevronRight, ExternalLink, FileText, X } from 'lucide-react';
import { getDocumentFileUrl } from '../services/api';

/**
 * In-app PDF preview modal with direct page navigation and optional
 * citation excerpt header. Uses the backend's safe inline PDF endpoint.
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

  useEffect(() => {
    if (open) {
      const next = Math.max(1, Number(initialPage) || 1);
      setPage(next);
      setPageInput(String(next));
    }
  }, [open, documentId, initialPage]);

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
  const pdfUrl = getDocumentFileUrl(documentId, page);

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
          <iframe
            key={`${documentId}-p${page}`}
            src={pdfUrl}
            title={`${filename} — Page ${page}`}
            className="pdf-frame"
          />
        </div>
      </div>
    </div>
  );
}
