import { useMemo, useState } from 'react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import {
  Activity,
  Check,
  ChevronDown,
  ChevronRight,
  FileText,
  Home,
  LayoutDashboard,
  LogOut,
  MessageSquare,
  Moon,
  Pencil,
  Plus,
  Search,
  Settings,
  Sparkles,
  Sun,
  Trash2,
  X,
} from 'lucide-react';
import { useAppContext } from '../context/AppContext';
import { useAuth } from '../context/AuthContext';
import { useTheme } from '../context/ThemeContext';
import { useChat } from '../hooks/useChat';

function getInitials(name) {
  return (name || 'NA')
    .split(' ')
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0].toUpperCase())
    .join('');
}

/**
 * Persistent macOS-inspired application sidebar with searchable, renameable
 * Chat History and touch-friendly conversation controls.
 */
export default function Sidebar({ isOpen, onClose }) {
  const navigate = useNavigate();
  const location = useLocation();
  const { profile } = useAppContext();
  const { user, isAuthenticated, signOut } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const {
    conversations,
    activeConversationId,
    setActiveConversationId,
    createNewConversation,
    renameConversation,
    deleteConversation,
  } = useChat();

  const [historyExpanded, setHistoryExpanded] = useState(true);
  const [historyQuery, setHistoryQuery] = useState('');
  const [editingId, setEditingId] = useState(null);
  const [draftTitle, setDraftTitle] = useState('');

  const filteredConversations = useMemo(() => {
    const q = historyQuery.trim().toLowerCase();
    if (!q) return conversations;
    return conversations.filter((conv) =>
      (conv.title || '').toLowerCase().includes(q)
    );
  }, [conversations, historyQuery]);

  const handleNewChat = () => {
    const newId = createNewConversation(null);
    navigate(`/chat/${newId}`);
    onClose();
  };

  const handleSelectConversation = (convId) => {
    setActiveConversationId(convId);
    navigate(`/chat/${convId}`);
    onClose();
  };

  const startRename = (conv) => {
    setEditingId(conv.id);
    setDraftTitle(conv.title || '');
  };

  const commitRename = () => {
    if (editingId && draftTitle.trim()) {
      renameConversation(editingId, draftTitle);
    }
    setEditingId(null);
    setDraftTitle('');
  };

  const cancelRename = () => {
    setEditingId(null);
    setDraftTitle('');
  };

  const handleSignOut = async () => {
    await signOut();
    onClose();
    navigate('/login', { replace: true });
  };

  return (
    <>
      <div
        className={`sidebar-overlay ${isOpen ? 'open' : ''}`}
        onClick={onClose}
        aria-hidden="true"
      />

      <aside className={`sidebar ${isOpen ? 'open' : ''}`} aria-label="Workspace navigation">
        <div className="sidebar-top">
          <NavLink to="/" className="brand-mark" onClick={onClose}>
            <span className="brand-icon">
              <Sparkles size={15} strokeWidth={2} />
            </span>
            <span>NEXUS AI</span>
          </NavLink>

          <button
            type="button"
            className="icon-btn sidebar-close-btn"
            onClick={onClose}
            aria-label="Close navigation menu"
          >
            <X size={18} />
          </button>
        </div>

        <div className="sidebar-scroll">
          <div className="sidebar-nav">
            <button
              type="button"
              className="sidebar-link sidebar-link-cta"
              onClick={handleNewChat}
            >
              <Plus size={16} />
              <span>New Chat</span>
            </button>

            <NavLink
              to="/dashboard"
              className={({ isActive }) => `sidebar-link ${isActive ? 'active' : ''}`}
              onClick={onClose}
            >
              <LayoutDashboard size={16} />
              <span>Overview</span>
            </NavLink>

            <NavLink
              to="/documents"
              className={({ isActive }) => `sidebar-link ${isActive ? 'active' : ''}`}
              onClick={onClose}
            >
              <FileText size={16} />
              <span>My Documents</span>
            </NavLink>

            <NavLink
              to="/search"
              className={({ isActive }) => `sidebar-link ${isActive ? 'active' : ''}`}
              onClick={onClose}
            >
              <Search size={16} />
              <span>Semantic Search</span>
            </NavLink>

            <NavLink
              to="/evaluation"
              className={({ isActive }) => `sidebar-link ${isActive ? 'active' : ''}`}
              onClick={onClose}
            >
              <Activity size={16} />
              <span>Evaluation</span>
            </NavLink>

            <NavLink
              to="/settings"
              className={({ isActive }) => `sidebar-link ${isActive ? 'active' : ''}`}
              onClick={onClose}
            >
              <Settings size={16} />
              <span>Settings</span>
            </NavLink>
          </div>

          <div>
            <button
              type="button"
              className="sidebar-section-label"
              onClick={() => setHistoryExpanded((prev) => !prev)}
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                width: '100%',
              }}
              aria-expanded={historyExpanded}
            >
              <span>Chat History</span>
              {historyExpanded ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
            </button>

            {historyExpanded && (
              <>
                {conversations.length > 0 && (
                  <div className="sidebar-search">
                    <Search size={13} style={{ color: 'var(--text-tertiary)', flexShrink: 0 }} />
                    <input
                      type="text"
                      placeholder="Filter chats…"
                      value={historyQuery}
                      onChange={(e) => setHistoryQuery(e.target.value)}
                      aria-label="Filter chat history"
                    />
                  </div>
                )}

                <div className="sidebar-nav">
                  {conversations.length === 0 ? (
                    <p
                      style={{
                        fontSize: 12,
                        color: 'var(--text-tertiary)',
                        padding: '6px 10px',
                      }}
                    >
                      No conversations yet.
                    </p>
                  ) : filteredConversations.length === 0 ? (
                    <p
                      style={{
                        fontSize: 12,
                        color: 'var(--text-tertiary)',
                        padding: '6px 10px',
                      }}
                    >
                      No matching chats.
                    </p>
                  ) : (
                    filteredConversations.map((conv) => {
                      const isActive =
                        location.pathname.startsWith('/chat') &&
                        activeConversationId === conv.id;
                      const isEditing = editingId === conv.id;

                      return (
                        <div
                          key={conv.id}
                          className={`sidebar-history-item ${isActive ? 'active' : ''}`}
                        >
                          {isEditing ? (
                            <>
                              <input
                                type="text"
                                className="sidebar-rename-input"
                                value={draftTitle}
                                autoFocus
                                onChange={(e) => setDraftTitle(e.target.value)}
                                onKeyDown={(e) => {
                                  if (e.key === 'Enter') commitRename();
                                  if (e.key === 'Escape') cancelRename();
                                }}
                                aria-label="Rename conversation"
                              />
                              <div className="sidebar-history-actions" style={{ opacity: 1 }}>
                                <button
                                  type="button"
                                  className="sidebar-history-action"
                                  onClick={commitRename}
                                  aria-label="Save conversation name"
                                >
                                  <Check size={13} />
                                </button>
                                <button
                                  type="button"
                                  className="sidebar-history-action"
                                  onClick={cancelRename}
                                  aria-label="Cancel rename"
                                >
                                  <X size={13} />
                                </button>
                              </div>
                            </>
                          ) : (
                            <>
                              <button
                                type="button"
                                className="sidebar-history-btn"
                                onClick={() => handleSelectConversation(conv.id)}
                                title={conv.title}
                              >
                                <MessageSquare size={14} style={{ flexShrink: 0 }} />
                                <span className="sidebar-history-title">{conv.title}</span>
                              </button>
                              <div className="sidebar-history-actions">
                                <button
                                  type="button"
                                  className="sidebar-history-action"
                                  onClick={() => startRename(conv)}
                                  aria-label={`Rename conversation ${conv.title}`}
                                  title="Rename"
                                >
                                  <Pencil size={12} />
                                </button>
                                <button
                                  type="button"
                                  className="sidebar-history-action danger"
                                  onClick={() => deleteConversation(conv.id)}
                                  aria-label={`Delete conversation ${conv.title}`}
                                  title="Delete"
                                >
                                  <Trash2 size={12} />
                                </button>
                              </div>
                            </>
                          )}
                        </div>
                      );
                    })
                  )}
                </div>
              </>
            )}
          </div>
        </div>

        <div className="sidebar-footer">
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '0 6px' }}>
            <NavLink
              to="/"
              className="landing-nav-link"
              style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12.5 }}
              onClick={onClose}
            >
              <Home size={14} />
              <span>Landing Page</span>
            </NavLink>

            <button
              type="button"
              className="icon-btn"
              onClick={toggleTheme}
              aria-label={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`}
              title={`Switch to ${theme === 'light' ? 'dark' : 'light'} mode`}
            >
              {theme === 'light' ? <Moon size={16} /> : <Sun size={16} />}
            </button>
          </div>

          <div className="sidebar-profile">
            <div className="sidebar-avatar">{getInitials(profile.name)}</div>
            <div className="sidebar-profile-meta">
              <div className="sidebar-profile-name">{profile.name}</div>
              <div className="sidebar-profile-role" title={user?.email || profile.role}>
                {user?.email || profile.role}
              </div>
            </div>
          </div>

          {isAuthenticated && (
            <button
              type="button"
              className="sidebar-logout-btn"
              onClick={handleSignOut}
            >
              <LogOut size={14} />
              <span>Sign Out</span>
            </button>
          )}
        </div>
      </aside>
    </>
  );
}
