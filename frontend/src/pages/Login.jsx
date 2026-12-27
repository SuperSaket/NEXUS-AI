import { useEffect, useState } from 'react';
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import {
  AlertCircle,
  ArrowLeft,
  Eye,
  EyeOff,
  Loader2,
  Moon,
  Sparkles,
  Sun,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useTheme } from '../context/ThemeContext';

const UNSAFE_REDIRECT_CHARS = /[\u0000-\u001f\u007f\\]/;

/**
 * Validate post-login redirects so only safe internal workspace paths are allowed.
 * Rejects protocol-relative URLs, backslashes, ASCII control characters,
 * external origins, and /login redirect loops.
 */
export function getSafeRedirectPath(location) {
  const rawPath = location?.state?.from?.pathname;
  const rawSearch = location?.state?.from?.search ?? '';
  const rawHash = location?.state?.from?.hash ?? '';

  if (
    typeof rawPath !== 'string' ||
    typeof rawSearch !== 'string' ||
    typeof rawHash !== 'string'
  ) {
    return '/dashboard';
  }

  if (
    !rawPath.startsWith('/') ||
    rawPath.startsWith('//') ||
    UNSAFE_REDIRECT_CHARS.test(rawPath) ||
    UNSAFE_REDIRECT_CHARS.test(rawSearch) ||
    UNSAFE_REDIRECT_CHARS.test(rawHash)
  ) {
    return '/dashboard';
  }

  const normalizedPath = rawPath.toLowerCase();
  if (normalizedPath === '/login' || normalizedPath.startsWith('/login/')) {
    return '/dashboard';
  }

  if (rawSearch && !rawSearch.startsWith('?')) {
    return '/dashboard';
  }

  const candidate = `${rawPath}${rawSearch}`;

  try {
    const baseOrigin = 'https://nexus.local';
    const parsed = new URL(candidate, baseOrigin);
    if (parsed.origin !== baseOrigin) {
      return '/dashboard';
    }
    const parsedPath = parsed.pathname.toLowerCase();
    if (parsedPath === '/login' || parsedPath.startsWith('/login/')) {
      return '/dashboard';
    }
    return `${parsed.pathname}${parsed.search}`;
  } catch {
    return '/dashboard';
  }
}

/**
 * Email/password sign-in page for NEXUS AI.
 */
export default function Login() {
  const navigate = useNavigate();
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const { theme, toggleTheme } = useTheme();
  const {
    authLoading,
    isAuthenticated,
    isAuthMisconfiguredInProd,
    isAuthRequired,
    sessionExpired,
    clearSessionExpired,
    signInWithPassword,
  } = useAuth();

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  const expiredNotice =
    sessionExpired || searchParams.get('reason') === 'expired';
  const redirectTarget = getSafeRedirectPath(location);

  useEffect(() => {
    if (!authLoading && (!isAuthRequired || isAuthenticated)) {
      navigate(redirectTarget, { replace: true });
    }
  }, [authLoading, isAuthRequired, isAuthenticated, navigate, redirectTarget]);

  if (!authLoading && isAuthenticated) {
    return <Navigate to={redirectTarget} replace />;
  }

  const handleSubmit = async (event) => {
    event.preventDefault();
    const cleanedEmail = email.trim();
    if (!cleanedEmail || !password) {
      setError('Please enter both your email address and password.');
      return;
    }

    setSubmitting(true);
    setError('');
    clearSessionExpired();
    try {
      await signInWithPassword(cleanedEmail, password);
      navigate(redirectTarget, { replace: true });
    } catch (err) {
      setError(err.message || 'Unable to sign in. Please verify your credentials.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="auth-page">
      <div className="auth-topbar">
        <Link to="/" className="auth-back-link">
          <ArrowLeft size={15} />
          <span>Back to Home</span>
        </Link>

        <button
          type="button"
          className="icon-btn"
          onClick={toggleTheme}
          aria-label={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`}
          title={`Switch to ${theme === 'light' ? 'dark' : 'light'} mode`}
        >
          {theme === 'light' ? <Moon size={17} /> : <Sun size={17} />}
        </button>
      </div>

      <main className="auth-card fade-up">
        <div className="auth-brand">
          <span className="brand-icon">
            <Sparkles size={15} strokeWidth={2} />
          </span>
          <span>NEXUS AI</span>
        </div>

        <h1 className="auth-title">Sign in to your workspace</h1>
        <p className="auth-subtitle">
          Enter your credentials to access your private document library and RAG research
          assistant.
        </p>

        {isAuthMisconfiguredInProd && (
          <div role="alert" className="alert-banner alert-danger" style={{ marginBottom: 18 }}>
            <span className="alert-content">
              <AlertCircle size={16} style={{ flexShrink: 0 }} />
              <span>
                Missing Supabase Auth configuration (<code>VITE_SUPABASE_URL</code> /{' '}
                <code>VITE_SUPABASE_PUBLISHABLE_KEY</code>).
              </span>
            </span>
          </div>
        )}

        {expiredNotice && !error && (
          <div role="status" className="alert-banner alert-warning" style={{ marginBottom: 18 }}>
            <span className="alert-content">
              <AlertCircle size={16} style={{ flexShrink: 0 }} />
              <span>Your session has expired. Please sign in again to continue.</span>
            </span>
          </div>
        )}

        {error && (
          <div role="alert" className="alert-banner alert-danger" style={{ marginBottom: 18 }}>
            <span className="alert-content">
              <AlertCircle size={16} style={{ flexShrink: 0 }} />
              <span>{error}</span>
            </span>
          </div>
        )}

        <form className="auth-form" onSubmit={handleSubmit} noValidate>
          <div className="field-group">
            <label htmlFor="login-email" className="field-label">
              Email address
            </label>
            <input
              id="login-email"
              type="email"
              autoComplete="email"
              className="field-input"
              placeholder="name@example.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              disabled={submitting || isAuthMisconfiguredInProd}
              required
            />
          </div>

          <div className="field-group">
            <label htmlFor="login-password" className="field-label">
              Password
            </label>
            <div className="auth-password-wrap">
              <input
                id="login-password"
                type={showPassword ? 'text' : 'password'}
                autoComplete="current-password"
                className="field-input auth-password-input"
                placeholder="Enter your password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                disabled={submitting || isAuthMisconfiguredInProd}
                required
              />
              <button
                type="button"
                className="auth-password-toggle"
                onClick={() => setShowPassword((prev) => !prev)}
                aria-label={showPassword ? 'Hide password' : 'Show password'}
                tabIndex={-1}
              >
                {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
              </button>
            </div>
          </div>

          <button
            type="submit"
            className="btn btn-primary btn-lg auth-submit-btn"
            disabled={submitting || isAuthMisconfiguredInProd}
          >
            {submitting ? (
              <>
                <Loader2 size={16} className="chat-spin-icon" />
                <span>Signing in…</span>
              </>
            ) : (
              <span>Sign In</span>
            )}
          </button>
        </form>

        <div className="auth-footnote">
          <span>
            Don&apos;t have an account?{' '}
            <Link to="/signup" state={location.state} className="auth-switch-link">
              Create one
            </Link>
          </span>
        </div>
      </main>
    </div>
  );
}
