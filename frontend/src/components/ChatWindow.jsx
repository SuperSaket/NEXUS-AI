import { useEffect, useRef } from 'react';
import { FileText, Sparkles, Square } from 'lucide-react';
import { SUGGESTED_QUESTIONS } from '../data/mockData';
import ChatMessage from './ChatMessage';

/**
 * Scrollable conversation pane with empty-state welcome screen,
 * live loading state, Stop control, and retry forwarding.
 */
export default function ChatWindow({
  messages = [],
  documents = [],
  isSending = false,
  onSelectSuggestion,
  onStopGenerating = null,
  onRetryMessage = null,
  onOpenSource = null,
}) {
  const bottomRef = useRef(null);
  const indexedDocs = documents.filter((doc) => doc.status === 'indexed');

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages.length, isSending]);

  if (messages.length === 0 && !isSending) {
    return (
      <div className="chat-window">
        <div className="chat-welcome fade-up">
          <div className="chat-welcome-icon">
            <Sparkles size={20} strokeWidth={2} />
          </div>
          <h2 className="chat-welcome-title">What would you like to explore?</h2>
          <p className="chat-welcome-subtitle">
            Ask questions across your indexed PDFs. Answers are generated using ChromaDB
            retrieval and Google Gemini with real page citations.
          </p>

          {indexedDocs.length > 0 ? (
            <div className="chat-scope-row">
              {indexedDocs.slice(0, 3).map((doc) => (
                <span key={doc.id} className="scope-chip">
                  <FileText size={12} />
                  {doc.name}
                </span>
              ))}
              {indexedDocs.length > 3 && (
                <span className="scope-chip">+{indexedDocs.length - 3} more</span>
              )}
            </div>
          ) : (
            <div className="chat-scope-row">
              <span className="scope-chip">
                No indexed PDFs yet — upload & index one in My Documents
              </span>
            </div>
          )}

          <div className="suggested-grid">
            {SUGGESTED_QUESTIONS.map((item) => (
              <button
                key={item.title}
                type="button"
                className="suggested-card"
                onClick={() => onSelectSuggestion(item.prompt)}
              >
                <div className="suggested-card-title">{item.title}</div>
                <div className="suggested-card-prompt">{item.prompt}</div>
              </button>
            ))}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="chat-window">
      <div className="chat-thread">
        {messages.map((message) => (
          <ChatMessage
            key={message.id}
            message={message}
            onRetry={onRetryMessage}
            onOpenSource={onOpenSource}
          />
        ))}

        {isSending && (
          <div className="chat-message assistant">
            <div className="typing-indicator" role="status" aria-live="polite">
              <div className="typing-dots">
                <span />
                <span />
                <span />
              </div>
              <span>Searching documents & generating answer…</span>
              {onStopGenerating && (
                <button
                  type="button"
                  className="typing-stop-btn"
                  onClick={onStopGenerating}
                  aria-label="Stop generating"
                >
                  <Square size={10} fill="currentColor" />
                  <span>Stop</span>
                </button>
              )}
            </div>
          </div>
        )}

        <div ref={bottomRef} />
      </div>
    </div>
  );
}
