import { X } from 'lucide-react';

/**
 * Reusable Apple-style confirmation modal for destructive actions.
 */
export default function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel = 'Delete',
  cancelLabel = 'Cancel',
  danger = true,
  onConfirm,
  onCancel,
}) {
  if (!open) return null;

  return (
    <div
      className="modal-backdrop"
      onClick={onCancel}
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="confirm-dialog-title"
      aria-describedby="confirm-dialog-desc"
    >
      <div
        className="modal-panel"
        style={{ maxWidth: 440 }}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="preview-modal-header" style={{ marginBottom: 14 }}>
          <h3 id="confirm-dialog-title" className="preview-modal-title">
            {title}
          </h3>
          <button
            type="button"
            className="icon-btn"
            onClick={onCancel}
            aria-label="Close confirmation dialog"
          >
            <X size={18} />
          </button>
        </div>

        <p
          id="confirm-dialog-desc"
          style={{
            fontSize: 14,
            lineHeight: 1.6,
            color: 'var(--text-secondary)',
            marginBottom: 24,
          }}
        >
          {description}
        </p>

        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
          <button type="button" className="btn btn-secondary btn-sm" onClick={onCancel}>
            {cancelLabel}
          </button>
          <button
            type="button"
            className={`btn btn-sm ${danger ? 'btn-danger' : 'btn-primary'}`}
            onClick={onConfirm}
          >
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
