import { useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import remarkMath from 'remark-math';
import rehypeKatex from 'rehype-katex';
import { AlertCircle, Check, Copy, RotateCcw, Sparkles } from 'lucide-react';
import SourceCitation from './SourceCitation';

const REMARK_PLUGINS = [remarkGfm, remarkMath];
const REHYPE_PLUGINS = [
  [
    rehypeKatex,
    {
      throwOnError: false,
      strict: false,
      errorColor: 'var(--status-warning)',
    },
  ],
];

function formatTime(isoString) {
  if (!isoString) return '';
  try {
    return new Date(isoString).toLocaleTimeString([], {
      hour: '2-digit',
      minute: '2-digit',
    });
  } catch {
    return '';
  }
}

/**
 * Normalizes alternate LaTeX delimiters (\[...\] / \(...\)) and legacy "• "
 * bullets into standard Markdown/math syntax without touching code blocks.
 */
function preprocessMarkdown(raw) {
  if (!raw) return '';
  // Split around fenced code blocks and inline code so code samples stay untouched.
  const segments = raw.split(/(```[\s\S]*?```|`[^`\n]+`)/g);
  return segments
    .map((segment, idx) => {
      if (idx % 2 === 1) return segment;
      return segment
        .replace(/\\\[([\s\S]*?)\\\]/g, (_m, expr) => `\n$$\n${expr.trim()}\n$$\n`)
        .replace(/\\\(([\s\S]*?)\\\)/g, (_m, expr) => `$${expr.trim()}$`)
        // Promote single-line $$...$$ equations into block display math
        .replace(/\$\$([^\n]+?)\$\$/g, (_m, expr) => `\n$$\n${expr.trim()}\n$$\n`)
        .replace(/^(\s*)•\s+/gm, '$1- ');
    })
    .join('');
}

const MARKDOWN_COMPONENTS = {
  a: ({ href, children, ...props }) => (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className="msg-inline-link"
      {...props}
    >
      {children}
    </a>
  ),
  table: ({ children, ...props }) => (
    <div className="msg-table-wrap">
      <table {...props}>{children}</table>
    </div>
  ),
};

/**
 * Displays a single user or assistant message with safe Markdown & KaTeX math.
 */
export default function ChatMessage({ message, onRetry = null, onOpenSource = null }) {
  const [copied, setCopied] = useState(false);
  const isUser = message.role === 'user';

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(message.content || '');
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard may be unavailable in non-secure contexts
    }
  };

  if (isUser) {
    return (
      <div className="chat-message user">
        <div className="message-user-bubble">{message.content}</div>
        <span className="message-meta-time">{formatTime(message.timestamp)}</span>
      </div>
    );
  }

  let badgeLabel = null;
  let badgeClass = 'pill-neutral';

  if (message.isError || message.status === 'error') {
    badgeLabel = 'Error';
    badgeClass = 'pill-warning';
  } else if (message.status === 'not_found') {
    badgeLabel = 'Not in Documents';
    badgeClass = 'pill-neutral';
  } else if (message.status === 'no_documents' || message.status === 'no_context') {
    badgeLabel = 'No Indexed Context';
    badgeClass = 'pill-warning';
  } else if (message.status === 'success' && message.ragEnabled) {
    badgeLabel = 'Grounded';
    badgeClass = 'pill-success';
  }

  const processedContent = preprocessMarkdown(message.content);

  return (
    <article className="chat-message assistant">
      <div className="message-assistant-header">
        <span
          className="brand-icon"
          style={{ width: 22, height: 22, borderRadius: 6 }}
        >
          {message.isError ? (
            <AlertCircle size={12} strokeWidth={2} />
          ) : (
            <Sparkles size={12} strokeWidth={2} />
          )}
        </span>
        <span>NEXUS AI</span>
        {badgeLabel && <span className={`pill ${badgeClass}`}>{badgeLabel}</span>}
      </div>

      <div
        className="message-assistant-body"
        style={message.isError ? { color: 'var(--status-danger)' } : undefined}
      >
        <ReactMarkdown
          remarkPlugins={REMARK_PLUGINS}
          rehypePlugins={REHYPE_PLUGINS}
          components={MARKDOWN_COMPONENTS}
        >
          {processedContent}
        </ReactMarkdown>
      </div>

      {message.sources && message.sources.length > 0 && (
        <div className="sources-wrap">
          <div className="sources-label">
            Source References ({message.sources.length})
          </div>
          <div className="sources-grid">
            {message.sources.map((source) => (
              <SourceCitation
                key={source.id}
                source={source}
                onOpenSource={onOpenSource}
              />
            ))}
          </div>
        </div>
      )}

      <div className="message-meta-row">
        <span className="message-meta-time">
          {formatTime(message.timestamp)}
          {message.geminiModel && !message.isError ? ` · ${message.geminiModel}` : ''}
        </span>

        {!message.isError && (
          <button
            type="button"
            className="msg-action-btn"
            onClick={handleCopy}
            aria-label="Copy answer"
          >
            {copied ? <Check size={12} /> : <Copy size={12} />}
            <span>{copied ? 'Copied' : 'Copy'}</span>
          </button>
        )}

        {message.isError && onRetry && (
          <button
            type="button"
            className="msg-action-btn"
            onClick={() => onRetry(message.id)}
            aria-label="Retry question"
          >
            <RotateCcw size={12} />
            <span>Retry</span>
          </button>
        )}
      </div>
    </article>
  );
}
