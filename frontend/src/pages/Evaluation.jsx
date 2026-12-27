import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  AlertCircle,
  CheckCircle2,
  ExternalLink,
  Play,
  Plus,
  RefreshCw,
  Trash2,
  XCircle,
} from 'lucide-react';
import MainLayout from '../layouts/MainLayout';
import PdfViewerModal from '../components/PdfViewerModal';
import { formatFileSize } from '../hooks/useDocuments';
import { getEvaluationStats, runRetrievalEvaluation } from '../services/api';

function buildInitialCases(perDocument = []) {
  const indexed = perDocument.filter((doc) => doc.vector_count > 0);
  const cases = [];

  if (indexed.some((d) => d.filename.toLowerCase() === 'assignment.pdf')) {
    cases.push(
      {
        id: 'case-overleaf',
        question: 'Where is the Overleaf project URL located?',
        expected_filename: 'ASSIGNMENT.pdf',
        expected_page: 12,
        should_find: true,
      },
      {
        id: 'case-beta0',
        question: 'What does beta zero represent in the regression equation?',
        expected_filename: 'ASSIGNMENT.pdf',
        expected_page: 8,
        should_find: true,
      }
    );
  }

  if (indexed.some((d) => d.filename.toLowerCase() === 'cn2.2.pdf')) {
    cases.push({
      id: 'case-twisted',
      question: 'What is a twisted pair cable in guided transmission media?',
      expected_filename: 'cn2.2.pdf',
      expected_page: 2,
      should_find: true,
    });
  }

  // Always include one unsupported negative test case
  cases.push({
    id: 'case-fifa',
    question: 'Who won the FIFA World Cup in 2022?',
    expected_filename: '',
    expected_page: '',
    should_find: false,
  });

  return cases;
}

/**
 * Live RAG Evaluation Dashboard reporting genuine vector store metrics,
 * storage sizes, and real retrieval latency/accuracy benchmarks.
 * Zero sample or hardcoded metrics are shown.
 */
