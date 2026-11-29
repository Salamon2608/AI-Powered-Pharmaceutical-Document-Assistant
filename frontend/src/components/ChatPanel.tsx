import { useState } from 'react';
import { Send, Loader2, AlertCircle } from 'lucide-react';
import type { ChatMessage, DocumentItem } from '../api/client';

// Suggested pharma case-study prompts for quick verification
const EXAMPLE_QUESTIONS = [
  'What are the key findings of this report?',
  'Which pharmaceutical products are mentioned?',
  'What are the major market opportunities?',
  'What challenges are highlighted in the document?',
  'Summarize the competitive landscape.',
];

interface ChatPanelProps {
  document: DocumentItem | null;
  messages: ChatMessage[];
  loadingHistory: boolean;
  sending: boolean;
  error: string | null;
  onAsk: (question: string) => Promise<void>;
}

export function ChatPanel({
  document,
  messages,
  loadingHistory,
  sending,
  error,
  onAsk,
}: ChatPanelProps) {
  const [question, setQuestion] = useState('');

  // Submit typed question and clear input
  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = question.trim();
    if (!trimmed || !document || sending) return;
    setQuestion('');
    await onAsk(trimmed);
  };

  return (
    <section className="adm-panel adm-qa-panel">
      <div className="panel-header">
        <div>
          <h2 className="adm-panel-title">Document Q&amp;A Verification</h2>
          <p className="adm-panel-sub">
            Test grounded retrieval against the selected report
          </p>
        </div>
      </div>

      {/* Clickable example question chips */}
      {document && (
        <div className="chip-row">
          {EXAMPLE_QUESTIONS.map((q) => (
            <button
              key={q}
              type="button"
              className="chip"
              disabled={sending}
              onClick={() => onAsk(q)}
            >
              {q}
            </button>
          ))}
        </div>
      )}

      {error && (
        <div className="alert alert-error" role="alert">
          <AlertCircle size={15} />
          <span>{error}</span>
        </div>
      )}

      {/* Scrollable Q&A message history */}
      <div className="chat-history">
        {!document ? (
          <div className="adm-empty-state">Select a document to test Q&amp;A.</div>
        ) : loadingHistory ? (
          <div className="adm-empty-state">
            <Loader2 size={16} className="spin" />
            <span>Loading history…</span>
          </div>
        ) : messages.length === 0 ? (
          <div className="adm-empty-state">
            No questions asked yet for this document.
          </div>
        ) : (
          messages.map((msg) => (
            <div
              key={msg.id}
              className={`chat-bubble ${
                msg.role === 'user' ? 'chat-user' : 'chat-assistant'
              }`}
            >
              <div className="chat-role">
                {msg.role === 'user' ? 'Admin' : 'Pharmsight'}
              </div>
              <div className="chat-text">{msg.content}</div>
            </div>
          ))
        )}
        {sending && (
          <div className="chat-bubble chat-assistant">
            <div className="chat-role">Pharmsight</div>
            <div className="chat-text thinking">
              <Loader2 size={14} className="spin" />
              <span>Searching document…</span>
            </div>
          </div>
        )}
      </div>

      {/* Question input form */}
      <form className="chat-form" onSubmit={handleSubmit}>
        <input
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder={
            document
              ? `Ask about ${document.filename}…`
              : 'Select a document first…'
          }
          disabled={!document || sending}
          className="chat-input"
        />
        <button
          type="submit"
          className="btn btn-primary"
          disabled={!document || !question.trim() || sending}
        >
          {sending ? <Loader2 size={15} className="spin" /> : <Send size={15} />}
          Ask
        </button>
      </form>
    </section>
  );
}
