import { useRef, useState } from 'react';
import { ArrowUp, FileText, Loader2, Paperclip, X } from 'lucide-react';

/**
 * Auto-growing conversational message composer with direct PDF upload
 * (click paperclip or drag-and-drop a PDF onto the composer bar).
 */
export default function ChatInput({
  onSend,
  onAttachFiles = null,
  disabled = false,
  isUploading = false,
  selectedDocuments = [],
  onClearFocus = null,
}) {
  const [value, setValue] = useState('');
  const [isDragging, setIsDragging] = useState(false);
  const [attachError, setAttachError] = useState('');
  const textareaRef = useRef(null);
  const fileInputRef = useRef(null);

  const adjustHeight = () => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 140)}px`;
  };

  const handleSubmit = (event) => {
    if (event) event.preventDefault();
    const trimmed = value.trim();
    if (!trimmed || disabled || isUploading) return;
    onSend(trimmed);
    setValue('');
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
    }
  };

  const handleKeyDown = (event) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      handleSubmit();
    }
  };

  const handleSelectedFiles = async (fileList) => {
    if (!onAttachFiles || !fileList || fileList.length === 0 || isUploading) return;
    setAttachError('');
    const result = await onAttachFiles(fileList);
    if (result?.rejected?.length) {
      setAttachError(`Skipped: ${result.rejected.join(', ')}`);
    }
  };

  const handleDrop = (event) => {
    event.preventDefault();
    setIsDragging(false);
    handleSelectedFiles(event.dataTransfer.files);
  };

  const handleDragOver = (event) => {
    event.preventDefault();
    if (onAttachFiles && !isUploading && !isDragging) {
      setIsDragging(true);
    }
  };

  const handleDragLeave = () => {
    setIsDragging(false);
  };

  return (
    <div className="chat-composer-wrap">
      <div className="chat-composer-inner">
        {selectedDocuments.length > 0 && (
          <div className="chat-focus-indicator">
            <FileText size={12} />
            <span>
              {selectedDocuments.length === 1
                ? `Filtering to ${selectedDocuments[0].name}`
                : `Filtering to ${selectedDocuments.length} PDFs: ${selectedDocuments
                    .map((d) => d.name)
                    .join(', ')}`}
            </span>
            {onClearFocus && (
              <button
                type="button"
                className="chat-focus-clear"
                onClick={onClearFocus}
                aria-label="Clear selected documents"
              >
                <X size={12} />
              </button>
            )}
          </div>
        )}

        {isUploading && (
          <div className="chat-upload-status" role="status" aria-live="polite">
            <Loader2 size={13} className="chat-spin-icon" />
            <span>Uploading, extracting & indexing PDF into the vector store…</span>
          </div>
        )}

        {attachError && (
          <p className="upload-error" style={{ marginTop: 0, marginBottom: 8 }}>
            {attachError}
          </p>
        )}

        <form
          className={`chat-input-box ${isDragging ? 'dragging' : ''}`}
          onSubmit={handleSubmit}
          onDrop={handleDrop}
          onDragOver={handleDragOver}
          onDragLeave={handleDragLeave}
        >
          {onAttachFiles && (
            <>
              <input
                ref={fileInputRef}
                type="file"
                accept=".pdf,application/pdf"
                multiple
                hidden
                onChange={(e) => {
                  handleSelectedFiles(e.target.files);
                  e.target.value = '';
                }}
              />
              <button
                type="button"
                className="chat-attach-btn"
                onClick={() => fileInputRef.current?.click()}
                disabled={disabled || isUploading}
                aria-label="Upload PDF document"
                title="Attach PDF (uploads, chunks & indexes automatically)"
              >
                {isUploading ? (
                  <Loader2 size={16} className="chat-spin-icon" />
                ) : (
                  <Paperclip size={16} />
                )}
              </button>
            </>
          )}

          <textarea
            ref={textareaRef}
            className="chat-textarea"
            rows={1}
            placeholder={
              isDragging
                ? 'Drop PDF to upload & index…'
                : 'Ask a question or attach a PDF…'
            }
            value={value}
            onChange={(e) => {
              setValue(e.target.value);
              adjustHeight();
            }}
            onKeyDown={handleKeyDown}
            disabled={disabled || isUploading}
            aria-label="Chat message input"
          />

          <button
            type="submit"
            className="chat-send-btn"
            disabled={disabled || isUploading || !value.trim()}
            aria-label="Send message"
          >
            <ArrowUp size={17} strokeWidth={2.2} />
          </button>
        </form>

        <p className="chat-composer-hint">
          Attach or drop a PDF anytime. Answers are grounded strictly in your indexed documents.
        </p>
      </div>
    </div>
  );
}
