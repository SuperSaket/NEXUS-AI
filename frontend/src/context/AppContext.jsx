import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { INITIAL_PROFILE } from '../data/mockData';
import { getBackendHealth, listDocuments } from '../services/api';

const STORAGE_KEY = 'nexus-ai-workspace-v2';
const AppContext = createContext(null);

function loadPersistedState() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

export function mapBackendDocument(doc) {
  return {
    id: doc.document_id,
    name: doc.filename,
    sizeBytes: doc.size_bytes ?? 0,
    pages: doc.page_count ?? 0,
    status: doc.status || 'uploaded',
    uploadedAt: doc.uploaded_at || '',
    progress: doc.status === 'indexed' ? 100 : undefined,
  };
}

export function AppProvider({ children }) {
  const persisted = loadPersistedState();

  const [profile, setProfile] = useState(persisted?.profile || INITIAL_PROFILE);
  const [documents, setDocuments] = useState([]);
  const [isLoadingDocs, setIsLoadingDocs] = useState(true);
  const [docsError, setDocsError] = useState('');

  const [conversations, setConversations] = useState(persisted?.conversations || []);
  const [activities, setActivities] = useState(persisted?.activities || []);
  const [activeConversationId, setActiveConversationId] = useState(
    persisted?.activeConversationId || null
  );
  const [focusedDocumentId, setFocusedDocumentId] = useState(null);
  const [selectedDocumentIds, setSelectedDocumentIds] = useState([]);

  const [backendHealth, setBackendHealth] = useState({
    checking: true,
    connected: false,
    geminiConfigured: false,
    geminiModel: '',
    error: '',
  });

  // Persist user profile, conversations, and activity locally (documents live on FastAPI).
  useEffect(() => {
    try {
      localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({
          profile,
          conversations,
          activities,
          activeConversationId,
        })
      );
    } catch {
      // Ignore quota or storage restrictions
    }
  }, [profile, conversations, activities, activeConversationId]);

  const checkHealth = useCallback(async () => {
    setBackendHealth((prev) => ({ ...prev, checking: true, error: '' }));
    try {
      const info = await getBackendHealth();
      setBackendHealth({
        checking: false,
        connected: true,
        geminiConfigured: info.geminiConfigured,
        geminiModel: info.geminiModel,
        error: '',
      });
    } catch (err) {
      setBackendHealth({
        checking: false,
        connected: false,
        geminiConfigured: false,
        geminiModel: '',
        error: err.message || 'Backend unavailable.',
      });
    }
  }, []);

  const refreshDocuments = useCallback(async () => {
    setIsLoadingDocs(true);
    setDocsError('');
    try {
      const data = await listDocuments();
      const mapped = (data.documents || []).map(mapBackendDocument);
      setDocuments(mapped);
      setFocusedDocumentId((prev) =>
        prev && mapped.some((d) => d.id === prev) ? prev : null
      );
      setSelectedDocumentIds((prev) =>
        prev.filter((id) => mapped.some((d) => d.id === id && d.status === 'indexed'))
      );
    } catch (err) {
      setDocsError(err.message || 'Unable to load documents from backend.');
    } finally {
      setIsLoadingDocs(false);
    }
  }, []);

  useEffect(() => {
    checkHealth();
    refreshDocuments();
  }, [checkHealth, refreshDocuments]);

  const logActivity = useCallback((type, title, detail) => {
    const entry = {
      id: `act-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      type,
      title,
      detail,
      timestamp: new Date().toISOString(),
    };
    setActivities((prev) => [entry, ...prev].slice(0, 15));
  }, []);

  const resetLocalWorkspace = useCallback(() => {
    setProfile(INITIAL_PROFILE);
    setConversations([]);
    setActivities([]);
    setActiveConversationId(null);
    setFocusedDocumentId(null);
    setSelectedDocumentIds([]);
    try {
      localStorage.removeItem(STORAGE_KEY);
    } catch {
      // Ignore storage errors
    }
  }, []);

  return (
    <AppContext.Provider
      value={{
        profile,
        setProfile,
        documents,
        setDocuments,
        isLoadingDocs,
        docsError,
        refreshDocuments,
        backendHealth,
        checkHealth,
        conversations,
        setConversations,
        activities,
        activeConversationId,
        setActiveConversationId,
        focusedDocumentId,
        setFocusedDocumentId,
        selectedDocumentIds,
        setSelectedDocumentIds,
        logActivity,
        resetLocalWorkspace,
      }}
    >
      {children}
    </AppContext.Provider>
  );
}

export function useAppContext() {
  const context = useContext(AppContext);
  if (!context) {
    throw new Error('useAppContext must be used within an AppProvider');
  }
  return context;
}
