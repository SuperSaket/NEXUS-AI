import { useRef, useState } from 'react';
import { UploadCloud } from 'lucide-react';

/**
 * Drag-and-drop and click-to-browse PDF upload zone.
 */
export default function UploadZone({ onFilesSelected, disabled = false }) {
  const inputRef = useRef(null);
  const [isDragging, setIsDragging] = useState(false);
  const [error, setError] = useState('');

  const handleFiles = async (fileList) => {
    if (!fileList || fileList.length === 0 || disabled) return;
    const result = await onFilesSelected(fileList);
    if (result?.rejected?.length) {
      setError(`Skipped: ${result.rejected.join(', ')}`);
    } else {
      setError('');
    }
  };

  const handleDrop = (event) => {
    event.preventDefault();
    setIsDragging(false);
    handleFiles(event.dataTransfer.files);
  };

  const handleDragOver = (event) => {
    event.preventDefault();
    if (!disabled && !isDragging) setIsDragging(true);
  };

  const handleDragLeave = () => {
    setIsDragging(false);
  };

  return (
    <div
      className={`upload-zone ${isDragging ? 'dragging' : ''}`}
      onDrop={handleDrop}
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onClick={() => !disabled && inputRef.current?.click()}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => {
        if ((e.key === 'Enter' || e.key === ' ') && !disabled) {
          e.preventDefault();
          inputRef.current?.click();
        }
      }}
      aria-label="Upload PDF documents"
    >
      <input
        ref={inputRef}
        type="file"
        accept=".pdf,application/pdf"
        multiple
        hidden
        onChange={(e) => {
          handleFiles(e.target.files);
          e.target.value = '';
        }}
      />

      <div className="upload-icon-circle">
        <UploadCloud size={22} strokeWidth={1.8} />
      </div>

      <h3 className="upload-title">Drop your PDF files here</h3>
      <p className="upload-subtitle">
        Or browse from your computer. Files are uploaded, chunked, and indexed into ChromaDB.
      </p>

      <button
        type="button"
        className="btn btn-primary btn-sm"
        disabled={disabled}
        onClick={(e) => {
          e.stopPropagation();
          inputRef.current?.click();
        }}
      >
        Select PDF Files
      </button>

      {error && <p className="upload-error">{error}</p>}
    </div>
  );
}
