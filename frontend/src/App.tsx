//App.tsx is the main file of the frontend - Responsible for rendering the UI and handling user interactions.
import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  ShieldCheck,
  LogOut,
  Loader2,
} from 'lucide-react';
import {
  askQuestion,
  deleteDocument,
  fetchHealth,
  fetchHistory,
  fetchMe,
  getStoredToken,
  listChatSessions,
  listDocuments,
  setStoredToken,
  summarizeDocument,
  type AuthUser,
  type ChatMessage,
  type ChatSession,
  type DocumentItem,
  type HealthResponse,
} from './api/client';
import { LoginView } from './components/LoginView';
import { DocumentUpload } from './components/DocumentUpload';
import { DocumentList } from './components/DocumentList';
import { DocumentAccessPanel } from './components/DocumentAccessPanel';
import { SummaryPanel } from './components/SummaryPanel';
import { ChatPanel } from './components/ChatPanel';
import { UserChatGPTView } from './components/UserChatGPTView';

export default function App() {
  // Authentication state
  const [authUser, setAuthUser] = useState<AuthUser | null>(null); ``
  const [authChecking, setAuthChecking] = useState(true);

  // Workspace data state
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<number | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);

  // Loading and error state for async operations
  const [globalError, setGlobalError] = useState<string | null>(null);
  const [summaryLoading, setSummaryLoading] = useState(false);
  const [summaryError, setSummaryError] = useState<string | null>(null);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [chatSending, setChatSending] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);

  // Derive currently selected document object
  const selectedDoc = documents.find((d) => d.id === selectedId) ?? null;

  // Fetch backend health status and document list
  const loadWorkspace = useCallback(async () => {
    try {
      const [healthRes, docsRes] = await Promise.all([
        fetchHealth(),
        listDocuments(),
      ]);
      setHealth(healthRes);
      setDocuments(docsRes);
      // Keep current selection if still valid, otherwise select newest doc
      setSelectedId((prev) =>
        prev && docsRes.some((d) => d.id === prev)
          ? prev
          : (docsRes[0]?.id ?? null)
      );
      setGlobalError(null);
    } catch (err) {
      setGlobalError(
        err instanceof Error
          ? err.message
          : 'Unable to reach backend API. Ensure FastAPI is running on port 8000.'
      );
    }
  }, []);

  // Restore saved JWT session on initial page load
  useEffect(() => {
    async function restoreSession() {
      const token = getStoredToken();
      if (!token) {
        setAuthChecking(false);
        return;
      }
      try {
        const me = await fetchMe();
        setAuthUser(me);
        await loadWorkspace();
      } catch {
        // Clear invalid/expired token
        setStoredToken(null);
        setAuthUser(null);
      } finally {
        setAuthChecking(false);
      }
    }
    restoreSession();
  }, [loadWorkspace]);

  // Load saved chat sessions and latest conversation whenever selected document changes
  useEffect(() => {
    if (!authUser || !selectedId) {
      setSessions([]);
      setActiveSessionId(null);
      setMessages([]);
      return;
    }

    let cancelled = false;
    async function loadSessionsAndLatest() {
      setHistoryLoading(true);
      setChatError(null);
      try {
        const docSessions = await listChatSessions(selectedId!);
        if (cancelled) return;
        setSessions(docSessions);
        const latestId = docSessions[0]?.id ?? null;
        setActiveSessionId(latestId);
        if (latestId) {
          const hist = await fetchHistory(selectedId!, latestId);
          if (!cancelled) setMessages(hist);
        } else {
          setMessages([]);
        }
      } catch (err) {
        if (!cancelled) {
          setChatError(
            err instanceof Error ? err.message : 'Failed to load chat history.'
          );
        }
      } finally {
        if (!cancelled) setHistoryLoading(false);
      }
    }

    loadSessionsAndLatest();
    return () => {
      cancelled = true;
    };
  }, [authUser, selectedId]);

  // Handle login success: store user and load workspace documents
  const handleLoggedIn = async (user: AuthUser) => {
    setAuthUser(user);
    setSelectedId(null);
    setMessages([]);
    await loadWorkspace();
  };

  // Clear JWT token and reset all in-memory state on sign out
  const handleLogout = () => {
    setStoredToken(null);
    setAuthUser(null);
    setDocuments([]);
    setSelectedId(null);
    setMessages([]);
    setGlobalError(null);
  };

  // Prepend newly uploaded document and select it
  const handleUploaded = (doc: DocumentItem) => {
    setDocuments((prev) => [doc, ...prev]);
    setSelectedId(doc.id);
    setSummaryError(null);
    setChatError(null);
  };

  // Delete document from backend and update local list
  const handleDelete = async (docId: number) => {
    try {
      await deleteDocument(docId);
      setDocuments((prev) => {
        const remaining = prev.filter((d) => d.id !== docId);
        if (selectedId === docId) {
          setSelectedId(remaining[0]?.id ?? null);
        }
        return remaining;
      });
    } catch (err) {
      setGlobalError(
        err instanceof Error ? err.message : 'Failed to delete document.'
      );
    }
  };

  // Generate (or regenerate) AI summary for selected document
  const handleGenerateSummary = async (force: boolean) => {
    if (!selectedDoc) return;
    setSummaryLoading(true);
    setSummaryError(null);
    try {
      const res = await summarizeDocument(selectedDoc.id, force);
      setDocuments((prev) =>
        prev.map((d) =>
          d.id === selectedDoc.id
            ? { ...d, summary: res.summary, has_summary: true }
            : d
        )
      );
    } catch (err) {
      setSummaryError(
        err instanceof Error ? err.message : 'Failed to generate summary.'
      );
    } finally {
      setSummaryLoading(false);
    }
  };

  // Send a question in the active session (or create a new session if activeSessionId is null)
  const handleAsk = async (question: string) => {
    if (!selectedDoc) return;
    setChatSending(true);
    setChatError(null);
    try {
      const res = await askQuestion(selectedDoc.id, question, activeSessionId);
      setMessages(res.history);
      if (activeSessionId !== res.session_id) {
        setActiveSessionId(res.session_id);
        const updatedSessions = await listChatSessions(selectedDoc.id);
        setSessions(updatedSessions);
      }
    } catch (err) {
      setChatError(
        err instanceof Error ? err.message : 'Failed to get AI response.'
      );
    } finally {
      setChatSending(false);
    }
  };

  // Switch to an older saved chat session from the sidebar
  const handleSelectSession = async (sessionId: number) => {
    if (!selectedDoc) return;
    setActiveSessionId(sessionId);
    setHistoryLoading(true);
    setChatError(null);
    try {
      const hist = await fetchHistory(selectedDoc.id, sessionId);
      setMessages(hist);
    } catch (err) {
      setChatError(
        err instanceof Error ? err.message : 'Failed to load chat session.'
      );
    } finally {
      setHistoryLoading(false);
    }
  };

  // Start a fresh chat thread without deleting previous sessions
  const handleNewChat = () => {
    setChatError(null);
    setActiveSessionId(null);
    setMessages([]);
  };

  // Show spinner while verifying existing JWT token
  if (authChecking) {
    return (
      <div className="login-page">
        <div className="loading-center">
          <Loader2 size={24} className="spin" />
          <span>Restoring session...</span>
        </div>
      </div>
    );
  }

  // Show Login page when unauthenticated
  if (!authUser) {
    return <LoginView onLoggedIn={handleLoggedIn} />;
  }

  // Standard User role sees the ChatGPT-style Q&A interface (can upload; admin controls access)
  if (authUser.role === 'user') {
    return (
      <UserChatGPTView
        user={authUser}
        documents={documents}
        selectedDoc={selectedDoc}
        sessions={sessions}
        activeSessionId={activeSessionId}
        messages={messages}
        loadingHistory={historyLoading}
        sending={chatSending}
        error={chatError || globalError}
        onSelectDoc={(doc) => {
          setSelectedId(doc.id);
          setChatError(null);
        }}
        onUploaded={handleUploaded}
        onSelectSession={handleSelectSession}
        onAsk={handleAsk}
        onNewChat={handleNewChat}
        onLogout={handleLogout}
      />
    );
  }

  // Super Admin role sees the Document Administration Workbench
  return (
    <div className="adm-shell">
      <header className="adm-topbar">
        <div className="adm-brand">
          <img
            src="/pharmsight-logo.png"
            alt="PharmSight"
            className="adm-logo-img"
          />
          <span className="adm-brand-sep">/</span>
          <span className="adm-brand-context">Document Administration</span>
        </div>
        <div className="adm-topbar-right">
          {health && (
            <span className="adm-health-text">
              <span
                className={`adm-dot ${health.database === 'connected' && health.ai_configured
                  ? 'adm-dot-ok'
                  : 'adm-dot-warn'
                  }`}
              />
              {health.database === 'connected' ? 'PostgreSQL' : 'DB offline'} ·{' '}
              {health.ai_provider}
            </span>
          )}
          <span className="adm-user-chip">
            <ShieldCheck size={13} />
            {authUser.username}
          </span>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={handleLogout}
          >
            <LogOut size={14} />
            Sign Out
          </button>
        </div>
      </header>

      {globalError && (
        <div className="alert alert-error adm-banner" role="alert">
          <AlertTriangle size={15} />
          <span>{globalError}</span>
        </div>
      )}

      <main className="adm-workbench">
        <aside className="adm-sidebar">
          <DocumentUpload onUploaded={handleUploaded} />
          <DocumentList
            documents={documents}
            selectedId={selectedId}
            onSelect={(doc) => {
              setSelectedId(doc.id);
              setSummaryError(null);
              setChatError(null);
            }}
            onDelete={handleDelete}
          />
          <DocumentAccessPanel
            document={selectedDoc}
            onAccessUpdated={(docId, accessMode) => {
              setDocuments((prev) =>
                prev.map((d) =>
                  d.id === docId ? { ...d, access_mode: accessMode } : d
                )
              );
            }}
          />
        </aside>

        <div className="adm-main">
          <SummaryPanel
            document={selectedDoc}
            loading={summaryLoading}
            error={summaryError}
            onGenerate={handleGenerateSummary}
          />
          <ChatPanel
            document={selectedDoc}
            messages={messages}
            loadingHistory={historyLoading}
            sending={chatSending}
            error={chatError}
            onAsk={handleAsk}
          />
        </div>
      </main>
    </div>
  );
}
