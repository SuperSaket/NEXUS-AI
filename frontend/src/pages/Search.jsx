import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  AlertCircle,
  ExternalLink,
  FileText,
  MessageSquare,
  Search as SearchIcon,
  X,
} from 'lucide-react';
import MainLayout from '../layouts/MainLayout';
import PdfViewerModal from '../components/PdfViewerModal';
import { useAppContext } from '../context/AppContext';
import { useChat } from '../hooks/useChat';
import { getEvaluationStats, searchDocuments } from '../services/api';

/**
 * Direct Semantic Search page powered by existing POST /api/search.
 * Lets users inspect raw vector retrieval rankings, distances,
 * similarity scores, and jump directly to matching PDF pages.
 */
export default function Search() {
  const navigate = useNavigate();
  const { documents } = useAppContext();
  const { createNewConversation } = useChat();

  const indexedDocs = documents.filter((doc) => doc.status === 'indexed');

  const [query, setQuery] = useState('');
  const [documentFilter, setDocumentFilter] = useState('');
  const [topK, setTopK] = useState(5);
  const [isSearching, setIsSearching] = useState(false);
  const [error, setError] = useState('');
  const [response, setResponse] = useState(null);
  const [viewerHit, setViewerHit] = useState(null);
  const [minRelevanceScore, setMinRelevanceScore] = useState(null);

  useEffect(() => {
    let active = true;
    getEvaluationStats()
      .then((stats) => {
        if (active && typeof stats?.min_relevance_score === 'number') {
          setMinRelevanceScore(stats.min_relevance_score);
        }
      })
      .catch(() => {
        // Leave null so badges fall back gracefully to neutral styling
      });
    return () => {
      active = false;
    };
  }, []);

  const handleSearch = async (event) => {
    event.preventDefault();
    const cleaned = query.trim();
    if (!cleaned || isSearching) return;

    setIsSearching(true);
    setError('');
    try {
      const data = await searchDocuments({
        question: cleaned,
        documentId: documentFilter || null,
        topK: Number(topK) || 5,
      });
      setResponse(data);
    } catch (err) {
      setError(err.message || 'Semantic search request failed.');
      setResponse(null);
    } finally {
      setIsSearching(false);
    }
  };

  const handleAskInChat = (docId) => {
    const convId = createNewConversation(docId);
    navigate(`/chat/${convId}`);
  };

  return (
    <MainLayout title="Semantic Search">
      <div className="page-container fade-up">
        <div className="page-hero">
          <div>
            <h2 className="page-title">Semantic Search</h2>
            <p className="page-subtitle">
              Search indexed PDF chunks by semantic meaning using the active embedding
              model and vector store.
            </p>
          </div>
        </div>

        <form className="search-panel" onSubmit={handleSearch}>
          <div className="search-input-row">
            <SearchIcon size={17} style={{ color: 'var(--text-tertiary)', flexShrink: 0 }} />
            <input
              type="text"
              className="search-main-input"
              placeholder="Search by meaning across your indexed PDFs (e.g., twisted pair cable, β0 intercept)…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              aria-label="Semantic search query"
            />
            {query && (
              <button
                type="button"
                className="icon-btn"
                onClick={() => {
                  setQuery('');
                  setResponse(null);
                  setError('');
                }}
                aria-label="Clear search query"
              >
                <X size={16} />
              </button>
            )}
            <button
              type="submit"
              className="btn btn-primary btn-sm"
              disabled={isSearching || !query.trim()}
            >
              {isSearching ? 'Searching…' : 'Search'}
            </button>
          </div>

          <div className="search-controls-row">
            <label className="search-control-group">
              <span>Document:</span>
              <select
                value={documentFilter}
                onChange={(e) => setDocumentFilter(e.target.value)}
                className="search-select"
                aria-label="Filter search by document"
              >
                <option value="">All indexed PDFs ({indexedDocs.length})</option>
                {indexedDocs.map((doc) => (
                  <option key={doc.id} value={doc.id}>
                    {doc.name}
                  </option>
                ))}
              </select>
            </label>

            <label className="search-control-group">
              <span>Top K:</span>
              <select
                value={topK}
                onChange={(e) => setTopK(Number(e.target.value))}
                className="search-select"
                aria-label="Number of results to retrieve"
              >
                <option value={3}>3</option>
                <option value={5}>5</option>
                <option value={8}>8</option>
                <option value={10}>10</option>
              </select>
            </label>
          </div>
        </form>

        {error && (
          <div role="alert" className="alert-banner alert-danger" style={{ marginTop: 18 }}>
            <span className="alert-content">
              <AlertCircle size={16} style={{ flexShrink: 0 }} />
              {error}
            </span>
          </div>
        )}

        <div className="search-results-section">
          {!response && !isSearching && !error && (
            <div className="docs-empty">
              <p>
                {indexedDocs.length === 0
                  ? 'No indexed documents yet. Upload and index a PDF in My Documents first.'
                  : 'Enter a phrase or question above to retrieve the closest matching document chunks.'}
              </p>
            </div>
          )}

          {isSearching && (
            <div className="docs-empty">
              <p>Generating query embedding and searching the vector store…</p>
            </div>
          )}

          {response && !isSearching && response.results.length === 0 && (
            <div className="docs-empty">
              <p>No matching chunks found for “{response.question}”.</p>
            </div>
          )}

          {response && !isSearching && response.results.length > 0 && (
            <>
              <div className="docs-toolbar" style={{ marginTop: 0 }}>
                <div className="docs-count">
                  Showing {response.total_results} result
                  {response.total_results === 1 ? '' : 's'} for “{response.question}”
                </div>
              </div>

              <div className="search-results-list">
                {response.results.map((hit, index) => (
                  <article key={hit.chunk_id} className="search-result-card fade-up">
                    <div className="search-result-top">
                      <div className="search-result-title-group">
                        <span className="search-rank-badge">#{index + 1}</span>
                        <FileText size={15} style={{ color: 'var(--accent)', flexShrink: 0 }} />
                        <span className="search-result-filename">{hit.filename}</span>
                        <span className="pill pill-neutral">p. {hit.page_number}</span>
                      </div>

                      <div className="search-score-group">
                        <span
                          className={`pill ${
                            minRelevanceScore != null && hit.score >= minRelevanceScore
                              ? 'pill-success'
                              : 'pill-neutral'
                          }`}
                        >
                          {Math.round(hit.score * 100)}% similarity
                        </span>
                      </div>
                    </div>

                    <p className="search-result-text">{hit.text}</p>

                    <div className="search-result-footer">
                      <span className="search-result-meta">
                        score: {hit.score.toFixed(4)} · distance: {hit.distance.toFixed(4)} ·{' '}
                        {hit.word_count} words
                      </span>

                      <div className="doc-card-actions-left">
                        <button
                          type="button"
                          className="btn btn-subtle btn-sm"
                          onClick={() => setViewerHit(hit)}
                        >
                          <ExternalLink size={13} />
                          <span>View p. {hit.page_number}</span>
                        </button>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          onClick={() => handleAskInChat(hit.document_id)}
                        >
                          <MessageSquare size={13} />
                          <span>Ask</span>
                        </button>
                      </div>
                    </div>
                  </article>
                ))}
              </div>
            </>
          )}
        </div>
      </div>

      <PdfViewerModal
        open={Boolean(viewerHit)}
        documentId={viewerHit?.document_id}
        filename={viewerHit?.filename || 'Document.pdf'}
        initialPage={viewerHit?.page_number || 1}
        totalPages={
          documents.find((d) => d.id === viewerHit?.document_id)?.pages || null
        }
        excerpt={viewerHit?.text ? viewerHit.text.slice(0, 260) : ''}
        onClose={() => setViewerHit(null)}
      />
    </MainLayout>
  );
}
