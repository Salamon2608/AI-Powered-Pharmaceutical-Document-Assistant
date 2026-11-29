import { useRef, useState } from 'react';
import { Upload, Loader2, AlertCircle, FileUp } from 'lucide-react';
import type { DocumentItem } from '../api/client';
import { uploadDocument } from '../api/client';

interface DocumentUploadProps {
  onUploaded: (doc: DocumentItem) => void;
}

export function DocumentUpload({ onUploaded }: DocumentUploadProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);  // Used to reset file input after upload
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Client-side validation for extension and empty files before uploading
  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setError(null);
    const file = e.target.files?.[0] ?? null;
    if (!file) {
      setSelectedFile(null);
      return;
    }

    const lower = file.name.toLowerCase();
    if (
      !lower.endsWith('.pdf') &&
      !lower.endsWith('.docx') &&
      !lower.endsWith('.txt')
    ) {
      setError('Unsupported format. Select a .pdf, .docx, or .txt file.');
      setSelectedFile(null);
      return;
    }

    if (file.size === 0) {
      setError('Selected file is empty.');
      setSelectedFile(null);
      return;
    }

    setSelectedFile(file);
  };

  // Upload validated file to FastAPI and notify parent App.tsx
  const handleUpload = async () => {
    if (!selectedFile) return;
    setUploading(true);
    setError(null);
    try {
      const doc = await uploadDocument(selectedFile);
      onUploaded(doc);
      setSelectedFile(null);
      if (inputRef.current) inputRef.current.value = '';
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Upload failed.');
    } finally {
      setUploading(false);
    }
  };

  return (
    <section className="adm-section">
      <div className="adm-section-header">
        <h2 className="adm-section-title">Ingest Document</h2>
        <span className="adm-meta-tag">PDF / DOCX / TXT • 10 MB max</span>
      </div>

      {/* Custom styled file picker */}
      <label className="adm-dropzone">
        <FileUp size={18} className="adm-dropzone-icon" />
        <span className="adm-dropzone-label">
          {selectedFile ? selectedFile.name : 'Choose a report file…'}
        </span>
        <input
          ref={inputRef}
          type="file"
          accept=".pdf,.docx,.txt,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain"
          onChange={handleFileChange}
          disabled={uploading}
          className="adm-hidden-input"
        />
      </label>

      <button
        type="button"
        className="btn btn-primary full-width"
        onClick={handleUpload}
        disabled={!selectedFile || uploading}
      >
        {uploading ? (
          <>
            <Loader2 size={15} className="spin" />
            Extracting text…
          </>
        ) : (
          <>
            <Upload size={15} />
            Upload to Library
          </>
        )}
      </button>

      {error && (
        <div className="alert alert-error" role="alert">
          <AlertCircle size={15} />
          <span>{error}</span>
        </div>
      )}
    </section>
  );
}
