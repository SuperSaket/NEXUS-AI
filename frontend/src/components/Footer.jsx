import { Link } from 'react-router-dom';
import { Sparkles } from 'lucide-react';

/**
 * Editorial minimal footer for the Landing page.
 */
export default function Footer() {
  return (
    <footer className="site-footer">
      <div className="footer-inner">
        <div className="footer-top">
          <div>
            <Link to="/" className="brand-mark">
              <span className="brand-icon">
                <Sparkles size={15} strokeWidth={2} />
              </span>
              <span>NEXUS AI</span>
            </Link>
            <p className="footer-tagline">
              An intelligent document research companion designed for clarity,
              grounded answers, and calm focused reading.
            </p>
          </div>

          <div className="footer-links">
            <div>
              <div className="footer-col-title">Workspace</div>
              <ul className="footer-col-list">
                <li>
                  <Link to="/dashboard">Overview</Link>
                </li>
                <li>
                  <Link to="/chat">Chat Assistant</Link>
                </li>
                <li>
                  <Link to="/documents">Document Library</Link>
                </li>
                <li>
                  <Link to="/settings">Settings</Link>
                </li>
              </ul>
            </div>

            <div>
              <div className="footer-col-title">Project</div>
              <ul className="footer-col-list">
                <li>
                  <a href="#features">Capabilities</a>
                </li>
                <li>
                  <a href="#confidence">Citations</a>
                </li>
                <li>
                  <Link to="/settings">Roadmap (Phase 1–9)</Link>
                </li>
              </ul>
            </div>
          </div>
        </div>

        <div className="footer-bottom">
          <span>© 2026 NEXUS AI. Grounded Document Research Assistant.</span>
          <span>Powered by FastAPI · Gemini · ChromaDB · PyMuPDF</span>
        </div>
      </div>
    </footer>
  );
}