export default function Evaluation() {
  const [stats, setStats] = useState(null);
  const [loadingStats, setLoadingStats] = useState(true);
  const [statsError, setStatsError] = useState('');

  const [cases, setCases] = useState([]);
  const [casesInitialized, setCasesInitialized] = useState(false);

  const [newQuestion, setNewQuestion] = useState('');
  const [newExpectedFile, setNewExpectedFile] = useState('');
  const [newExpectedPage, setNewExpectedPage] = useState('');
  const [newShouldFind, setNewShouldFind] = useState(true);

  const [runningEval, setRunningEval] = useState(false);
  const [evalError, setEvalError] = useState('');
  const [evalResult, setEvalResult] = useState(null);
  const [viewerTarget, setViewerTarget] = useState(null);

  const loadStats = useCallback(async () => {
    setLoadingStats(true);
    setStatsError('');
    try {
      const data = await getEvaluationStats();
      setStats(data);
      if (!casesInitialized) {
        setCases(buildInitialCases(data.per_document || []));
        setCasesInitialized(true);
      }
    } catch (err) {
      setStatsError(err.message || 'Unable to load evaluation statistics.');
    } finally {
      setLoadingStats(false);
    }
  }, [casesInitialized]);

  useEffect(() => {
    loadStats();
  }, [loadStats]);

  const handleAddCase = (event) => {
    event.preventDefault();
    const cleaned = newQuestion.trim();
    if (!cleaned) return;
    setCases((prev) => [
      ...prev,
      {
        id: `case-${Date.now()}`,
        question: cleaned,
        expected_filename: newShouldFind ? newExpectedFile.trim() : '',
        expected_page:
          newShouldFind && newExpectedPage !== '' ? Number(newExpectedPage) : '',
        should_find: newShouldFind,
      },
    ]);
    setNewQuestion('');
    setNewExpectedFile('');
    setNewExpectedPage('');
  };

  const handleRunBenchmark = async () => {
    if (cases.length === 0 || runningEval) return;
    setRunningEval(true);
    setEvalError('');
    try {
      const payload = cases.map((c) => ({
        question: c.question,
        expected_filename: c.should_find && c.expected_filename ? c.expected_filename : null,
        expected_page:
          c.should_find && c.expected_page !== '' && c.expected_page != null
            ? Number(c.expected_page)
            : null,
        should_find: Boolean(c.should_find),
      }));
      const data = await runRetrievalEvaluation(payload, 5);
      setEvalResult(data);
    } catch (err) {
      setEvalError(err.message || 'Live retrieval benchmark failed.');
    } finally {
      setRunningEval(false);
    }
  };

  const maxVectors = Math.max(
    1,
    ...((stats?.per_document || []).map((doc) => doc.vector_count) || [1])
  );

  return (
    <MainLayout
      title="Evaluation"
      headerActions={
        <button
          type="button"
          className="btn btn-subtle btn-sm"
          onClick={loadStats}
          disabled={loadingStats}
        >
          <RefreshCw size={14} />
          <span>Refresh Stats</span>
        </button>
      }
    >
      <div className="page-container fade-up">
        <div className="page-hero">
          <div>
            <h2 className="page-title">RAG Evaluation Dashboard</h2>
            <p className="page-subtitle">
              Live measurements computed directly from your active vector store, document
              metadata, and real retrieval benchmarks.
            </p>
          </div>
        </div>

        {statsError && (
          <div role="alert" className="alert-banner alert-danger" style={{ marginBottom: 22 }}>
            <span className="alert-content">
              <AlertCircle size={16} style={{ flexShrink: 0 }} />
              {statsError}
            </span>
          </div>
        )}

        {/* Genuine Live Metrics Strip */}
        <section className="metrics-strip eval-metrics-4" aria-label="Live RAG metrics">
          <div className="metric-card">
            <div className="metric-label">Stored Vectors</div>
            <div className="metric-value">{loadingStats ? '—' : stats?.total_vectors ?? 0}</div>
            <div className="metric-note">
              {stats ? `${stats.total_indexed_words.toLocaleString()} indexed words` : 'Loading…'}
            </div>
          </div>

          <div className="metric-card">
            <div className="metric-label">Indexed PDFs</div>
            <div className="metric-value">
              {loadingStats ? '—' : stats?.indexed_documents ?? 0}
            </div>
            <div className="metric-note">
              {stats ? `of ${stats.total_documents} total uploaded` : 'Loading…'}
            </div>
          </div>

          <div className="metric-card">
            <div className="metric-label">Avg Words / Chunk</div>
            <div className="metric-value">
              {loadingStats ? '—' : stats?.avg_words_per_chunk ?? 0}
            </div>
            <div className="metric-note">
              {stats ? `Budget: ${stats.chunk_size_words} / ${stats.chunk_overlap_words}` : 'Loading…'}
            </div>
          </div>

          <div className="metric-card">
            <div className="metric-label">Relevance Gate</div>
            <div className="metric-value">
              {loadingStats ? '—' : stats?.min_relevance_score ?? 0}
            </div>
            <div className="metric-note">Minimum cosine similarity floor</div>
          </div>
        </section>

        {/* Distribution + Config */}
        <section className="dashboard-grid" style={{ marginBottom: 24 }}>
          <div className="section-panel">
            <div className="section-panel-header">
              <h3 className="section-panel-title">Vector Distribution per Document</h3>
              {stats && (
                <span className="pill pill-neutral">
                  DB: {formatFileSize(stats.chroma_storage_bytes)}
                </span>
              )}
            </div>

            {loadingStats ? (
              <p className="empty-inline">Reading live vector store metadata…</p>
            ) : !stats?.per_document?.length ? (
              <p className="empty-inline">No documents found in the backend registry.</p>
            ) : (
              <div className="eval-bars">
                {stats.per_document.map((doc) => {
                  const pct = doc.vector_count > 0 ? (doc.vector_count / maxVectors) * 100 : 0;
                  return (
                    <div key={doc.document_id} className="eval-bar-row">
                      <div className="eval-bar-header">
                        <span className="eval-bar-name" title={doc.filename}>
                          {doc.filename}
                        </span>
                        <span className="eval-bar-meta">
                          {doc.vector_count} chunk{doc.vector_count === 1 ? '' : 's'}
                          {doc.vector_count > 0 ? ` · avg ${doc.avg_words_per_chunk}w` : ''} ·{' '}
                          {doc.status}
                        </span>
                      </div>
                      <div className="doc-progress-track">
                        <div className="doc-progress-bar" style={{ width: `${pct}%` }} />
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          <div className="section-panel">
            <div className="section-panel-header">
              <h3 className="section-panel-title">Active Pipeline Configuration</h3>
              <span
                className={`pill ${
                  stats?.gemini_configured ? 'pill-success' : 'pill-warning'
                }`}
              >
                {stats?.gemini_configured ? 'Gemini Ready' : 'Key Missing'}
              </span>
            </div>

            {stats && (
              <div className="eval-kv-list">
                <div className="eval-kv-row">
                  <span>Collection</span>
                  <code>{stats.collection_name}</code>
                </div>
                <div className="eval-kv-row">
                  <span>Embedding Model</span>
                  <code>{stats.embedding_model}</code>
                </div>
                <div className="eval-kv-row">
                  <span>LLM Model</span>
                  <code>{stats.gemini_model}</code>
                </div>
                <div className="eval-kv-row">
                  <span>Chunking</span>
                  <span>
                    {stats.chunk_size_words} words / {stats.chunk_overlap_words} overlap
                  </span>
                </div>
                <div className="eval-kv-row">
                  <span>PDF Uploads Disk</span>
                  <span>{formatFileSize(stats.uploads_storage_bytes)}</span>
                </div>
                <div className="eval-kv-row">
                  <span>Vector DB Storage</span>
                  <span>{formatFileSize(stats.chroma_storage_bytes)}</span>
                </div>
              </div>
            )}
          </div>
        </section>

        {/* Live Retrieval Benchmark */}
        <section className="section-panel">
          <div className="section-panel-header">
            <div>
              <h3 className="section-panel-title">Live Retrieval Benchmark</h3>
              <p className="eval-section-note">
                Runs real embedding and vector store searches to measure actual cosine
                similarity scores and latency.
              </p>
            </div>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={handleRunBenchmark}
              disabled={runningEval || cases.length === 0 || (stats?.total_vectors || 0) === 0}
            >
              <Play size={14} />
              <span>{runningEval ? 'Measuring…' : 'Run Live Benchmark'}</span>
            </button>
          </div>

          {evalError && (
            <div role="alert" className="alert-banner alert-danger" style={{ marginBottom: 16 }}>
              <span className="alert-content">
                <AlertCircle size={15} />
                {evalError}
              </span>
            </div>
          )}

          {/* Editable Test Cases */}
          <div className="eval-cases-list">
            {cases.map((c) => (
              <div key={c.id} className="eval-case-item">
                <div style={{ minWidth: 0, flex: 1 }}>
                  <div className="eval-case-q">{c.question}</div>
                  <div className="eval-case-meta">
                    {c.should_find
                      ? `Expect match${c.expected_filename ? `: ${c.expected_filename}` : ''}${
                          c.expected_page ? ` · p. ${c.expected_page}` : ''
                        }`
                      : 'Expect rejection (score < gate)'}
                  </div>
                </div>
                <button
                  type="button"
                  className="btn-danger-ghost"
                  onClick={() => setCases((prev) => prev.filter((item) => item.id !== c.id))}
                  aria-label="Remove benchmark case"
                >
                  <Trash2 size={14} />
                </button>
              </div>
            ))}
          </div>

          <form onSubmit={handleAddCase} className="eval-add-form">
            <input
              type="text"
              className="field-input"
              placeholder="Add custom benchmark question…"
              value={newQuestion}
              onChange={(e) => setNewQuestion(e.target.value)}
            />
            <select
              className="field-input"
              value={newShouldFind ? 'find' : 'reject'}
              onChange={(e) => setNewShouldFind(e.target.value === 'find')}
              style={{ maxWidth: 145 }}
            >
              <option value="find">Should find</option>
              <option value="reject">Should reject</option>
            </select>
            {newShouldFind && (
              <>
                <input
                  type="text"
                  className="field-input"
                  placeholder="Expected file (opt.)"
                  value={newExpectedFile}
                  onChange={(e) => setNewExpectedFile(e.target.value)}
                  style={{ maxWidth: 170 }}
                />
                <input
                  type="number"
                  min={1}
                  className="field-input"
                  placeholder="Page"
                  value={newExpectedPage}
                  onChange={(e) => setNewExpectedPage(e.target.value)}
                  style={{ maxWidth: 82 }}
                />
              </>
            )}
            <button type="submit" className="btn btn-secondary btn-sm" disabled={!newQuestion.trim()}>
              <Plus size={14} />
              <span>Add</span>
            </button>
          </form>

          {/* Actual Benchmark Output */}
          {!evalResult && !runningEval && (
            <p className="empty-inline" style={{ marginTop: 18 }}>
              <Activity size={14} style={{ verticalAlign: 'middle', marginRight: 6 }} />
              Click <strong>Run Live Benchmark</strong> to record genuine similarity scores
              and millisecond latency. No placeholder results are displayed.
            </p>
          )}

          {evalResult && (
            <div className="eval-results-wrap">
              <div className="metrics-strip eval-metrics-4" style={{ marginBottom: 18 }}>
                <div className="metric-card">
                  <div className="metric-label">Pass Rate</div>
                  <div className="metric-value">{evalResult.pass_rate_pct}%</div>
                  <div className="metric-note">
                    {evalResult.passed_cases} of {evalResult.total_cases} cases passed
                  </div>
                </div>
                <div className="metric-card">
                  <div className="metric-label">Avg Latency</div>
                  <div className="metric-value">{evalResult.avg_latency_ms} ms</div>
                  <div className="metric-note">Embed + vector search</div>
                </div>
                <div className="metric-card">
                  <div className="metric-label">Avg Relevant Score</div>
                  <div className="metric-value">
                    {evalResult.avg_relevant_score != null
                      ? evalResult.avg_relevant_score.toFixed(3)
                      : '—'}
                  </div>
                  <div className="metric-note">Positive test cases</div>
                </div>
                <div className="metric-card">
                  <div className="metric-label">Avg Irrelevant Score</div>
                  <div className="metric-value">
                    {evalResult.avg_irrelevant_score != null
                      ? evalResult.avg_irrelevant_score.toFixed(3)
                      : '—'}
                  </div>
                  <div className="metric-note">Negative test cases</div>
                </div>
              </div>

              <div className="eval-table-wrap">
                <table className="eval-table">
                  <thead>
                    <tr>
                      <th>Question</th>
                      <th>Top Retrieved Hit</th>
                      <th>Score</th>
                      <th>Gate (≥ {evalResult.min_relevance_score})</th>
                      <th>Latency</th>
                      <th>Result</th>
                    </tr>
                  </thead>
                  <tbody>
                    {evalResult.results.map((r, i) => (
                      <tr key={`${r.question}-${i}`}>
                        <td>
                          <div className="eval-cell-q">{r.question}</div>
                          <div className="eval-case-meta">
                            {r.should_find
                              ? `Expected: ${r.expected_filename || 'any'}${
                                  r.expected_page ? ` p.${r.expected_page}` : ''
                                }`
                              : 'Expected: rejected'}
                          </div>
                        </td>
                        <td>
                          {r.top_filename ? (
                            <button
                              type="button"
                              className="eval-hit-link"
                              onClick={() => setViewerTarget(r)}
                            >
                              <span>
                                {r.top_filename} · p.{r.top_page}
                              </span>
                              <ExternalLink size={12} />
                            </button>
                          ) : (
                            '—'
                          )}
                        </td>
                        <td>{r.top_score.toFixed(4)}</td>
                        <td>{r.cleared_gate ? 'Cleared' : 'Blocked'}</td>
                        <td>{r.latency_ms} ms</td>
                        <td>
                          <span
                            className={`pill ${r.passed ? 'pill-success' : 'pill-warning'}`}
                          >
                            {r.passed ? (
                              <>
                                <CheckCircle2 size={12} /> Pass
                              </>
                            ) : (
                              <>
                                <XCircle size={12} /> Check
                              </>
                            )}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </section>
      </div>

      <PdfViewerModal
        open={Boolean(viewerTarget)}
        documentId={viewerTarget?.top_document_id}
        filename={viewerTarget?.top_filename || 'Document.pdf'}
        initialPage={viewerTarget?.top_page || 1}
        totalPages={
          stats?.per_document?.find((d) => d.document_id === viewerTarget?.top_document_id)
            ?.page_count || null
        }
        onClose={() => setViewerTarget(null)}
      />
    </MainLayout>
  );
}
