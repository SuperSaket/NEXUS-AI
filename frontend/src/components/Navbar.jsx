import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Menu, Moon, Sparkles, Sun, X } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useTheme } from '../context/ThemeContext';

/**
 * Minimal top navigation bar used on the public Landing page.
 */
export default function Navbar() {
  const { isAuthenticated, isAuthRequired } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const [mobileOpen, setMobileOpen] = useState(false);

  const primaryCtaPath = isAuthRequired && !isAuthenticated ? '/login' : '/dashboard';
  const primaryCtaLabel = isAuthRequired && !isAuthenticated ? 'Sign In' : 'Get Started';

  const handleAnchorClick = (event, targetId) => {
    event.preventDefault();
    setMobileOpen(false);
    const el = document.getElementById(targetId);
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  };

  return (
    <header className="landing-nav">
      <div className="landing-nav-inner">
        <Link to="/" className="brand-mark" aria-label="NEXUS AI Home">
          <span className="brand-icon">
            <Sparkles size={15} strokeWidth={2} />
          </span>
          <span>NEXUS AI</span>
        </Link>

        <nav className="landing-nav-links" aria-label="Primary navigation">
          <a
            href="#features"
            className="landing-nav-link"
            onClick={(e) => handleAnchorClick(e, 'features')}
          >
            Features
          </a>
          <a
            href="#answers"
            className="landing-nav-link"
            onClick={(e) => handleAnchorClick(e, 'answers')}
          >
            Answers
          </a>
          <a
            href="#multi-doc"
            className="landing-nav-link"
            onClick={(e) => handleAnchorClick(e, 'multi-doc')}
          >
            Library
          </a>
          <a
            href="#confidence"
            className="landing-nav-link"
            onClick={(e) => handleAnchorClick(e, 'confidence')}
          >
            Trust
          </a>
          <Link to="/dashboard" className="landing-nav-link">
            Open App
          </Link>
        </nav>

        <div className="landing-nav-actions">
          <button
            type="button"
            className="icon-btn"
            onClick={toggleTheme}
            aria-label={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`}
            title={`Switch to ${theme === 'light' ? 'dark' : 'light'} mode`}
          >
            {theme === 'light' ? <Moon size={17} /> : <Sun size={17} />}
          </button>

          <Link to={primaryCtaPath} className="btn btn-primary btn-sm">
            {primaryCtaLabel}
          </Link>

          <button
            type="button"
            className="icon-btn mobile-menu-toggle"
            onClick={() => setMobileOpen((prev) => !prev)}
            aria-label="Toggle navigation menu"
            aria-expanded={mobileOpen}
          >
            {mobileOpen ? <X size={19} /> : <Menu size={19} />}
          </button>
        </div>
      </div>

      <div className={`mobile-nav-drawer ${mobileOpen ? 'open' : ''}`}>
        <a
          href="#features"
          className="landing-nav-link"
          onClick={(e) => handleAnchorClick(e, 'features')}
        >
          Features
        </a>
        <a
          href="#answers"
          className="landing-nav-link"
          onClick={(e) => handleAnchorClick(e, 'answers')}
        >
          Answers
        </a>
        <a
          href="#multi-doc"
          className="landing-nav-link"
          onClick={(e) => handleAnchorClick(e, 'multi-doc')}
        >
          Library
        </a>
        <a
          href="#confidence"
          className="landing-nav-link"
          onClick={(e) => handleAnchorClick(e, 'confidence')}
        >
          Trust
        </a>
        <Link
          to="/dashboard"
          className="landing-nav-link"
          onClick={() => setMobileOpen(false)}
        >
          Open Workspace
        </Link>
      </div>
    </header>
  );
}
