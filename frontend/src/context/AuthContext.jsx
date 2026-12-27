import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react';
import {
  isAuthMisconfiguredInProd,
  isAuthRequired,
  isSupabaseAuthConfigured,
  supabase,
} from '../lib/supabaseClient';
import { registerAuthHandlers } from '../services/api';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [session, setSession] = useState(null);
  const [authLoading, setAuthLoading] = useState(isSupabaseAuthConfigured);
  const [sessionExpired, setSessionExpired] = useState(false);

  const sessionRef = useRef(null);
  const refreshPromiseRef = useRef(null);
  const handlingUnauthorizedRef = useRef(false);

  const getAccessToken = useCallback(() => {
    return sessionRef.current?.access_token || null;
  }, []);

  const refreshAccessToken = useCallback(async () => {
    if (!supabase) return null;
    if (refreshPromiseRef.current) {
      return refreshPromiseRef.current;
    }

    const promise = (async () => {
      try {
        const { data, error } = await supabase.auth.refreshSession();
        if (error || !data?.session?.access_token) {
          return null;
        }
        sessionRef.current = data.session;
        setSession(data.session);
        setSessionExpired(false);
        return data.session.access_token;
      } catch {
        return null;
      } finally {
        refreshPromiseRef.current = null;
      }
    })();

    refreshPromiseRef.current = promise;
    return promise;
  }, []);

  const handleUnauthorized = useCallback(async () => {
    if (!supabase || handlingUnauthorizedRef.current) return;
    handlingUnauthorizedRef.current = true;
    setSessionExpired(true);

    try {
      await supabase.auth.signOut({ scope: 'local' });
    } catch {
      // Ignore local sign-out cleanup failures
    } finally {
      sessionRef.current = null;
      setSession(null);
      handlingUnauthorizedRef.current = false;
    }
  }, []);

  // Wire token injection & 401 refresh handling into the API service layer.
  useEffect(() => {
    if (!isSupabaseAuthConfigured) return undefined;

    registerAuthHandlers({
      getAccessToken,
      refreshAccessToken,
      onUnauthorized: handleUnauthorized,
    });

    return () => {
      registerAuthHandlers({});
    };
  }, [getAccessToken, refreshAccessToken, handleUnauthorized]);

  // Restore session on mount and subscribe to auth state updates.
  useEffect(() => {
    if (!supabase) {
      sessionRef.current = null;
      setSession(null);
      setAuthLoading(false);
      return undefined;
    }

    let active = true;

    supabase.auth
      .getSession()
      .then(({ data }) => {
        if (!active) return;
        const initialSession = data?.session || null;
        sessionRef.current = initialSession;
        setSession(initialSession);
      })
      .catch(() => {
        if (!active) return;
        sessionRef.current = null;
        setSession(null);
      })
      .finally(() => {
        if (active) setAuthLoading(false);
      });

    const {
      data: { subscription },
    } = supabase.auth.onAuthStateChange((event, nextSession) => {
      if (!active) return;
      sessionRef.current = nextSession || null;
      setSession(nextSession || null);
      if (event === 'SIGNED_IN' || event === 'TOKEN_REFRESHED') {
        setSessionExpired(false);
      }
    });

    return () => {
      active = false;
      subscription?.unsubscribe();
    };
  }, []);

  const signInWithPassword = useCallback(async (email, password) => {
    if (!supabase) {
      throw new Error('Authentication is not configured in this environment.');
    }

    setSessionExpired(false);
    const { data, error } = await supabase.auth.signInWithPassword({
      email: String(email || '').trim(),
      password: String(password || ''),
    });

    if (error) {
      throw new Error(error.message || 'Invalid email or password.');
    }

    const nextSession = data?.session || null;
    sessionRef.current = nextSession;
    setSession(nextSession);
    return nextSession;
  }, []);

  const signUpWithPassword = useCallback(async (email, password, fullName = '') => {
    if (!supabase) {
      throw new Error('Authentication is not configured in this environment.');
    }

    setSessionExpired(false);
    const cleanedName = String(fullName || '').trim();
    const { data, error } = await supabase.auth.signUp({
      email: String(email || '').trim(),
      password: String(password || ''),
      options: cleanedName ? { data: { full_name: cleanedName } } : undefined,
    });

    if (error) {
      throw new Error(error.message || 'Unable to create your account.');
    }

    const nextSession = data?.session || null;
    if (nextSession) {
      sessionRef.current = nextSession;
      setSession(nextSession);
    }

    return {
      session: nextSession,
      user: data?.user || null,
      needsEmailConfirmation: Boolean(data?.user && !nextSession),
    };
  }, []);

  const signOut = useCallback(async () => {
    setSessionExpired(false);
    if (!supabase) {
      sessionRef.current = null;
      setSession(null);
      return;
    }

    try {
      await supabase.auth.signOut();
    } catch {
      // Fall through to ensure local React state always clears cleanly.
    } finally {
      sessionRef.current = null;
      setSession(null);
    }
  }, []);

  const clearSessionExpired = useCallback(() => {
    setSessionExpired(false);
  }, []);

  const value = useMemo(
    () => ({
      session,
      user: session?.user || null,
      authLoading,
      isAuthenticated: Boolean(session?.user),
      isSupabaseAuthConfigured,
      isAuthMisconfiguredInProd,
      isAuthRequired,
      sessionExpired,
      clearSessionExpired,
      signInWithPassword,
      signUpWithPassword,
      signOut,
    }),
    [
      session,
      authLoading,
      sessionExpired,
      clearSessionExpired,
      signInWithPassword,
      signUpWithPassword,
      signOut,
    ]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}
