import { Link } from 'react-router-dom';
import {
  ArrowRight,
  ArrowUp,
  Check,
  FileSearch,
  FileText,
  Layers,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import Navbar from '../components/Navbar';
import Footer from '../components/Footer';

/**
 * Public Apple-inspired product landing page for NEXUS AI.
 */
export default function Landing() {
  const scrollToFeatures = () => {
    const el = document.getElementById('features');
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  return (
    <div className="landing-page">
      <Navbar />

      <main>
        {/* Hero */}
        <section className="hero-section fade-up">
          <div className="hero-eyebrow">
            <Sparkles size={14} strokeWidth={2} />
            <span>NEXUS AI</span>
          </div>

          <h1 className="hero-title">
            <span>Your documents.</span>
            <span className="hero-title-muted">A smarter way to think.</span>
          </h1>

          <p className="hero-subtitle">
            Meet your intelligent research companion. Upload documents, explore ideas
            and discover answers grounded in your knowledge.
          </p>

          <div className="hero-actions">
            <Link to="/dashboard" className="btn btn-primary btn-lg">
              <span>Get Started</span>
              <ArrowRight size={16} />
            </Link>
            <button
              type="button"
              className="btn btn-secondary btn-lg"
              onClick={scrollToFeatures}
            >
              Explore Features
            </button>
          </div>

          {/* Premium macOS-style Product Preview */}
          <div className="preview-frame" aria-label="Interactive preview of NEXUS AI chat interface">
            <div className="preview-topbar">
              <div className="window-dots" aria-hidden="true">
                <span className="window-dot" />
                <span className="window-dot" />
                <span className="window-dot" />
              </div>
              <span className="preview-window-title">NEXUS AI — Research Workspace</span>
              <span className="pill pill-demo">Preview</span>
            </div>

            <div className="preview-body">
              <div className="preview-sidebar">
                <div>
                  <div className="preview-sidebar-label">Library</div>
                  <div className="preview-doc-item active">
                    <FileText size={14} />
                    <span className="preview-doc-name">RAG Survey.pdf</span>
                  </div>
                  <div className="preview-doc-item">
                    <FileText size={14} />
                    <span className="preview-doc-name">Attention Paper.pdf</span>
                  </div>
                  <div className="preview-doc-item">
                    <FileText size={14} />
                    <span className="preview-doc-name">Design Notes.pdf</span>
                  </div>
                </div>
              </div>

              <div className="preview-chat">
                <div style={{ display: 'flex', flexDirection: 'column', gap: 22 }}>
                  <div className="preview-user-bubble">
                    Which chunking approach works best for complex research PDFs?
                  </div>

                  <div className="preview-ai-block">
                    <div className="preview-ai-header">
                      <span
                        className="brand-icon"
                        style={{ width: 20, height: 20, borderRadius: 6 }}
                      >
                        <Sparkles size={11} />
                      </span>
                      <span>NEXUS AI</span>
                    </div>

                    <p className="preview-ai-text">
                      Across your indexed papers, <strong>semantic boundary chunking</strong>{' '}
                      of 400–800 tokens with 10–15% overlap consistently improves recall on
                      multi-hop questions while preserving citation accuracy.
                    </p>

                    <div className="preview-citations">
                      <span className="preview-citation-chip">
                        <FileText size={12} />
                        RAG Survey.pdf · p. 11
                      </span>
                      <span className="preview-citation-chip">
                        <FileText size={12} />
                        Attention Paper.pdf · p. 6
                      </span>
                    </div>
                  </div>
                </div>

                <div className="preview-input-bar">
                  <span>Ask a follow-up question across your library…</span>
                  <span className="preview-send-dot" aria-hidden="true">
                    <ArrowUp size={14} />
                  </span>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Section 1 */}
        <section id="features" className="editorial-band alt">
          <div className="editorial-inner">
            <div className="editorial-copy">
              <div className="editorial-label">Document Comprehension</div>
              <h2 className="editorial-title">Understand every document.</h2>
              <p className="editorial-desc">
                Drop in dense research papers, technical reports, or policy PDFs. NEXUS AI
                organizes every file into a structured, readable workspace designed for deep
                focus.
              </p>
              <ul className="editorial-points">
                <li>
                  <Check size={16} className="editorial-point-icon" />
                  <span>Clean drag-and-drop PDF library</span>
                </li>
                <li>
                  <Check size={16} className="editorial-point-icon" />
                  <span>Instant status tracking and metadata preview</span>
                </li>
                <li>
                  <Check size={16} className="editorial-point-icon" />
                  <span>Ready for PyMuPDF extraction & semantic chunking</span>
                </li>
              </ul>
            </div>

            <div className="editorial-visual">
              <div className="visual-doc-stack">
                <div className="visual-row">
                  <div className="visual-row-left">
                    <div className="item-icon-box">
                      <FileText size={16} />
                    </div>
                    <div>
                      <div className="visual-row-title">Attention Is All You Need.pdf</div>
                      <div className="visual-row-meta">15 pages · 2.11 MB</div>
                    </div>
                  </div>
                  <span className="pill pill-success">Indexed</span>
                </div>
                <div className="visual-row">
                  <div className="visual-row-left">
                    <div className="item-icon-box">
                      <FileText size={16} />
                    </div>
                    <div>
                      <div className="visual-row-title">RAG Architecture Survey.pdf</div>
                      <div className="visual-row-meta">28 pages · 3.66 MB</div>
                    </div>
                  </div>
                  <span className="pill pill-success">Indexed</span>
                </div>
                <div className="visual-row">
                  <div className="visual-row-left">
                    <div className="item-icon-box">
                      <FileText size={16} />
                    </div>
                    <div>
                      <div className="visual-row-title">Typography & Layout Guide.pdf</div>
                      <div className="visual-row-meta">12 pages · 1.41 MB</div>
                    </div>
                  </div>
                  <span className="pill pill-warning">Ready</span>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Section 2 */}
        <section id="answers" className="editorial-band">
          <div className="editorial-inner reverse">
            <div className="editorial-copy">
              <div className="editorial-label">Instant Discovery</div>
              <h2 className="editorial-title">Find answers in seconds.</h2>
              <p className="editorial-desc">
                Move past manual scrolling and keyword hunting. Ask natural questions and
                receive calm, concise syntheses tailored to what you actually need to know.
              </p>
              <ul className="editorial-points">
                <li>
                  <Check size={16} className="editorial-point-icon" />
                  <span>Thoughtful suggested prompts to begin faster</span>
                </li>
                <li>
                  <Check size={16} className="editorial-point-icon" />
                  <span>Distraction-free editorial reading layout</span>
                </li>
                <li>
                  <Check size={16} className="editorial-point-icon" />
                  <span>Persistent conversation history across sessions</span>
                </li>
              </ul>
            </div>

            <div className="editorial-visual">
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 16 }}>
                <div className="item-icon-box" style={{ color: 'var(--accent)' }}>
                  <FileSearch size={17} />
                </div>
                <div>
                  <div className="visual-row-title">Question</div>
                  <div className="visual-row-meta">“Summarize the key trade-offs.”</div>
                </div>
              </div>
              <div className="visual-quote">
                Semantic chunking improves contextual continuity on multi-hop queries,
                whereas fixed-length windows keep preprocessing fast and predictable.
              </div>
              <div className="visual-metric-pair">
                <div className="visual-metric">
                  <div className="visual-metric-value">0.94</div>
                  <div className="visual-metric-label">Sample relevance score</div>
                </div>
                <div className="visual-metric">
                  <div className="visual-metric-value">p. 11</div>
                  <div className="visual-metric-label">Direct page citation</div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Section 3 */}
        <section id="multi-doc" className="editorial-band alt">
          <div className="editorial-inner">
            <div className="editorial-copy">
              <div className="editorial-label">Cross-Document Intelligence</div>
              <h2 className="editorial-title">Explore multiple documents.</h2>
              <p className="editorial-desc">
                Connect ideas spread across dozens of PDFs. Compare methodologies, reconcile
                findings, and synthesize briefs from your entire knowledge base at once.
              </p>
              <ul className="editorial-points">
                <li>
                  <Check size={16} className="editorial-point-icon" />
                  <span>Ask across your full library or focus on a single PDF</span>
                </li>
                <li>
                  <Check size={16} className="editorial-point-icon" />
                  <span>Clean side-by-side citation references</span>
                </li>
                <li>
                  <Check size={16} className="editorial-point-icon" />
                  <span>Designed for upcoming ChromaDB vector retrieval</span>
                </li>
              </ul>
            </div>

            <div className="editorial-visual">
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 18 }}>
                <div className="item-icon-box" style={{ color: 'var(--accent)' }}>
                  <Layers size={17} />
                </div>
                <div className="visual-row-title">Multi-Document Synthesis</div>
              </div>
              <div className="visual-doc-stack">
                <div className="visual-row">
                  <span className="visual-row-title">Source A · Architecture Paper</span>
                  <span className="visual-row-meta">Matched section 3.2</span>
                </div>
                <div className="visual-row">
                  <span className="visual-row-title">Source B · RAG Survey</span>
                  <span className="visual-row-meta">Matched section 4.1</span>
                </div>
                <div className="visual-row">
                  <span className="visual-row-title">Source C · Design Notes</span>
                  <span className="visual-row-meta">Matched section 2.4</span>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Section 4 */}
        <section id="confidence" className="editorial-band">
          <div className="editorial-inner reverse">
            <div className="editorial-copy">
              <div className="editorial-label">Grounded Verification</div>
              <h2 className="editorial-title">Research with confidence.</h2>
              <p className="editorial-desc">
                Every claim belongs to a source. NEXUS AI pairs answers with expandable
                source cards so you can inspect the supporting excerpt and page number before
                relying on it.
              </p>
              <ul className="editorial-points">
                <li>
                  <Check size={16} className="editorial-point-icon" />
                  <span>Expandable source excerpts below assistant replies</span>
                </li>
                <li>
                  <Check size={16} className="editorial-point-icon" />
                  <span>Transparent Demo Mode labeling in Phase 1</span>
                </li>
                <li>
                  <Check size={16} className="editorial-point-icon" />
                  <span>Built to pair with Google Gemini & RAG verification</span>
                </li>
              </ul>
            </div>

            <div className="editorial-visual">
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 16 }}>
                <div className="item-icon-box" style={{ color: 'var(--status-success)' }}>
                  <ShieldCheck size={18} />
                </div>
                <div>
                  <div className="visual-row-title">Transparent Grounding</div>
                  <div className="visual-row-meta">Inspect exact excerpts anytime</div>
                </div>
              </div>
              <div className="visual-quote">
                “Segments of 400–800 tokens with semantic boundary awareness consistently
                outperform fixed character windows on multi-hop queries.”
              </div>
              <div className="visual-row-meta">
                Cited from Retrieval-Augmented Generation Survey.pdf · Page 11
              </div>
            </div>
          </div>
        </section>

        {/* Closing CTA */}
        <section className="cta-band">
          <h2 className="cta-title">Ready to explore your library?</h2>
          <p className="cta-subtitle">
            Open the Phase 1 workspace to upload PDFs, test conversational flows, and switch
            between light and dark macOS appearances.
          </p>
          <div style={{ display: 'flex', justifyContent: 'center', gap: 14, flexWrap: 'wrap' }}>
            <Link to="/dashboard" className="btn btn-primary btn-lg">
              <span>Launch Workspace</span>
              <ArrowRight size={16} />
            </Link>
            <Link to="/chat" className="btn btn-secondary btn-lg">
              Open Chat
            </Link>
          </div>
        </section>
      </main>

      <Footer />
    </div>
  );
}
