import { RefreshCw, Loader2, AlertCircle, FileCheck2 } from 'lucide-react';
import type { DocumentItem } from '../api/client';

interface SummaryPanelProps {
  document: DocumentItem | null;
  loading: boolean;
  error: string | null;
  onGenerate: (force: boolean) => void;
}

// Lightweight Markdown line renderer for the 4 structured summary sections
function renderSummaryLines(text: string) {
  return text.split('\n').map((line, index) => {
    const trimmed = line.trim();
    if (!trimmed) return <div key={index} className="spacer" />;
    if (trimmed.startsWith('## ')) {
      return (
        <h3 key={index} className="summary-heading">
          {trimmed.replace(/^##\s+/, '')}
        </h3>
      );
    }
    if (trimmed.startsWith('- ') || trimmed.startsWith('* ')) {
      return (
        <li key={index} className="summary-bullet">
          {trimmed.slice(2)}
        </li>
      );
    }
    return (
      <p key={index} className="summary-paragraph">
        {trimmed}
      </p>
    );
  });
}

export function SummaryPanel({
  document,
  loading,
  error,
  onGenerate,
}: SummaryPanelProps) {
  return (
    <section className="adm-panel">
      <div className="panel-header">
        <div>
          <h2 className="adm-panel-title">Executive Summary</h2>
          <p className="adm-panel-sub">
            {document
              ? document.filename
              : 'Select a document from the library'}
          </p>
        </div>
        {/* Generate (first time) or Regenerate (force=true) summary button */}
        {document && (
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => onGenerate(Boolean(document.summary))}
            disabled={loading}
          >
            {loading ? (
              <>
                <Loader2 size={15} className="spin" />
                Summarizing…
              </>
            ) : document.summary ? (
              <>
                <RefreshCw size={14} />
                Regenerate
              </>
            ) : (
              <>
                <FileCheck2 size={15} />
                Generate Summary
              </>
            )}
          </button>
        )}
      </div>

      {error && (
        <div className="alert alert-error" role="alert">
          <AlertCircle size={15} />
          <span>{error}</span>
        </div>
      )}

      {!document ? (
        <div className="adm-empty-state">No document selected.</div>
      ) : loading && !document.summary ? (
        <div className="adm-empty-state">
          <Loader2 size={18} className="spin" />
          <span>Generating structured brief…</span>
        </div>
      ) : document.summary ? (
        <div className="summary-content">{renderSummaryLines(document.summary)}</div>
      ) : (
        <div className="adm-empty-state">
          Summary not yet generated for {document.filename}.
        </div>
      )}
    </section>
  );
}
