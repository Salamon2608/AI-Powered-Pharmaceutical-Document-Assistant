<p align="center">
  <img src="frontend/public/pharmsight-logo.png" alt="PharmSight Research & Analytics" height="64" />
</p>

# Pharmsight — System Architecture Design

This document describes the architecture, PostgreSQL data model, RBAC & Document ACL security model, Traditional Vector RAG pipeline, and visual diagrams for the **Pharmsight AI-Powered Pharmaceutical Document Assistant**.

> **Interactive Repository Diagram:** https://gitdiagram.com/Salamon2608/AI-Powered-Pharmaceutical-Document-Assistant

---

## 1. Visual Architecture & Detailed Diagram Walkthroughs

### 1.1 End-to-End System Architecture & Parser Flow
![PharmSight System Architecture Infographic (1)](docs/PharmSight%20System%20Architecture%20Infographic%20(1).png)

- **1. Client Interfaces & RBAC Authentication**: `LoginView` handles self-service registration (`POST /api/auth/register`) and login (`POST /api/auth/login`), issuing an HS256 JWT. React routes `super_admin` users to the **Super Admin Workbench** and standard `user` accounts to the **User ChatGPT-Style UI**.
- **2. Text Extraction (`document_parser.py`)**: Multipart uploads pass through extension (`.pdf`, `.docx`, `.txt`), non-empty, and `<= 10 MB` validation before dispatching to **hybrid PDF extraction** (PyMuPDF + `pdfplumber` complex table extraction + **Gemini Vision OCR** at 200 DPI for scanned pages with `< 40` chars, setting `ocr_used=true`), `python-docx` (`.docx` paragraphs + tables), or multi-encoding (`.txt`) extractors.
- **3. Vector DB Storage (PostgreSQL + `pgvector` / RAG)**: Cleaned text is split by `chunk_text(1200, 200)`, embedded in batches of 32 via `gemini-embedding-2` (`3,072`-dim vectors), and stored in PostgreSQL (`document_chunks` using native `pgvector` `vector(3072)` when installed or `embedding_json` fallback) alongside `documents`, `document_access`, and `chat_sessions`/`messages`.
- **4. Retrieval & Grounded Output (`ai_service.py`)**: Incoming questions pass `_require_document_access()`, are embedded, scored against `document_chunks` via cosine similarity to select the **Top-5** chunks, combined with the last 8 chat turns, and answered by `gemini-3.5-flash-lite` (with automatic `gemini-3.5-flash` fallback).

### 1.2 Four-Pillar System & Text Extraction View
![Pharmsight System Architecture Infographic (2)](docs/Pharmsight%20System%20Architecture%20Infographic%20(2).png)

- Highlights vertical boundaries across Authentication/RBAC, Multi-Format Extraction, PostgreSQL Vector & History Storage, and Grounded LLM Output (`temp=0.2`).
- Standard users are blocked (`403 Forbidden`) from upload, delete, summarize, and ACL management endpoints.

### 1.3 Side-by-Side Architecture & Document Parser Flow
![Pharmsight Architecture and Document Parser Flow](docs/Pharmsight%20Architecture%20and%20Document%20Parser%20Flow.png)

- **Left Panel**: Shows the 4-layer application flow from login through extraction, vector storage, and grounded retrieval.
- **Right Panel**: Details `document_parser.py` step-by-step—in-memory `await file.read()`, `Path(filename).name` path sanitization, `400`/`413` error handling, format-specific extractors, `0`-char scanned-PDF guard, and `ParsedDocument` handoff to `chunk_text()`.

### 1.4 Six-Stage Document Processing Pipeline
![Pharmsight Document Processing Architecture](docs/Pharmsight%20Document%20Processing%20Architecture.png)

- Summarizes the sequential 6-stage lifecycle: **(1)** Client & RBAC Auth → **(2)** Text Extraction → **(3)** Vector DB Storage → **(4)** Semantic Retrieval & Search → **(5)** AI Response Generation → **(6)** Formatted Markdown Output Delivery.

---

## 2. Role-Based Access Control (RBAC) & Document ACL Flow

```mermaid
flowchart LR
    U["User / Admin"] -->|Sign In or Sign Up| JWT["HS256 JWT Token<br/>(sub, username, role)"]
    JWT --> Check{"Role Check"}

    Check -->|"super_admin"| AdminOps["Allowed:<br/>• Upload PDF / DOCX / TXT (+ Vector Index)<br/>• Generate / Regenerate Summary<br/>• Delete Documents<br/>• Set Document User Access (All / Selected)<br/>• Test RAG Q&A"]
    Check -->|"user"| ACL{"Document ACL Check<br/>(access_mode)"}

    ACL -->|"access_mode = 'all'"| UserOps["Allowed:<br/>• View Document & Summary<br/>• Multi-Session Vector RAG Q&A<br/>• View Own Chat History"]
    ACL -->|"access_mode = 'restricted' & granted"| UserOps
    ACL -->|"access_mode = 'restricted' & not granted"| Deny["403 Forbidden"]
```

---

## 3. PostgreSQL Entity-Relationship Diagram (ERD)

