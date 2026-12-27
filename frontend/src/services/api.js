/**
 * NEXUS AI — Reusable API Service Layer (Phase 7C — Auth-Aware FastAPI Integration)
 *
 * All frontend requests to the Python FastAPI backend pass through this file.
 * Never place service-role or LLM API keys (such as GEMINI_API_KEY) in frontend code.
 */

const DEFAULT_API_BASE_URL = import.meta.env.PROD
  ? 'https://nexus-ai-olive-rho.vercel.app'
  : 'http://127.0.0.1:8000';

export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || DEFAULT_API_BASE_URL
).replace(/\/$/, '');

let authHandlers = {
  getAccessToken: () => null,
  refreshAccessToken: async () => null,
  onUnauthorized: async () => {},
};

/**
 * Register token/refresh/unauthorized callbacks from AuthContext without
 * creating circular imports between api.js and AuthContext.jsx.
 */
export function registerAuthHandlers(handlers = {}) {
  authHandlers = {
    getAccessToken:
      typeof handlers.getAccessToken === 'function'
        ? handlers.getAccessToken
        : () => null,
    refreshAccessToken:
      typeof handlers.refreshAccessToken === 'function'
        ? handlers.refreshAccessToken
        : async () => null,
    onUnauthorized:
      typeof handlers.onUnauthorized === 'function'
        ? handlers.onUnauthorized
        : async () => {},
  };
}

function buildAuthHeaders(baseHeaders, token) {
  const headers = new Headers(baseHeaders || {});
  if (token && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  return headers;
}

async function parseErrorMessage(response) {
  try {
    const data = await response.json();
    if (typeof data?.detail === 'string') return data.detail;
    if (Array.isArray(data?.detail) && data.detail[0]?.msg) {
      return data.detail[0].msg;
    }
    if (data?.message) return data.message;
  } catch {
    // Fallback to HTTP status text if body is not JSON
  }
  return `Request failed (${response.status} ${response.statusText || 'Error'})`;
}

const DEFAULT_TIMEOUT_MS = 60000;

async function fetchWithAuth(
  url,
  fetchOptions = {},
  { requiresAuth = true, timeoutMs = DEFAULT_TIMEOUT_MS, externalSignal = undefined } = {}
) {
  const controller = new AbortController();
  let timedOut = false;

  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  const forwardAbort = () => controller.abort();
  if (externalSignal) {
    if (externalSignal.aborted) {
      clearTimeout(timer);
      const cancelErr = new Error('Request cancelled.');
      cancelErr.name = 'AbortError';
      throw cancelErr;
    }
    externalSignal.addEventListener('abort', forwardAbort, { once: true });
  }

  const runFetch = (token) => {
    const headers = requiresAuth
      ? buildAuthHeaders(fetchOptions.headers, token)
      : fetchOptions.headers;
    return fetch(url, { ...fetchOptions, headers, signal: controller.signal });
  };

  try {
    const initialToken = requiresAuth ? authHandlers.getAccessToken() : null;
    let response = await runFetch(initialToken);

    if (requiresAuth && response.status === 401) {
      const refreshedToken = await authHandlers.refreshAccessToken();
      if (refreshedToken) {
        response = await runFetch(refreshedToken);
      }
      if (response.status === 401) {
        await authHandlers.onUnauthorized();
      }
    }

    return response;
  } catch (err) {
    if (err?.name === 'AbortError') {
      if (timedOut) {
        throw new Error('The request timed out. Please try again.');
      }
      const cancelErr = new Error('Request cancelled.');
      cancelErr.name = 'AbortError';
      throw cancelErr;
    }
    throw new Error(
      `Unable to reach the NEXUS AI backend at ${API_BASE_URL}. Confirm FastAPI is running.`
    );
  } finally {
    clearTimeout(timer);
    if (externalSignal) {
      externalSignal.removeEventListener('abort', forwardAbort);
    }
  }
}

async function apiRequest(path, options = {}) {
  const {
    timeoutMs = DEFAULT_TIMEOUT_MS,
    signal: externalSignal,
    requiresAuth = true,
    ...fetchOptions
  } = options;
  const url = `${API_BASE_URL}${path}`;

  const response = await fetchWithAuth(url, fetchOptions, {
    requiresAuth,
    timeoutMs,
    externalSignal,
  });

  if (!response.ok) {
    const message = await parseErrorMessage(response);
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }

  if (response.status === 204) return null;
  return response.json();
}

/** GET /api/health (public) */
export async function getBackendHealth() {
  const data = await apiRequest('/api/health', { requiresAuth: false });
  return {
    connected: true,
    status: data.status,
    appName: data.app_name,
    version: data.version,
    phase: data.phase,
    environment: data.environment,
    storageReady: Boolean(data.storage_ready),
    geminiConfigured: Boolean(data.gemini_configured),
    geminiModel: data.gemini_model,
  };
}

/** Build the safe backend URL to preview an uploaded PDF inline at an optional page. */
export function getDocumentFileUrl(documentId, pageNumber = null) {
  const base = `${API_BASE_URL}/api/documents/${encodeURIComponent(documentId)}/file`;
  const page = Number(pageNumber);
  if (Number.isInteger(page) && page >= 1) {
    return `${base}#page=${page}`;
  }
  return base;
}

/** Append a 1-based `#page=N` fragment safely to a PDF URL. */
export function withPdfPageFragment(url, pageNumber = null) {
  const cleanBase = String(url || '').split('#')[0];
  const page = Number(pageNumber);
  if (cleanBase && Number.isInteger(page) && page >= 1) {
    return `${cleanBase}#page=${page}`;
  }
  return cleanBase;
}

/**
 * Fetch a short-lived signed preview URL when running in Supabase mode (`?format=json`).
 * Falls back cleanly to the direct backend inline URL when running in local mode.
 */
export async function getDocumentSignedUrl(documentId, { signal = undefined } = {}) {
  const endpoint = `${API_BASE_URL}/api/documents/${encodeURIComponent(documentId)}/file?format=json`;
  const response = await fetchWithAuth(
    endpoint,
    {},
    { requiresAuth: true, externalSignal: signal }
  );
  if (!response.ok) {
    const message = await parseErrorMessage(response);
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }

  const contentType = (response.headers.get('content-type') || '').toLowerCase();
  if (contentType.includes('application/json')) {
    const data = await response.json();
    if (data?.signed_url) {
      return {
        url: data.signed_url,
        expiresIn: data.expires_in ?? 300,
        isSigned: true,
      };
    }
  }

  return {
    url: getDocumentFileUrl(documentId),
    expiresIn: null,
    isSigned: false,
  };
}

/** GET /api/documents */
export async function listDocuments() {
  return apiRequest('/api/documents');
}

/** POST /api/documents/upload (local mode fallback / small PDFs) */
export async function uploadDocument(file) {
  const formData = new FormData();
  formData.append('file', file);
  return apiRequest('/api/documents/upload', {
    method: 'POST',
    body: formData,
  });
}

/** POST /api/documents/upload-url (Step 1 of direct Supabase signed upload) */
export async function requestUploadUrl({ filename, sizeBytes, contentType = 'application/pdf' }) {
  return apiRequest('/api/documents/upload-url', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      filename,
      size_bytes: sizeBytes,
      content_type: contentType || 'application/pdf',
    }),
  });
}

