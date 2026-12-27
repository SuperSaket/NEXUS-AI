import { createClient } from '@supabase/supabase-js';

const SUPABASE_URL = (import.meta.env.VITE_SUPABASE_URL || '').trim();
const SUPABASE_PUBLISHABLE_KEY = (
  import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY || ''
).trim();

/** True when both public Supabase Auth environment variables are present. */
export const isSupabaseAuthConfigured = Boolean(
  SUPABASE_URL && SUPABASE_PUBLISHABLE_KEY
);

/**
 * In production builds, missing Supabase Auth variables must fail closed
 * instead of silently bypassing ProtectedRoute.
 */
export const isAuthMisconfiguredInProd = Boolean(
  import.meta.env.PROD && !isSupabaseAuthConfigured
);

/**
 * True whenever authentication should be enforced in the frontend.
 * In local development with both env vars omitted, returns false so
 * AUTH_ENABLED=false local workflows continue working unchanged.
 */
export const isAuthRequired =
  isSupabaseAuthConfigured || isAuthMisconfiguredInProd;

export const supabase = isSupabaseAuthConfigured
  ? createClient(SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY, {
      auth: {
        autoRefreshToken: true,
        persistSession: true,
        detectSessionInUrl: true,
      },
    })
  : null;
