import { useEffect, useState } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  Eye,
  EyeOff,
  Loader2,
  Moon,
  Sparkles,
  Sun,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useTheme } from '../context/ThemeContext';
import { getSafeRedirectPath } from './Login';

/**
 * Public email/password account registration page backed by Supabase Auth signUp().
 * Supports both immediate login and email-confirmation-pending Supabase configurations.
 */
export default function Signup() {
  const navigate = useNavigate();
  const location = useLocation();
  const { theme, toggleTheme } = useTheme();
  const {
    authLoading,
    isAuthenticated,
    isAuthMisconfiguredInProd,
    isAuthRequired,
    signUpWithPassword,
  } = useAuth();

  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [confirmationEmail, setConfirmationEmail] = useState('');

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
      setError('Please enter your email address and a password.');
      return;
    }
    if (password.length < 6) {
      setError('Password must be at least 6 characters long.');
      return;
    }
    if (password !== confirmPassword) {
      setError('Passwords do not match.');
      return;
    }

    setSubmitting(true);
    setError('');
    setConfirmationEmail('');
    try {
      const result = await signUpWithPassword(cleanedEmail, password, fullName);
      if (result?.needsEmailConfirmation) {
        setConfirmationEmail(cleanedEmail);
        setPassword('');
        setConfirmPassword('');
      } else if (result?.session) {
        navigate(redirectTarget, { replace: true });
      }
    } catch (err) {
      setError(err.message || 'Unable to create your account. Please try again.');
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

        <h1 className="auth-title">Create your account</h1>
        <p className="auth-subtitle">
          Sign up with email and password for your own private document library and chat
          history.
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

        {error && (
          <div role="alert" className="alert-banner alert-danger" style={{ marginBottom: 18 }}>
            <span className="alert-content">
              <AlertCircle size={16} style={{ flexShrink: 0 }} />
              <span>{error}</span>
            </span>
          </div>
        )}

        {confirmationEmail ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <div role="status" className="alert-banner alert-success">
              <span className="alert-content">
                <CheckCircle2 size={16} style={{ flexShrink: 0 }} />
                <span>
                  Account created! Check <strong>{confirmationEmail}</strong> to confirm your
                  email address, then sign in.
                </span>
              </span>
            </div>
            <Link
              to="/login"
              state={location.state}
              className="btn btn-primary btn-lg auth-submit-btn"
            >
              Go to Sign In
            </Link>
          </div>
        ) : (
          <form className="auth-form" onSubmit={handleSubmit} noValidate>
            <div className="field-group">
              <label htmlFor="signup-name" className="field-label">
                Full name <span style={{ color: 'var(--text-tertiary)', fontWeight: 400 }}>(optional)</span>
              </label>
              <input
                id="signup-name"
                type="text"
                autoComplete="name"
                className="field-input"
                placeholder="Your name"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                disabled={submitting || isAuthMisconfiguredInProd}
              />
            </div>

            <div className="field-group">
              <label htmlFor="signup-email" className="field-label">
                Email address
              </label>
              <input
                id="signup-email"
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
              <label htmlFor="signup-password" className="field-label">
                Password
              </label>
              <div className="auth-password-wrap">
                <input
                  id="signup-password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="new-password"
                  className="field-input auth-password-input"
                  placeholder="At least 6 characters"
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

            <div className="field-group">
              <label htmlFor="signup-confirm-password" className="field-label">
                Confirm password
              </label>
              <input
                id="signup-confirm-password"
                type={showPassword ? 'text' : 'password'}
                autoComplete="new-password"
                className="field-input"
                placeholder="Re-enter your password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                disabled={submitting || isAuthMisconfiguredInProd}
                required
              />
            </div>

            <button
              type="submit"
              className="btn btn-primary btn-lg auth-submit-btn"
              disabled={submitting || isAuthMisconfiguredInProd}
            >
              {submitting ? (
                <>
                  <Loader2 size={16} className="chat-spin-icon" />
                  <span>Creating account…</span>
                </>
              ) : (
                <span>Create Account</span>
              )}
            </button>
          </form>
        )}

        <div className="auth-footnote">
          <span>
            Already have an account?{' '}
            <Link to="/login" state={location.state} className="auth-switch-link">
              Sign in
            </Link>
          </span>
        </div>
      </main>
    </div>
  );
}