/** Direct browser PUT upload to private Supabase Storage signed URL (bypasses FastAPI/Vercel body limit). */
export async function uploadFileToSignedUrl(signedUrl, file) {
  let response;
  try {
    response = await fetch(signedUrl, {
      method: 'PUT',
      headers: {
        'Content-Type': file.type || 'application/pdf',
      },
      body: file,
    });
  } catch {
    throw new Error(
      'Direct upload to private cloud storage failed. Please check your connection and try again.'
    );
  }

  if (!response.ok) {
    throw new Error(
      `Direct cloud storage upload failed (${response.status} ${response.statusText || 'Error'}).`
    );
  }
  return true;
}

/** POST /api/documents/{document_id}/confirm (Step 3 of direct Supabase signed upload) */
export async function confirmDocumentUpload(documentId) {
  return apiRequest(`/api/documents/${encodeURIComponent(documentId)}/confirm`, {
    method: 'POST',
  });
}

/** POST /api/documents/{document_id}/process */
export async function processDocument(documentId) {
  return apiRequest(`/api/documents/${encodeURIComponent(documentId)}/process`, {
    method: 'POST',
  });
}

/** POST /api/documents/{document_id}/index */
export async function indexDocument(documentId) {
  return apiRequest(`/api/documents/${encodeURIComponent(documentId)}/index`, {
    method: 'POST',
  });
}

/** DELETE /api/documents/{document_id} */
export async function deleteDocument(documentId) {
  return apiRequest(`/api/documents/${encodeURIComponent(documentId)}`, {
    method: 'DELETE',
  });
}

/** POST /api/search */
export async function searchDocuments({ question, documentId = null, topK = 5 }) {
  const payload = {
    question,
    top_k: topK,
  };
  if (documentId) {
    payload.document_id = documentId;
  }
  return apiRequest('/api/search', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

/** GET /api/evaluation/stats */
export async function getEvaluationStats() {
  return apiRequest('/api/evaluation/stats');
}

/** POST /api/evaluation/run-retrieval */
export async function runRetrievalEvaluation(cases, topK = 5) {
  return apiRequest('/api/evaluation/run-retrieval', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ cases, top_k: topK }),
    timeoutMs: 90000,
  });
}

/** POST /api/chat */
export async function sendChatMessage({
  question,
  documentId = null,
  documentIds = null,
  topK = 5,
  signal = undefined,
}) {
  const payload = {
    question,
    top_k: topK,
  };
  if (documentId) {
    payload.document_id = documentId;
  }
  if (Array.isArray(documentIds) && documentIds.length > 0) {
    payload.document_ids = documentIds;
  }

  const data = await apiRequest('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal,
    timeoutMs: 90000,
  });

  const sources = (data.sources || []).map((src, idx) => ({
    id: src.chunk_id || `${src.document_id}-p${src.page_number}-${idx}`,
    chunkId: src.chunk_id || '',
    documentId: src.document_id,
    documentName: src.filename,
    page: src.page_number,
    relevance: typeof src.score === 'number' ? src.score : null,
    excerpt: src.excerpt || '',
  }));

  return {
    id: `msg-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    role: 'assistant',
    isDemo: false,
    status: data.status || 'success',
    ragEnabled: Boolean(data.rag_enabled),
    geminiModel: data.gemini_model || '',
    retrievedChunksCount: data.retrieved_chunks_count ?? 0,
    note: data.note || '',
    content: data.answer || '',
    timestamp: new Date().toISOString(),
    sources,
  };
}
