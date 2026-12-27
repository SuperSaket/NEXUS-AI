import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { INITIAL_PROFILE } from '../data/mockData';
import { getBackendHealth, listDocuments } from '../services/api';
import { useAuth } from './AuthContext';

const LEGACY_STORAGE_KEY = 'nexus-ai-workspace-v2';
const USER_STORAGE_PREFIX = 'nexus-ai-workspace-v3:';
const AppContext = createContext(null);

function resolveStorageKey(userId, isAuthRequired) {
  if (userId) return `${USER_STORAGE_PREFIX}${userId}`;
  if (!isAuthRequired) return LEGACY_STORAGE_KEY;
  return null;
}

function buildDefaultProfile(userEmail, userMetaName) {
  if (!userEmail && !userMetaName) return INITIAL_PROFILE;
  const email = userEmail || INITIAL_PROFILE.email;
  const name =
    userMetaName ||
    (email.includes('@') ? email.split('@')[0] : INITIAL_PROFILE.name);
  return {
    name,
    role: 'Researcher',
    email,
    workspaceName: INITIAL_PROFILE.workspaceName,
  };
}

function loadPersistedState(storageKey) {
  if (!storageKey) return null;
  try {
    const raw = localStorage.getItem(storageKey);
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
  const { user, authLoading, isAuthenticated, isAuthRequired } = useAuth();
  const userId = user?.id || null;
  const userEmail = user?.email || null;
  const userMetaName =
    user?.user_metadata?.full_name || user?.user_metadata?.name || null;

  const storageKey = authLoading ? null : resolveStorageKey(userId, isAuthRequired);
  const hydratedKeyRef = useRef(null);

  const [profile, setProfile] = useState(INITIAL_PROFILE);
  const [documents, setDocuments] = useState([]);
  const [isLoadingDocs, setIsLoadingDocs] = useState(false);
  const [docsError, setDocsError] = useState('');

  const [conversations, setConversations] = useState([]);
  const [activities, setActivities] = useState([]);
  const [activeConversationId, setActiveConversationId] = useState(null);
  const [focusedDocumentId, setFocusedDocumentId] = useState(null);
  const [selectedDocumentIds, setSelectedDocumentIds] = useState([]);

  const [backendHealth, setBackendHealth] = useState({
    checking: true,
    connected: false,
    geminiConfigured: false,
    geminiModel: '',
    error: '',
  });

  // Load isolated workspace state ONLY when the active user/storageKey changes
  // (login, logout, or account switch). TOKEN_REFRESHED for the same user ID
  // keeps hydratedKeyRef.current === storageKey and preserves all workspace state.
  useEffect(() => {
    if (authLoading) return;

    if (!storageKey) {
      hydratedKeyRef.current = null;
      setProfile(INITIAL_PROFILE);
      setConversations([]);
      setActivities([]);
      setActiveConversationId(null);
      setFocusedDocumentId(null);
      setSelectedDocumentIds([]);
      setDocuments([]);
      setDocsError('');
      return;
    }

    if (hydratedKeyRef.current === storageKey) {
      if (userEmail) {
        setProfile((prev) => (prev.email === userEmail ? prev : { ...prev, email: userEmail }));
      }
      return;
    }

    const defaultProfile = buildDefaultProfile(userEmail, userMetaName);
    const persisted = loadPersistedState(storageKey);
    const savedProfile = persisted?.profile || defaultProfile;
    setProfile(
      userEmail ? { ...savedProfile, email: userEmail } : savedProfile
    );
    setConversations(Array.isArray(persisted?.conversations) ? persisted.conversations : []);
    setActivities(Array.isArray(persisted?.activities) ? persisted.activities : []);
    setActiveConversationId(persisted?.activeConversationId || null);
    setFocusedDocumentId(null);
    setSelectedDocumentIds([]);
    setDocuments([]);
    setDocsError('');
    hydratedKeyRef.current = storageKey;
  }, [authLoading, storageKey, userId, userEmail, userMetaName]);

  // Persist user profile, conversations, and activity strictly under the active user's key.
  useEffect(() => {
    if (!storageKey || hydratedKeyRef.current !== storageKey) return;
    try {
      localStorage.setItem(
        storageKey,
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
  }, [storageKey, profile, conversations, activities, activeConversationId]);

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
    if (isAuthRequired && !isAuthenticated) {
      setDocuments([]);
      setDocsError('');
      setIsLoadingDocs(false);
      return;
    }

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
  }, [isAuthRequired, isAuthenticated]);

  useEffect(() => {
    checkHealth();
  }, [checkHealth]);

  useEffect(() => {
    if (authLoading) return;
    if (isAuthRequired && !isAuthenticated) {
      setDocuments([]);
      setDocsError('');
      setIsLoadingDocs(false);
      return;
    }
    refreshDocuments();
  }, [authLoading, isAuthRequired, isAuthenticated, userId, refreshDocuments]);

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
    setProfile(buildDefaultProfile(userEmail, userMetaName));
    setConversations([]);
    setActivities([]);
    setActiveConversationId(null);
    setFocusedDocumentId(null);
    setSelectedDocumentIds([]);
    if (storageKey) {
      try {
        localStorage.removeItem(storageKey);
      } catch {
        // Ignore storage errors
      }
    }
  }, [storageKey, userEmail, userMetaName]);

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
