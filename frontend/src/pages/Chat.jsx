import { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { AlertCircle, CheckCircle2, Download, FileText, Plus, X } from 'lucide-react';
import MainLayout from '../layouts/MainLayout';
import ChatWindow from '../components/ChatWindow';
import ChatInput from '../components/ChatInput';
import PdfViewerModal from '../components/PdfViewerModal';
import { useAppContext } from '../context/AppContext';
import { useChat } from '../hooks/useChat';
import { useDocuments } from '../hooks/useDocuments';

/**
 * Full conversational research workspace connected to POST /api/chat
 * with URL-synced conversation IDs, export, cancellation, and retry.
 */
export default function Chat() {
  const { conversationId: routeConvId } = useParams();
  const navigate = useNavigate();
  const { documents, setSelectedDocumentIds } = useAppContext();
  const {
    uploadFiles,
    actionError: uploadError,
    actionNotice: uploadNotice,
    setActionError: setUploadError,
    setActionNotice: setUploadNotice,
  } = useDocuments();
  const {
    conversations,
    activeConversation,
    activeConversationId,
    setActiveConversationId,
    selectedDocumentIds,
    toggleSelectedDocument,
    clearSelectedDocuments,
    isSending,
    chatError,
    setChatError,
    createNewConversation,
    cancelActiveRequest,
    sendMessage,
    retryMessage,
    exportActiveConversation,
  } = useChat();

  // Keep active conversation synchronized with /chat/:conversationId URL param
  useEffect(() => {
    if (routeConvId && conversations.some((c) => c.id === routeConvId)) {
      if (activeConversationId !== routeConvId) {
        setActiveConversationId(routeConvId);
      }
    }
  }, [routeConvId, conversations, activeConversationId, setActiveConversationId]);

  const [viewerSource, setViewerSource] = useState(null);
  const [isUploadingInChat, setIsUploadingInChat] = useState(false);

  const indexedDocs = documents.filter((doc) => doc.status === 'indexed');
  const selectedDocuments = indexedDocs.filter((doc) =>
    selectedDocumentIds.includes(doc.id)
  );

  const headerTitle = activeConversation?.title || 'New Chat';
  const hasMessages = (activeConversation?.messages || []).length > 0;

  const handleNewChat = () => {
    const newId = createNewConversation(null);
    navigate(`/chat/${newId}`);
  };

  const handleSend = async (text) => {
    const convId = await sendMessage(text);
    if (convId && routeConvId !== convId) {
      navigate(`/chat/${convId}`, { replace: true });
    }
  };

  const handleChatUpload = async (fileList) => {
    setIsUploadingInChat(true);
    try {
      const result = await uploadFiles(fileList);
      if (result?.uploadedIds?.length > 0) {
        setSelectedDocumentIds((prev) => {
          const merged = [...prev];
          result.uploadedIds.forEach((id) => {
            if (!merged.includes(id)) merged.push(id);
          });
          return merged;
        });
      }
      return result;
    } finally {
      setIsUploadingInChat(false);
    }
  };

  return (
    <MainLayout
      title={headerTitle}
      headerActions={
        <>
          {hasMessages && (
            <button
              type="button"
              className="btn btn-subtle btn-sm"
              onClick={exportActiveConversation}
              title="Export conversation as Markdown"
            >
              <Download size={14} />
              <span>Export</span>
            </button>
          )}
          <button
            type="button"
            className="btn btn-subtle btn-sm"
            onClick={handleNewChat}
          >
            <Plus size={15} />
            <span>New Chat</span>
          </button>
        </>
      }
    >
      <div className="chat-page">
        {/* Multi-Document Scope Chip Bar */}
        <div className="chat-scope-bar">
          <div className="chat-scope-chips" role="group" aria-label="Select documents to search">
            <span className="chat-scope-label">
              <FileText size={13} style={{ color: 'var(--accent)', flexShrink: 0 }} />
              Scope:
            </span>
            <button
              type="button"
              className={`scope-toggle-chip ${selectedDocumentIds.length === 0 ? 'active' : ''}`}
              onClick={clearSelectedDocuments}
              aria-pressed={selectedDocumentIds.length === 0}
            >
              All ({indexedDocs.length})
            </button>
            {indexedDocs.map((doc) => {
              const active = selectedDocumentIds.includes(doc.id);
              return (
                <button
                  key={doc.id}
                  type="button"
                  className={`scope-toggle-chip ${active ? 'active' : ''}`}
                  onClick={() => toggleSelectedDocument(doc.id)}
                  aria-pressed={active}
                  title={`Toggle ${doc.name}`}
                >
                  {doc.name}
                </button>
              );
            })}
          </div>
        </div>

        {(chatError || uploadError) && (
          <div role="alert" className="alert-banner alert-banner-flat alert-danger">
            <span className="alert-content">
              <AlertCircle size={15} style={{ flexShrink: 0 }} />
              {uploadError || chatError}
            </span>
            <button
              type="button"
              className="icon-btn"
              onClick={() => {
                setChatError('');
                setUploadError('');
              }}
              aria-label="Dismiss error"
              style={{ width: 26, height: 26, color: 'inherit' }}
            >
              <X size={14} />
            </button>
          </div>
        )}

        {uploadNotice && (
          <div role="status" className="alert-banner alert-banner-flat alert-success">
            <span className="alert-content">
              <CheckCircle2 size={15} style={{ flexShrink: 0 }} />
              {uploadNotice}
            </span>
            <button
              type="button"
              className="icon-btn"
              onClick={() => setUploadNotice('')}
              aria-label="Dismiss message"
              style={{ width: 26, height: 26, color: 'inherit' }}
            >
              <X size={14} />
            </button>
          </div>
        )}

        <ChatWindow
          messages={activeConversation?.messages || []}
          documents={documents}
          isSending={isSending}
          onSelectSuggestion={handleSend}
          onStopGenerating={cancelActiveRequest}
          onRetryMessage={retryMessage}
          onOpenSource={(source) => setViewerSource(source)}
        />

        <ChatInput
          onSend={handleSend}
          onAttachFiles={handleChatUpload}
          disabled={isSending}
          isUploading={isUploadingInChat}
          selectedDocuments={selectedDocuments}
          onClearFocus={clearSelectedDocuments}
        />
      </div>

      <PdfViewerModal
        open={Boolean(viewerSource)}
        documentId={viewerSource?.documentId}
        filename={viewerSource?.documentName || 'Document.pdf'}
        initialPage={viewerSource?.page || 1}
        totalPages={
          documents.find((d) => d.id === viewerSource?.documentId)?.pages || null
        }
        excerpt={viewerSource?.excerpt || ''}
        onClose={() => setViewerSource(null)}
      />
    </MainLayout>
  );
}
