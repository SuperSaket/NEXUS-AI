import { useCallback, useRef, useState } from 'react';
import { useAppContext } from '../context/AppContext';
import { sendChatMessage } from '../services/api';

/**
 * Formats a conversation as a clean downloadable Markdown document.
 */
export function buildConversationMarkdown(conversation) {
  if (!conversation) return '';
  const lines = [
    `# ${conversation.title || 'NEXUS AI Research Chat'}`,
    '',
    `Exported: ${new Date().toISOString()}`,
    '',
    '---',
    '',
  ];

  (conversation.messages || []).forEach((msg) => {
    const roleLabel = msg.role === 'user' ? '## You' : '## NEXUS AI';
    lines.push(roleLabel, '', msg.content || '', '');
    if (msg.sources && msg.sources.length > 0) {
      lines.push('### Sources', '');
      msg.sources.forEach((src) => {
        const pct =
          typeof src.relevance === 'number'
            ? ` (${Math.round(src.relevance * 100)}% relevance)`
            : '';
        lines.push(`- **${src.documentName}**, p. ${src.page}${pct}`);
        if (src.excerpt) {
          lines.push(`  > ${src.excerpt}`);
        }
      });
      lines.push('');
    }
    lines.push('---', '');
  });

  return lines.join('\n');
}

