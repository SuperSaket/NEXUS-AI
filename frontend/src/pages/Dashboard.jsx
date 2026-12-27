import { useRef } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  AlertCircle,
  ArrowRight,
  Database,
  FileText,
  Layers,
  MessageSquare,
  Plus,
  Trash2,
  UploadCloud,
} from 'lucide-react';
import MainLayout from '../layouts/MainLayout';
import { useAppContext } from '../context/AppContext';
import { useDocuments } from '../hooks/useDocuments';
import { useChat } from '../hooks/useChat';

function formatRelativeTime(iso) {
  if (!iso) return '';
  try {
    const date = new Date(iso);
    return date.toLocaleDateString([], {
      month: 'short',
      day: 'numeric',
    });
  } catch {
    return '';
  }
}

/**
 * Application Overview dashboard showing live backend metrics, quick upload,
 * recent documents, and recent activity.
 */
export default function Dashboard() {
  const navigate = useNavigate();
  const quickUploadRef = useRef(null);
  const { profile, activities, backendHealth, docsError } = useAppContext();
  const { documents, uploadFiles, formatFileSize } = useDocuments();
  const { conversations, createNewConversation, setActiveConversationId } = useChat();

  const indexedCount = documents.filter((doc) => doc.status === 'indexed').length;

  const handleQuickUpload = (event) => {
    const files = event.target.files;
    if (!files || files.length === 0) return;
    navigate('/documents');
    uploadFiles(files);
    event.target.value = '';
  };

  const handleStartChat = () => {
    const newId = createNewConversation(null);
    navigate(`/chat/${newId}`);
  };

  const handleOpenConversation = (convId) => {
    setActiveConversationId(convId);
    navigate(`/chat/${convId}`);
  };

  const firstName = (profile.name || 'Researcher').split(' ')[0];

  return (
    <MainLayout
      title="Overview"
      headerActions={
        <button type="button" className="btn btn-primary btn-sm" onClick={handleStartChat}>
          <Plus size={15} />
          <span>New Chat</span>
        </button>
      }
    >
      <div className="page-container fade-up">
        <div className="page-hero">
          <div>
            <h2 className="page-title">Welcome back, {firstName}.</h2>
            <p className="page-subtitle">
              {profile.workspaceName} — connected to FastAPI, ChromaDB, and Gemini RAG.
            </p>
          </div>

          <div className="page-hero-actions">
            <input
              ref={quickUploadRef}
              type="file"
              accept=".pdf,application/pdf"
              multiple
              hidden
              onChange={handleQuickUpload}
            />
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => quickUploadRef.current?.click()}
            >
              <UploadCloud size={16} />
              <span>Quick Upload</span>
            </button>
            <Link to="/chat" className="btn btn-primary">
              <span>Ask Assistant</span>
              <ArrowRight size={15} />
            </Link>
          </div>
        </div>

        {(docsError || (!backendHealth.checking && !backendHealth.connected)) && (
          <div role="alert" className="alert-banner alert-danger" style={{ marginBottom: 24 }}>
            <span className="alert-content">
              <AlertCircle size={16} style={{ flexShrink: 0 }} />
              <span>{docsError || backendHealth.error}</span>
            </span>
          </div>
        )}

        {/* Summary Metrics */}
        <section className="metrics-strip" aria-label="Workspace metrics">
          <div className="metric-card">
            <div className="metric-label">Total Documents</div>
            <div className="metric-value">{documents.length}</div>
            <div className="metric-note">{indexedCount} indexed in ChromaDB</div>
          </div>

          <div className="metric-card">
            <div className="metric-label">Total Conversations</div>
            <div className="metric-value">{conversations.length}</div>
            <div className="metric-note">Saved locally in browser storage</div>
          </div>

          <div className="metric-card">
            <div className="metric-label">RAG Backend</div>
            <div className="metric-value" style={{ fontSize: 24, paddingTop: 4 }}>
              {backendHealth.checking
                ? 'Checking…'
                : backendHealth.connected && backendHealth.geminiConfigured
                ? 'Live'
                : backendHealth.connected
                ? 'No Key'
                : 'Offline'}
            </div>
            <div className="metric-note">
              {backendHealth.connected
                ? backendHealth.geminiModel || 'FastAPI connected'
                : 'Start FastAPI on port 8000'}
            </div>
          </div>
        </section>

        {/* Two-column Workspace Details */}
        <section className="dashboard-grid">
          <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
            {/* Recently Uploaded Documents */}
            <div className="section-panel">
              <div className="section-panel-header">
                <h3 className="section-panel-title">Recently Uploaded Documents</h3>
                <Link to="/documents" className="section-link">
                  View all
                </Link>
              </div>

              {documents.length === 0 ? (
                <p className="empty-inline">
                  No documents uploaded yet. Use Quick Upload above to add a PDF.
                </p>
              ) : (
                <div className="simple-list">
                  {documents.slice(0, 4).map((doc) => (
                    <div key={doc.id} className="simple-list-item">
                      <div className="item-leading">
                        <div className="item-icon-box">
                          <FileText size={16} />
                        </div>
                        <div className="item-text">
                          <div className="item-title">{doc.name}</div>
                          <div className="item-meta">
                            {formatFileSize(doc.sizeBytes)}
                            {doc.pages > 0 ? ` · ${doc.pages} pages` : ''} ·{' '}
                            {formatRelativeTime(doc.uploadedAt)}
                          </div>
                        </div>
                      </div>
                      <span
                        className={`pill ${
                          doc.status === 'indexed'
                            ? 'pill-success'
                            : doc.status === 'processed'
                            ? 'pill-demo'
                            : 'pill-neutral'
                        }`}
                      >
                        {doc.status}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Recent Conversations */}
            <div className="section-panel">
              <div className="section-panel-header">
                <h3 className="section-panel-title">Recent Conversations</h3>
                <Link to="/chat" className="section-link">
                  Open chat
                </Link>
              </div>

              {conversations.length === 0 ? (
                <p className="empty-inline">Start a new chat to ask your first question.</p>
              ) : (
                <div className="simple-list">
                  {conversations.slice(0, 4).map((conv) => (
                    <button
                      key={conv.id}
                      type="button"
                      className="simple-list-item"
                      onClick={() => handleOpenConversation(conv.id)}
                      style={{ textAlign: 'left', width: '100%' }}
                    >
                      <div className="item-leading">
                        <div className="item-icon-box">
                          <MessageSquare size={15} />
                        </div>
                        <div className="item-text">
                          <div className="item-title">{conv.title}</div>
                          <div className="item-meta">
                            {conv.messages.length} message
                            {conv.messages.length === 1 ? '' : 's'} ·{' '}
                            {formatRelativeTime(conv.updatedAt)}
                          </div>
                        </div>
                      </div>
                      <ArrowRight size={15} style={{ color: 'var(--text-tertiary)' }} />
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Recent Activity Feed */}
          <div className="section-panel">
            <div className="section-panel-header">
              <h3 className="section-panel-title">Recent Activity</h3>
            </div>

            {activities.length === 0 ? (
              <p className="empty-inline">
                Upload a PDF or ask a question to see live activity here.
              </p>
            ) : (
              <div className="simple-list">
                {activities.slice(0, 6).map((act) => (
                  <div key={act.id} className="simple-list-item">
                    <div className="item-leading">
                      <div className="item-icon-box">
                        {act.type === 'upload' ? (
                          <UploadCloud size={15} />
                        ) : act.type === 'index' ? (
                          <Database size={15} />
                        ) : act.type === 'process' ? (
                          <Layers size={15} />
                        ) : act.type === 'delete' ? (
                          <Trash2 size={15} />
                        ) : (
                          <MessageSquare size={15} />
                        )}
                      </div>
                      <div className="item-text">
                        <div className="item-title">{act.title}</div>
                        <div className="item-meta">
                          {act.detail} · {formatRelativeTime(act.timestamp)}
                        </div>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>
      </div>
    </MainLayout>
  );
}
