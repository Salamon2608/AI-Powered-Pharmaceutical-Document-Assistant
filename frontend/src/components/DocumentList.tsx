import { FileText, Trash2 } from 'lucide-react';
import type { DocumentItem } from '../api/client';

interface DocumentListProps {
  documents: DocumentItem[];
  selectedId: number | null;
  onSelect: (doc: DocumentItem) => void;
  onDelete: (docId: number) => void;
}

export function DocumentList({
  documents,
  selectedId,
  onSelect,
  onDelete,
}: DocumentListProps) {
  return (
    <section className="adm-section adm-library">
      <div className="adm-section-header">
        <h2 className="adm-section-title">Document Library</h2>
        <span className="adm-count">{documents.length}</span>
      </div>

      {documents.length === 0 ? (
        <p className="adm-empty-text">No reports indexed yet.</p>
      ) : (
        <ul className="doc-list">
          {documents.map((doc) => {
            const active = doc.id === selectedId;  // Highlight selected document
            return (
              <li
                key={doc.id}
                className={`doc-item ${active ? 'doc-item-active' : ''}`}
              >
                <button
                  type="button"
                  className="doc-select-btn"
                  onClick={() => onSelect(doc)}
                >
                  <FileText size={15} className="doc-file-icon" />
                  <div className="doc-meta">
                    <span className="doc-name">{doc.filename}</span>
                    <span className="doc-sub">
                      {doc.file_type.toUpperCase()} ·{' '}
                      {doc.char_count.toLocaleString()} chars
                      {doc.page_count ? ` · ${doc.page_count}p` : ''}
                      {doc.ocr_used ? ' · OCR' : ''}
                      {doc.access_mode === 'restricted' ? ' · Restricted' : ''}
                    </span>
                  </div>
                </button>
                {/* Delete button (Super Admin only view) */}
                <button
                  type="button"
                  className="icon-btn"
                  title="Remove document"
                  onClick={() => onDelete(doc.id)}
                >
                  <Trash2 size={14} />
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
