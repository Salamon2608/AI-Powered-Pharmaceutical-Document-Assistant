import { useEffect, useRef, useState } from 'react';
import {
  FileText,
  FlaskConical,
  Send,
  Loader2,
  LogOut,
  Sparkles,
  AlertCircle,
  ChevronDown,
  ChevronUp,
  User as UserIcon,
  SquarePen,
  MessageSquare,
  Upload,
} from 'lucide-react';
import {
  uploadDocument,
  type AuthUser,
  type ChatMessage,
  type ChatSession,
  type DocumentItem,
} from '../api/client';

// Starter question cards displayed in empty ChatGPT-style conversations
const STARTER_PROMPTS = [
  'What are the key findings of this report?',
  'Which pharmaceutical products are mentioned?',
  'What are the major market opportunities?',
  'What challenges are highlighted in the document?',
  'Summarize the competitive landscape.',
];

// Render inline **bold** segments safely without HTML injection
function renderInlineBold(text: string) {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part, i) =>
    part.startsWith('**') && part.endsWith('**') ? (
      <strong key={i}>{part.slice(2, -2)}</strong>
    ) : (
      part
    )
  );
}

// Render headings, bullets, and bold text cleanly for summary and AI replies
function renderFormattedMarkdown(text: string) {
  return text.split('\n').map((line, index) => {
    const trimmed = line.trim();
    if (!trimmed) return <div key={index} style={{ height: 6 }} />;
    if (trimmed.startsWith('## ') || trimmed.startsWith('### ')) {
      return (
        <h4 key={index} className="gpt-md-heading">
          {renderInlineBold(trimmed.replace(/^#{2,3}\s+/, ''))}
        </h4>
      );
    }
    if (trimmed.startsWith('- ') || trimmed.startsWith('* ')) {
      return (
        <li key={index} className="gpt-md-li">
          {renderInlineBold(trimmed.slice(2))}
        </li>
      );
    }
    return (
      <p key={index} className="gpt-md-p">
        {renderInlineBold(trimmed)}
      </p>
    );
  });
}

interface UserChatGPTViewProps {
  user: AuthUser;
  documents: DocumentItem[];
  selectedDoc: DocumentItem | null;
  sessions: ChatSession[];
  activeSessionId: number | null;
  messages: ChatMessage[];
  loadingHistory: boolean;
  sending: boolean;
  error: string | null;
  onSelectDoc: (doc: DocumentItem) => void;
  onUploaded: (doc: DocumentItem) => void;
  onSelectSession: (sessionId: number) => void;
  onAsk: (question: string) => Promise<void>;
  onNewChat: () => void;
  onLogout: () => void;
}

export function UserChatGPTView({
  user,
  documents,
  selectedDoc,
  sessions,
  activeSessionId,
  messages,
  loadingHistory,
  sending,
  error,
  onSelectDoc,
  onUploaded,
  onSelectSession,
  onAsk,
  onNewChat,
  onLogout,
}: UserChatGPTViewProps) {
  const [input, setInput] = useState('');
  const [showSummary, setShowSummary] = useState(false);  // Toggles summary drawer
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);  // Anchor for auto-scrolling chat

  // Upload a PDF, DOCX, or TXT file (admin controls document access)
  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    setUploading(true);
    setUploadError(null);
    try {
      const doc = await uploadDocument(file);
      onUploaded(doc);
    } catch (err) {
      setUploadError(
        err instanceof Error ? err.message : 'Failed to upload document.'
      );
    } finally {
      setUploading(false);
    }
  };

  // Auto-scroll to newest message whenever messages or sending state updates
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, sending]);

  // Collapse summary drawer when switching documents
  useEffect(() => {
    setShowSummary(false);
  }, [selectedDoc?.id]);

  // Submit question and clear textarea
  const handleSubmit = async (e?: React.FormEvent) => {
    e?.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || !selectedDoc || sending) return;
    setInput('');
    await onAsk(trimmed);
  };

  // Enter sends message; Shift+Enter inserts a newline
  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSubmit();
    }
  };

  return (
    <div className="gpt-shell">
      {/* Left sidebar: Documents, saved Chat History, and User footer */}
      <aside className="gpt-sidebar">
        <div className="gpt-brand">
          <div className="gpt-logo-wrap">
            <img
              src="/pharmsight-logo.png"
              alt="PharmSight"
              className="gpt-logo-img"
            />
          </div>
          {selectedDoc && (
            <button
              type="button"
              className="gpt-new-chat-btn"
              title="New Chat"
              disabled={sending}
              onClick={onNewChat}
            >
              <SquarePen size={16} />
            </button>
          )}
        </div>

        <div
          className="gpt-sidebar-label"
          style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}
        >
          <span>Available Documents</span>
          {user.can_upload !== false ? (
            <>
              <button
                type="button"
                className="gpt-new-chat-btn"
                title="Upload PDF, DOCX, or TXT"
                disabled={uploading || sending}
                onClick={() => fileInputRef.current?.click()}
                style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 11, padding: '3px 8px' }}
              >
                {uploading ? <Loader2 size={12} className="spin" /> : <Upload size={12} />}
                <span>{uploading ? 'Uploading...' : 'Upload'}</span>
              </button>
              <input
                ref={fileInputRef}
                type="file"
                accept=".pdf,.docx,.txt"
                style={{ display: 'none' }}
                onChange={handleFileChange}
              />
            </>
          ) : (
            <span style={{ fontSize: 10, color: '#94a3b8' }}>Upload Restricted</span>
          )}
        </div>
        {uploadError && (
          <div className="gpt-empty-docs" style={{ color: '#ef4444', padding: '4px 12px' }}>
            {uploadError}
          </div>
        )}
        <div className="gpt-doc-list">
          {documents.length === 0 ? (
            <div className="gpt-empty-docs">
              {user.can_upload !== false
                ? 'No documents available yet. Click Upload above to add a PDF, DOCX, or TXT.'
                : 'No documents available yet. Uploads are currently restricted by Admin.'}
            </div>
          ) : (
            documents.map((doc) => (
              <button
                key={doc.id}
                type="button"
                className={`gpt-doc-item ${
                  selectedDoc?.id === doc.id ? 'gpt-doc-item-active' : ''
                }`}
                onClick={() => onSelectDoc(doc)}
              >
                <FileText size={16} />
                <div className="gpt-doc-text">
                  <span className="gpt-doc-title">{doc.filename}</span>
                  <span className="gpt-doc-meta">
                    {doc.file_type.toUpperCase()} •{' '}
                    {doc.char_count.toLocaleString()} chars
                    {doc.ocr_used ? ' • OCR' : ''}
                  </span>
                </div>
              </button>
            ))
          )}
        </div>

        {/* Preserved conversation threads for the active document */}
        {selectedDoc && (
          <>
            <div className="gpt-sidebar-label" style={{ marginTop: 12 }}>
              Chat History ({sessions.length})
            </div>
            <div className="gpt-session-list">
              {sessions.length === 0 ? (
                <div className="gpt-empty-docs">No chats yet for this document.</div>
              ) : (
                sessions.map((s) => (
                  <button
                    key={s.id}
                    type="button"
                    className={`gpt-doc-item ${
                      activeSessionId === s.id ? 'gpt-doc-item-active' : ''
                    }`}
                    onClick={() => onSelectSession(s.id)}
                  >
                    <MessageSquare size={14} />
                    <span className="gpt-doc-title">{s.title}</span>
                  </button>
                ))
              )}
            </div>
          </>
        )}

        {/* Signed-in user profile and Sign Out action */}
        <div className="gpt-user-footer">
          <div className="gpt-user-info">
            <div className="gpt-avatar-user">
              <UserIcon size={15} />
            </div>
            <div>
              <div className="gpt-username">{user.username}</div>
              <div className="gpt-role-tag">User</div>
            </div>
          </div>
          <button
            type="button"
            className="gpt-logout-btn"
            onClick={onLogout}
            title="Sign out"
          >
            <LogOut size={16} />
          </button>
        </div>
      </aside>

      {/* Main ChatGPT-style conversation pane */}
      <main className="gpt-main">
        <header className="gpt-topbar">
          <div className="gpt-topbar-title">
            {selectedDoc ? selectedDoc.filename : 'Select a document'}
          </div>
          {selectedDoc?.summary && (
            <button
              type="button"
              className={`gpt-summary-toggle ${
                showSummary ? 'gpt-summary-toggle-active' : ''
              }`}
              onClick={() => setShowSummary((prev) => !prev)}
            >
              <Sparkles size={15} />
              <span>{showSummary ? 'Back to Chat' : 'Summary'}</span>
              {showSummary ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
            </button>
          )}
        </header>

        {/* Full-page summary view when toggled, otherwise ChatGPT-style conversation */}
        {showSummary && selectedDoc?.summary ? (
          <div className="gpt-summary-full">
            <div className="gpt-summary-inner">
              {renderFormattedMarkdown(selectedDoc.summary)}
            </div>
          </div>
        ) : (
          <>
            <div className="gpt-messages-scroll">
          <div className="gpt-messages-container">
            {error && (
              <div className="gpt-error" role="alert">
                <AlertCircle size={16} />
                <span>{error}</span>
              </div>
            )}

            {!selectedDoc ? (
              <div className="gpt-welcome">
                <FlaskConical size={36} className="gpt-brand-icon" />
                <h2>Welcome to Pharmsight Assistant</h2>
                <p>
                  {documents.length === 0
                    ? 'Waiting for a Super Admin to upload pharmaceutical documents.'
                    : 'Choose a document from the left sidebar to start asking questions.'}
                </p>
              </div>
            ) : loadingHistory ? (
              <div className="gpt-welcome">
                <Loader2 size={24} className="spin" />
                <p>Loading conversation...</p>
              </div>
            ) : messages.length === 0 ? (
              <div className="gpt-welcome">
                <FlaskConical size={32} className="gpt-brand-icon" />
                <h2>Ask anything about {selectedDoc.filename}</h2>
                <p>
                  Answers are grounded strictly in the uploaded pharmaceutical
                  document.
                </p>
                <div className="gpt-starter-grid">
                  {STARTER_PROMPTS.map((prompt) => (
                    <button
                      key={prompt}
                      type="button"
                      className="gpt-starter-card"
                      disabled={sending}
                      onClick={() => onAsk(prompt)}
                    >
                      {prompt}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              messages.map((msg) => (
                <div
                  key={msg.id}
                  className={`gpt-msg-row ${
                    msg.role === 'user' ? 'gpt-msg-user' : 'gpt-msg-assistant'
                  }`}
                >
                  {msg.role === 'assistant' && (
                    <div className="gpt-avatar-ai">
                      <FlaskConical size={16} />
                    </div>
                  )}
                  <div
                    className={`gpt-bubble ${
                      msg.role === 'user'
                        ? 'gpt-bubble-user'
                        : 'gpt-bubble-assistant'
                    }`}
                  >
                    {msg.role === 'assistant'
                      ? renderFormattedMarkdown(msg.content)
                      : msg.content}
                  </div>
                </div>
              ))
            )}

            {sending && (
              <div className="gpt-msg-row gpt-msg-assistant">
                <div className="gpt-avatar-ai">
                  <FlaskConical size={16} />
                </div>
                <div className="gpt-bubble gpt-bubble-assistant gpt-thinking">
                  <Loader2 size={16} className="spin" />
                  <span>Analyzing document...</span>
                </div>
              </div>
            )}
            <div ref={bottomRef} />
          </div>
        </div>

        {/* Bottom-pinned message composer */}
        <div className="gpt-composer-wrap">
          <form className="gpt-composer" onSubmit={handleSubmit}>
            <textarea
              rows={1}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder={
                selectedDoc
                  ? `Message Pharmsight about ${selectedDoc.filename}...`
                  : 'Select a document to start chatting...'
              }
              disabled={!selectedDoc || sending}
              className="gpt-textarea"
            />
            <button
              type="submit"
              className="gpt-send-btn"
              disabled={!selectedDoc || !input.trim() || sending}
              title="Send message"
            >
              {sending ? (
                <Loader2 size={17} className="spin" />
              ) : (
                <Send size={17} />
              )}
            </button>
          </form>
          <div className="gpt-disclaimer">
            Pharmsight answers strictly from the uploaded document.
          </div>
        </div>
          </>
        )}
      </main>
    </div>
  );
}
