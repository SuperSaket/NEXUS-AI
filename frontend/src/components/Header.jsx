import { Menu, Moon, Sun } from 'lucide-react';
import { useTheme } from '../context/ThemeContext';
import { useAppContext } from '../context/AppContext';

/**
 * Sticky top header inside the workspace layout showing real backend status.
 */
export default function Header({ title, onMenuClick, actions = null }) {
  const { theme, toggleTheme } = useTheme();
  const { backendHealth } = useAppContext();

  let statusLabel = 'Checking…';
  let statusClass = 'pill-neutral';

  if (!backendHealth.checking) {
    if (backendHealth.connected && backendHealth.geminiConfigured) {
      statusLabel = 'Live RAG';
      statusClass = 'pill-success';
    } else if (backendHealth.connected) {
      statusLabel = 'API Connected';
      statusClass = 'pill-warning';
    } else {
      statusLabel = 'Backend Offline';
      statusClass = 'pill-warning';
    }
  }

  return (
    <header className="app-header">
      <div className="app-header-left">
        <button
          type="button"
          className="icon-btn header-menu-btn"
          onClick={onMenuClick}
          aria-label="Open navigation menu"
        >
          <Menu size={19} />
        </button>
        <h1 className="app-header-title">{title}</h1>
        <span
          className={`pill ${statusClass}`}
          title={
            backendHealth.connected
              ? `Model: ${backendHealth.geminiModel || 'not configured'}`
              : backendHealth.error
          }
        >
          {statusLabel}
        </span>
      </div>

      <div className="app-header-right">
        {actions}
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
    </header>
  );
}
