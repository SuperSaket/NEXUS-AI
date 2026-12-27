import { AlertCircle, Loader2, Sparkles } from 'lucide-react';
import { Navigate, useLocation } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

/**
 * Guards all workspace routes.
 * - Fails closed in production if Supabase Auth env vars are missing.
 * - Allows unauthenticated local dev when env vars are unset in DEV mode.
 * - Redirects signed-out users to /login while preserving intended path.
 */
export default function ProtectedRoute({ children }) {
  const location = useLocation();
  const {
    authLoading,
    isAuthenticated,
    isAuthMisconfiguredInProd,
    isAuthRequired,
    sessionExpired,
  } = useAuth();

  if (isAuthMisconfiguredInProd) {
    return (
      <div className="auth-page">
        <div className="auth-card fade-up">
          <div className="auth-brand">
            <span className="brand-icon">
              <Sparkles size={15} strokeWidth={2} />
            </span>
            <span>NEXUS AI</span>
          </div>
          <div role="alert" className="alert-banner alert-danger" style={{ marginTop: 18 }}>
            <span className="alert-content">
              <AlertCircle size={16} style={{ flexShrink: 0 }} />
              <span>
                Authentication is not configured for this production build. Please set{' '}
                <code>VITE_SUPABASE_URL</code> and{' '}
                <code>VITE_SUPABASE_PUBLISHABLE_KEY</code>.
              </span>
            </span>
          </div>
        </div>
      </div>
    );
  }

  if (authLoading) {
    return (
      <div className="auth-page" aria-live="polite">
        <div className="auth-loading">
          <Loader2 size={20} className="chat-spin-icon" />
          <span>Restoring session…</span>
        </div>
      </div>
    );
  }

  if (isAuthRequired && !isAuthenticated) {
    const loginPath = sessionExpired ? '/login?reason=expired' : '/login';
    return <Navigate to={loginPath} replace state={{ from: location }} />;
  }

  return children;
}