```mermaid
erDiagram
    users ||--o{ document_access : "granted"
    users ||--o{ chat_sessions : "owns"
    users ||--o{ messages : "authors"
    documents ||--o{ document_access : "restricts"
    documents ||--o{ document_chunks : "indexed_as"
    documents ||--o{ chat_sessions : "has"
    documents ||--o{ messages : "contains"
    chat_sessions ||--o{ messages : "groups"

    users {
        int id PK
        varchar username UK
        varchar password_hash
        varchar role
        timestamptz created_at
    }

    documents {
        int id PK
        varchar filename
        varchar file_type
        int char_count
        int page_count
        text extracted_text
        text summary
        varchar access_mode
        bool ocr_used
        timestamptz created_at
    }

    document_access {
        int id PK
        int document_id FK
        int user_id FK
        timestamptz created_at
    }

    document_chunks {
        int id PK
        int document_id FK
        int chunk_index
        text content
        text embedding_json
        vector embedding
        timestamptz created_at
    }

    chat_sessions {
        int id PK
        int document_id FK
        int user_id FK
        varchar title
        timestamptz created_at
    }

    messages {
        int id PK
        int document_id FK
        int user_id FK
        int session_id FK
        varchar role
        text content
        timestamptz created_at
    }
```

---

## 4. End-to-End Request Sequence (Traditional Vector RAG)

```mermaid
sequenceDiagram
    actor Admin as Super Admin
    actor User as Standard User
    participant UI as React Frontend
    participant API as FastAPI Backend
    participant DB as PostgreSQL
    participant AI as Gemini (Embed + LLM)

    Admin->>UI: Upload PDF / DOCX / TXT
    UI->>API: POST /api/documents/upload (Bearer JWT)
    API->>API: Validate & extract (PyMuPDF + pdfplumber)
    opt Scanned PDF page (< 40 chars)
        API->>AI: Render 200-DPI PNG -> Vision OCR (extract_text_from_image)
        AI-->>API: Transcribed text & Markdown tables (ocr_used=true)
    end
    API->>API: Chunk text (1200 chars / 200 overlap)
    API->>AI: Embed chunks (gemini-embedding-2, 3072-dim)
    AI-->>API: Vector embeddings
    API->>DB: INSERT documents + document_chunks (pgvector / JSON)
    API-->>UI: 201 Created (DocumentOut)

    Admin->>UI: Click Generate Summary
    UI->>API: POST /api/documents/{id}/summarize
    API->>AI: Structured 4-section prompt
    AI-->>API: Markdown summary
    API->>DB: UPDATE documents SET summary = ...
    API-->>UI: 200 OK (cached=false)

    User->>UI: Open Chat & Ask Question
    UI->>API: POST /api/documents/{id}/ask (session_id?)
    API->>DB: Verify DocumentAccess + load document_chunks
    API->>AI: Embed question (gemini-embedding-2)
    AI-->>API: Query vector
    API->>DB: Top-5 search (pgvector <=> SQL or Python cosine)
    API->>AI: Top-5 chunks + 8 turns + grounded prompt
    AI-->>API: Grounded answer
    API->>DB: INSERT chat_session (if new) + user & assistant messages
    API-->>UI: 200 OK (session_id, answer, history)
```

---

## 5. Hybrid OCR & `pgvector` Implementation Flow

```mermaid
flowchart LR
    PDF["Uploaded PDF"] --> Digital["PyMuPDF + pdfplumber<br/>(Extract text & tables)"]
    Digital -->|">= 40 chars/page"| Clean["Normalized Text"]
    Digital -->|"< 40 chars/page (Scanned)"| Render["Render 200-DPI PNG<br/>(max 15 pages)"]
    Render --> Vision["Vision OCR (extract_text_from_image)<br/>Gemini / OpenAI -> Markdown + Tables"]
    Vision --> Clean
    Clean --> Chunk["chunk_text(1200, 200)<br/>+ gemini-embedding-2 (3072-dim)"]
    Chunk --> Store{"pgvector Installed?"}
    Store -->|"Yes (PGVECTOR_ENABLED=True)"| PGV["PostgreSQL vector(3072)<br/>SQL Cosine Distance (<=>)"]
    Store -->|"No (Windows Fallback)"| JSONV["PostgreSQL embedding_json<br/>Python cosine_similarity()"]
```

---

## 6. Key Design Decisions (Walkthrough Talking Points)

1. **Traditional Vector RAG with `pgvector` + Portable Fallback**:
   - On startup, `init_db()` detects whether the `pgvector` extension (`vector`) is installed on PostgreSQL. When present, `document_chunks.embedding` (`vector(3072)`) and native SQL cosine distance (`embedding <=> CAST(:qvec AS vector)`) are used; otherwise it automatically falls back to `embedding_json` with Python cosine similarity so Windows PostgreSQL works out-of-the-box without C-extension compilation.
2. **Hybrid PDF Parsing (`PyMuPDF` + `pdfplumber` + Gemini Vision OCR) & Ordered DOCX Tables**:
   - Digital PDFs extract text via PyMuPDF plus `|`-delimited complex tables via `pdfplumber`. Pages with `< 40` extractable characters (scanned/image-only PDFs) are rendered at 200 DPI and transcribed verbatim via Gemini Vision (`extract_text_from_image`, capped at `MAX_OCR_PAGES=15`, setting `documents.ocr_used=true`). `chunk_text()` prefers breaking on newlines so table rows stay intact across `1200`-char chunks with `200`-char overlap.
3. **Summary Caching**:
   - Generated summaries are cached in `documents.summary` to eliminate redundant LLM latency and cost; `force=true` regenerates on demand.
4. **Stateless JWT + PBKDF2-HMAC-SHA256**:
   - Uses Python's built-in `hashlib.pbkdf2_hmac` (120,000 iterations, random 16-byte salt, constant-time `hmac.compare_digest`) and `HS256` JWTs with `super_admin` / `user` RBAC plus per-document `document_access` ACLs.
5. **Multi-Session History Preservation**:
   - Clicking **New Chat** starts a new `chat_sessions` row while keeping all previous threads accessible in the sidebar, scoped per `user_id` and `document_id`.