export function downloadConversationMarkdown(conversation) {
  if (!conversation || !(conversation.messages || []).length) return;
  const content = buildConversationMarkdown(conversation);
  const blob = new Blob([content], { type: 'text/markdown;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const safeSlug = (conversation.title || 'nexus-chat')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '')
    .slice(0, 48);

  const link = document.createElement('a');
  link.href = url;
  link.download = `${safeSlug || 'nexus-chat'}.md`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

/**
 * Custom hook managing conversations, renaming, export, cancellation,
 * retry, and live RAG queries to POST /api/chat.
 */
export function useChat() {
  const {
    conversations,
    setConversations,
    activeConversationId,
    setActiveConversationId,
    focusedDocumentId,
    setFocusedDocumentId,
    selectedDocumentIds,
    setSelectedDocumentIds,
    logActivity,
  } = useAppContext();

  const [isSending, setIsSending] = useState(false);
  const [chatError, setChatError] = useState('');
  const abortControllerRef = useRef(null);

  const activeConversation =
    conversations.find((c) => c.id === activeConversationId) || null;

  const createNewConversation = useCallback(
    (focusDocOrIds = null) => {
      const newId = `conv-${Date.now()}`;
      const newConversation = {
        id: newId,
        title: 'New research chat',
        updatedAt: new Date().toISOString(),
        messages: [],
      };
      setConversations((prev) => [newConversation, ...prev]);
      setActiveConversationId(newId);

      if (Array.isArray(focusDocOrIds)) {
        setSelectedDocumentIds(focusDocOrIds);
        setFocusedDocumentId(focusDocOrIds.length === 1 ? focusDocOrIds[0] : null);
      } else if (focusDocOrIds) {
        setSelectedDocumentIds([focusDocOrIds]);
        setFocusedDocumentId(focusDocOrIds);
      } else {
        setSelectedDocumentIds([]);
        setFocusedDocumentId(null);
      }

      setChatError('');
      return newId;
    },
    [setConversations, setActiveConversationId, setFocusedDocumentId, setSelectedDocumentIds]
  );

  const toggleSelectedDocument = useCallback(
    (docId) => {
      setSelectedDocumentIds((prev) => {
        const next = prev.includes(docId)
          ? prev.filter((id) => id !== docId)
          : [...prev, docId];
        setFocusedDocumentId(next.length === 1 ? next[0] : null);
        return next;
      });
    },
    [setSelectedDocumentIds, setFocusedDocumentId]
  );

  const clearSelectedDocuments = useCallback(() => {
    setSelectedDocumentIds([]);
    setFocusedDocumentId(null);
  }, [setSelectedDocumentIds, setFocusedDocumentId]);

  const renameConversation = useCallback(
    (conversationId, rawTitle) => {
      const cleaned = (rawTitle || '').trim();
      if (!cleaned) return;
      setConversations((prev) =>
        prev.map((c) =>
          c.id === conversationId ? { ...c, title: cleaned.slice(0, 80) } : c
        )
      );
    },
    [setConversations]
  );

  const deleteConversation = useCallback(
    (conversationId) => {
      setConversations((prev) => {
        const remaining = prev.filter((c) => c.id !== conversationId);
        if (activeConversationId === conversationId) {
          setActiveConversationId(remaining[0]?.id || null);
        }
        return remaining;
      });
    },
    [activeConversationId, setConversations, setActiveConversationId]
  );

  const cancelActiveRequest = useCallback(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
  }, []);

  const executeQuery = useCallback(
    async (targetId, question) => {
      const controller = new AbortController();
      abortControllerRef.current = controller;
      setIsSending(true);
      setChatError('');

      try {
        const activeIds =
          selectedDocumentIds.length > 0
            ? selectedDocumentIds
            : focusedDocumentId
            ? [focusedDocumentId]
            : null;

        const reply = await sendChatMessage({
          question,
          documentId: activeIds && activeIds.length === 1 ? activeIds[0] : null,
          documentIds: activeIds && activeIds.length > 1 ? activeIds : null,
          topK: 5,
          signal: controller.signal,
        });

        setConversations((prev) =>
          prev.map((conv) =>
            conv.id === targetId
              ? {
                  ...conv,
                  updatedAt: reply.timestamp,
                  messages: [...conv.messages, reply],
                }
              : conv
          )
        );

        logActivity(
          'chat',
          `Asked: “${question.slice(0, 38)}${question.length > 38 ? '…' : ''}”`,
          reply.sources.length > 0
            ? `${reply.sources.length} source page${reply.sources.length === 1 ? '' : 's'} cited`
            : reply.status === 'not_found'
            ? 'Not found in documents'
            : reply.status
        );
      } catch (err) {
        if (err?.name === 'AbortError') {
          setChatError('Generation stopped.');
          return;
        }
        const errMsg = err.message || 'Unable to generate an answer from the backend.';
        setChatError(errMsg);
        const errorMessage = {
          id: `msg-err-${Date.now()}`,
          role: 'assistant',
          isError: true,
          status: 'error',
          retryPrompt: question,
          content: errMsg,
          timestamp: new Date().toISOString(),
          sources: [],
        };
        setConversations((prev) =>
          prev.map((conv) =>
            conv.id === targetId
              ? {
                  ...conv,
                  updatedAt: errorMessage.timestamp,
                  messages: [...conv.messages, errorMessage],
                }
              : conv
          )
        );
      } finally {
        if (abortControllerRef.current === controller) {
          abortControllerRef.current = null;
        }
        setIsSending(false);
      }
    },
    [focusedDocumentId, selectedDocumentIds, setConversations, logActivity]
  );

  const sendMessage = useCallback(
    async (rawText) => {
      const question = rawText.trim();
      if (!question || isSending) return null;

      let targetId = activeConversationId;
      const now = new Date().toISOString();

      if (!targetId || !conversations.some((c) => c.id === targetId)) {
        targetId = `conv-${Date.now()}`;
        const fresh = {
          id: targetId,
          title: question.slice(0, 44) + (question.length > 44 ? '…' : ''),
          updatedAt: now,
          messages: [],
        };
        setConversations((prev) => [fresh, ...prev]);
        setActiveConversationId(targetId);
      }

      const userMessage = {
        id: `msg-user-${Date.now()}`,
        role: 'user',
        content: question,
        timestamp: now,
      };

      setConversations((prev) =>
        prev.map((conv) => {
          if (conv.id !== targetId) return conv;
          const isFirst = conv.messages.length === 0;
          return {
            ...conv,
            title: isFirst
              ? question.slice(0, 44) + (question.length > 44 ? '…' : '')
              : conv.title,
            updatedAt: now,
            messages: [...conv.messages, userMessage],
          };
        })
      );

      await executeQuery(targetId, question);
      return targetId;
    },
    [isSending, activeConversationId, conversations, setConversations, setActiveConversationId, executeQuery]
  );

  const retryMessage = useCallback(
    async (messageId) => {
      if (!activeConversation || isSending) return;
      const idx = activeConversation.messages.findIndex((m) => m.id === messageId);
      if (idx === -1) return;
      const targetMsg = activeConversation.messages[idx];
      const promptToRetry =
        targetMsg.retryPrompt ||
        activeConversation.messages
          .slice(0, idx)
          .reverse()
          .find((m) => m.role === 'user')?.content;

      if (!promptToRetry) return;

      // Remove the failed error message before re-running
      setConversations((prev) =>
        prev.map((conv) =>
          conv.id === activeConversation.id
            ? {
                ...conv,
                messages: conv.messages.filter((m) => m.id !== messageId),
              }
            : conv
        )
      );
      await executeQuery(activeConversation.id, promptToRetry);
    },
    [activeConversation, isSending, setConversations, executeQuery]
  );

  return {
    conversations,
    activeConversation,
    activeConversationId,
    setActiveConversationId,
    focusedDocumentId,
    setFocusedDocumentId,
    selectedDocumentIds,
    setSelectedDocumentIds,
    toggleSelectedDocument,
    clearSelectedDocuments,
    isSending,
    chatError,
    setChatError,
    createNewConversation,
    renameConversation,
    deleteConversation,
    cancelActiveRequest,
    sendMessage,
    retryMessage,
    exportActiveConversation: () => downloadConversationMarkdown(activeConversation),
  };
}
