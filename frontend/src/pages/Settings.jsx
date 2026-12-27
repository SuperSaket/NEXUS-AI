import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Check, LogOut, Moon, RotateCcw, Shield, Sun } from 'lucide-react';
import MainLayout from '../layouts/MainLayout';
import { useAppContext } from '../context/AppContext';
import { useAuth } from '../context/AuthContext';
import { useTheme } from '../context/ThemeContext';
import { ROADMAP_PHASES } from '../data/mockData';
import { API_BASE_URL } from '../services/api';

/**
 * Settings page covering Profile, Light/Dark Appearance, backend status,
 * and Phase 1–9 roadmap transparency.
 */
export default function Settings() {
  const navigate = useNavigate();
  const { profile, setProfile, backendHealth, resetLocalWorkspace } = useAppContext();
  const { user, isAuthenticated, signOut } = useAuth();
  const { theme, setTheme } = useTheme();

  const [formState, setFormState] = useState(profile);
  const [savedNotice, setSavedNotice] = useState(false);

  useEffect(() => {
    setFormState(profile);
  }, [profile]);

  const handleSaveProfile = (event) => {
    event.preventDefault();
    setProfile({
      name: formState.name.trim() || 'Alex Morgan',
      role: formState.role.trim() || 'Researcher',
      email: user?.email || formState.email.trim() || 'alex.morgan@research.local',
      workspaceName: formState.workspaceName.trim() || 'Personal Research Library',
    });
    setSavedNotice(true);
    setTimeout(() => setSavedNotice(false), 2400);
  };

  const handleReset = () => {
    resetLocalWorkspace();
    setSavedNotice(false);
  };

  const handleSignOut = async () => {
    await signOut();
    navigate('/login', { replace: true });
  };

  return (
    <MainLayout title="Settings">
      <div className="page-container fade-up">
        <div className="page-hero">
          <div>
            <h2 className="page-title">Settings</h2>
            <p className="page-subtitle">
              Manage your profile, workspace appearance, and view RAG backend status.
            </p>
          </div>
        </div>

        <div className="settings-stack">
          {/* Profile Settings */}
          <section className="section-panel">
            <div className="section-panel-header">
              <h3 className="section-panel-title">Profile</h3>
              {savedNotice && (
                <span className="pill pill-success">
                  <Check size={12} /> Saved
                </span>
              )}
            </div>

            <form onSubmit={handleSaveProfile} style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
              <div className="form-grid">
                <div className="field-group">
                  <label htmlFor="profile-name" className="field-label">
                    Full Name
                  </label>
                  <input
                    id="profile-name"
                    type="text"
                    className="field-input"
                    value={formState.name}
                    onChange={(e) => setFormState({ ...formState, name: e.target.value })}
                  />
                </div>

                <div className="field-group">
                  <label htmlFor="profile-role" className="field-label">
                    Role / Title
                  </label>
                  <input
                    id="profile-role"
                    type="text"
                    className="field-input"
                    value={formState.role}
                    onChange={(e) => setFormState({ ...formState, role: e.target.value })}
                  />
                </div>

                <div className="field-group">
                  <label htmlFor="profile-email" className="field-label">
                    Email Address
                  </label>
                  <input
                    id="profile-email"
                    type="email"
                    className="field-input"
                    value={user?.email || formState.email}
                    readOnly={isAuthenticated}
                    onChange={(e) => setFormState({ ...formState, email: e.target.value })}
                  />
                </div>

                <div className="field-group">
                  <label htmlFor="profile-workspace" className="field-label">
                    Workspace Name
                  </label>
                  <input
                    id="profile-workspace"
                    type="text"
                    className="field-input"
                    value={formState.workspaceName}
                    onChange={(e) =>
                      setFormState({ ...formState, workspaceName: e.target.value })
                    }
                  />
                </div>
              </div>

              <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                <button type="submit" className="btn btn-primary btn-sm">
                  Save Profile
                </button>
              </div>
            </form>
          </section>

          {/* Account & Session */}
          {isAuthenticated && (
            <section className="section-panel">
              <div className="section-panel-header">
                <h3 className="section-panel-title">Account & Session</h3>
                <span className="pill pill-success">
                  <Shield size={12} /> Signed In
                </span>
              </div>

              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 12,
                  flexWrap: 'wrap',
                }}
              >
                <div>
                  <div style={{ fontSize: 14, fontWeight: 500, color: 'var(--text-primary)' }}>
                    {user?.email}
                  </div>
                  <div style={{ fontSize: 12.5, color: 'var(--text-tertiary)', marginTop: 2 }}>
                    Chat history and preferences are isolated to this account on this browser.
                  </div>
                </div>
                <button type="button" className="btn btn-secondary btn-sm" onClick={handleSignOut}>
                  <LogOut size={14} />
                  <span>Sign Out</span>
                </button>
              </div>
            </section>
          )}

          {/* Appearance Settings */}
          <section className="section-panel">
            <div className="section-panel-header">
              <h3 className="section-panel-title">Appearance</h3>
              <span className="pill pill-neutral">
                {theme === 'light' ? 'Light Mode' : 'Dark Mode'}
              </span>
            </div>

            <div className="theme-choice-grid">
              <button
                type="button"
                className={`theme-choice ${theme === 'light' ? 'selected' : ''}`}
                onClick={() => setTheme('light')}
              >
                <div className="theme-choice-top">
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                    <Sun size={16} /> Light
                  </span>
                  {theme === 'light' && <Check size={16} style={{ color: 'var(--accent)' }} />}
                </div>
                <div className="theme-swatch light">
                  <div className="theme-swatch-bar" />
                  <div className="theme-swatch-line" />
                </div>
              </button>

              <button
                type="button"
                className={`theme-choice ${theme === 'dark' ? 'selected' : ''}`}
                onClick={() => setTheme('dark')}
              >
                <div className="theme-choice-top">
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                    <Moon size={16} /> Dark
                  </span>
                  {theme === 'dark' && <Check size={16} style={{ color: 'var(--accent)' }} />}
                </div>
                <div className="theme-swatch dark">
                  <div className="theme-swatch-bar" />
                  <div className="theme-swatch-line" />
                </div>
              </button>
            </div>
          </section>

          {/* About NEXUS AI */}
          <section className="section-panel">
            <div className="section-panel-header">
              <h3 className="section-panel-title">About NEXUS AI</h3>
              <span className={`pill ${backendHealth.connected ? 'pill-success' : 'pill-warning'}`}>
                {backendHealth.connected ? 'Phase 6 · Live RAG' : 'Backend Offline'}
              </span>
            </div>

            <p style={{ fontSize: 14, color: 'var(--text-secondary)', lineHeight: 1.65, marginBottom: 18 }}>
              Connected to FastAPI at <code>{API_BASE_URL}</code>
              {backendHealth.connected && backendHealth.geminiModel
                ? ` using model ${backendHealth.geminiModel}.`
                : '.'}{' '}
              API keys remain securely on the backend and are never exposed in frontend code.
            </p>

            <div className="roadmap-list">
              {ROADMAP_PHASES.map((item) => (
                <div key={item.phase} className="roadmap-row">
                  <div>
                    <span className="roadmap-phase">{item.phase}</span>
                    <span className="roadmap-title">{item.title}</span>
                  </div>
                  <span
                    className={`pill ${
                      item.status === 'Completed'
                        ? 'pill-success'
                        : item.status === 'Current'
                        ? 'pill-demo'
                        : 'pill-neutral'
                    }`}
                  >
                    {item.status}
                  </span>
                </div>
              ))}
            </div>

            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 12,
                flexWrap: 'wrap',
                marginTop: 22,
                paddingTop: 18,
                borderTop: '1px solid var(--border-subtle)',
              }}
            >
              <span style={{ fontSize: 13, color: 'var(--text-tertiary)' }}>
                Clears local browser chat history and profile settings (keeps backend PDFs safe).
              </span>
              <button type="button" className="btn btn-secondary btn-sm" onClick={handleReset}>
                <RotateCcw size={14} />
                <span>Clear Local History</span>
              </button>
            </div>
          </section>
        </div>
      </div>
    </MainLayout>
  );
}
