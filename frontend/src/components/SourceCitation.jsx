import { useState } from 'react';
import { ChevronDown, ChevronUp, ExternalLink, FileText } from 'lucide-react';

/**
 * Expandable citation card displaying real ChromaDB retrieval metadata:
 * filename, page number, relevance score, excerpt, and direct PDF page jump.
 */
export default function SourceCitation({ source, onOpenSource = null }) {
  const [expanded, setExpanded] = useState(false);
  const hasScore = typeof source.relevance === 'number';
  const relevanceLabel = hasScore
    ? `${Math.round(source.relevance * 100)}% relevance`
    : 'Verified source';

  return (
    <div className="citation-card">
      <button
        type="button"
        className="citation-toggle-btn"
        onClick={() => setExpanded((prev) => !prev)}
        aria-expanded={expanded}
      >
        <div className="citation-header">
          <div className="citation-title-row">
            <FileText size={14} style={{ color: 'var(--accent)', flexShrink: 0 }} />
            <span className="citation-name" title={source.documentName}>
              {source.documentName}
            </span>
          </div>
          <span className="citation-page">p. {source.page}</span>
        </div>

        <div className="citation-meta">
          <span>{relevanceLabel}</span>
          {expanded ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
        </div>
      </button>

      {expanded && (
        <div className="citation-excerpt">
          <p>{source.excerpt ? `“${source.excerpt}”` : 'No excerpt text provided.'}</p>
          {onOpenSource && source.documentId && (
            <button
              type="button"
              className="citation-open-btn"
              onClick={() => onOpenSource(source)}
            >
              <ExternalLink size={12} />
              <span>View PDF at page {source.page}</span>
            </button>
          )}
        </div>
      )}
    </div>
  );
}
