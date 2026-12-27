import { Database, Eye, FileText, Layers, MessageSquare, Trash2 } from 'lucide-react';
import { formatFileSize } from '../hooks/useDocuments';

function formatShortDate(iso) {
  if (!iso) return '';
  try {
    return new Date(iso).toLocaleDateString([], {
      month: 'short',
      day: 'numeric',
    });
  } catch {
    return '';
  }
}

function getStatusMeta(status) {
  const normalized = (status || 'uploaded').toLowerCase();
  switch (normalized) {
    case 'indexed':
      return { label: 'Indexed', cls: 'pill-success', busy: false };
    case 'uploading':
      return { label: 'Uploading', cls: 'pill-warning', busy: true };
    case 'processing':
      return { label: 'Processing', cls: 'pill-warning', busy: true };
    case 'indexing':
      return { label: 'Indexing', cls: 'pill-warning', busy: true };
    case 'processed':
      return { label: 'Processed', cls: 'pill-demo', busy: false };
    case 'processed_empty':
    case 'indexed_empty':
      return { label: 'No Text', cls: 'pill-neutral', busy: false };
    case 'error':
    case 'index_error':
      return { label: 'Error', cls: 'pill-warning', busy: false };
    default:
      return { label: 'Uploaded', cls: 'pill-neutral', busy: false };
  }
}

/**
 * Reusable card representing a real PDF stored in the FastAPI backend.
 */
export default function DocumentCard({
  document: doc,
  isBusy = false,
  onPreview,
  onAsk,
  onProcess,
  onIndex,
  onDelete,
}) {
  const meta = getStatusMeta(doc.status);
  const working = isBusy || meta.busy;
  const normalized = (doc.status || 'uploaded').toLowerCase();

  return (
    <article className="doc-card fade-up">
      <div className="doc-card-top">
        <div className="doc-file-icon">
          <FileText size={18} strokeWidth={1.8} />
        </div>
        <span className={`pill ${meta.cls}`}>{meta.label}</span>
      </div>

      <div>
        <h3 className="doc-card-title">{doc.name}</h3>
        <div className="doc-card-meta">
          <span>{formatFileSize(doc.sizeBytes)}</span>
          {doc.pages > 0 && (
            <>
              <span>·</span>
              <span>{doc.pages} pages</span>
            </>
          )}
          {doc.uploadedAt && (
            <>
              <span>·</span>
              <span>{formatShortDate(doc.uploadedAt)}</span>
            </>
          )}
        </div>
      </div>

      {working && (
        <div className="doc-progress-wrap">
          <div className="doc-progress-track">
            <div
              className="doc-progress-bar"
              style={{ width: `${doc.progress || 55}%` }}
            />
          </div>
          <span className="doc-progress-label">
            {normalized === 'uploading'
              ? 'Uploading PDF to FastAPI…'
              : normalized === 'processing'
              ? 'Extracting text & chunking…'
              : 'Generating embeddings & indexing…'}
          </span>
        </div>
      )}

      <div className="doc-card-actions">
        <div className="doc-card-actions-left">
          <button
            type="button"
            className="btn btn-subtle btn-sm"
            onClick={() => onPreview(doc)}
            disabled={working}
          >
            <Eye size={14} />
            <span>Details</span>
          </button>

          {normalized === 'indexed' && (
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => onAsk(doc)}
              disabled={working}
            >
              <MessageSquare size={14} />
              <span>Ask</span>
            </button>
          )}

          {normalized === 'processed' && onIndex && (
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => onIndex(doc.id)}
              disabled={working}
            >
              <Database size={14} />
              <span>Index</span>
            </button>
          )}

          {normalized === 'uploaded' && onProcess && (
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => onProcess(doc.id)}
              disabled={working}
            >
              <Layers size={14} />
              <span>Process</span>
            </button>
          )}
        </div>

        <button
          type="button"
          className="btn-danger-ghost"
          onClick={() => onDelete(doc.id)}
          disabled={working}
          aria-label={`Delete ${doc.name}`}
          title="Delete document and vectors"
        >
          <Trash2 size={15} />
        </button>
      </div>
    </article>
  );
}
