<p align="center">
  <img src="frontend/public/pharmsight-logo.png" alt="PharmSight Research & Analytics" height="72" />
</p>

# Pharmsight — AI-Powered Pharmaceutical Document Assistant

An AI-powered full-stack web application that allows **Super Admins** to upload pharmaceutical PDF, DOCX, or TXT documents, generate structured summaries, and manage user-level document access, while **Standard Users** explore permitted reports through a **ChatGPT-style** interface powered by **Traditional Vector RAG** (chunking + `gemini-embedding-2` + PostgreSQL/`pgvector` + cosine similarity).

- **Live Web App:** https://3000-agrdag7houewvjpnzxe3jz4ae4.instabox.tech/
- **Live Swagger API Docs:** https://3000-agrdag7houewvjpnzxe3jz4ae4.instabox.tech/docs
- **Interactive Repo Diagram:** https://gitdiagram.com/Salamon2608/AI-Powered-Pharmaceutical-Document-Assistant

> See [ARCHITECTURE.md](ARCHITECTURE.md) and [Document-Ai-Assistant-documentation-V0.1.docx](Document-Ai-Assistant-documentation-V0.1.docx) for full system architecture diagrams, PostgreSQL ERD, RBAC/ACL design, and walkthrough notes.

## Key Features

- **Hybrid Document Upload, Table Extraction & Vision OCR**: Supports `.pdf` (PyMuPDF + `pdfplumber` complex table extraction + **Gemini Vision OCR** fallback for scanned/image-only pages up to `MAX_OCR_PAGES=15`), `.docx` (`python-docx`, preserving paragraphs and tables in reading order), and `.txt` (multi-encoding) with extension, size (`<= 10 MB`), and blank-document validation (`ocr_used` tracked per document).
- **Traditional Vector RAG Q&A**: Splits documents into overlapping chunks (`1200` chars, `200` overlap), generates `3072`-dimensional embeddings via **`gemini-embedding-2`** (or OpenAI `text-embedding-3-small`), stores vectors in PostgreSQL (`document_chunks`, using native **`pgvector`** `vector(3072)` SQL cosine distance `<=>` when installed or automatic `embedding_json` fallback), and retrieves the **Top-5** relevant chunks for grounded Q&A.
- **Structured AI Summarization**: Generates a 4-section Markdown brief (*Brief Overview*, *Key Findings*, *Important Insights*, *Relevant Business Information*) at `temperature=0.2` and caches it in PostgreSQL.
- **RBAC, Self-Service Sign Up & Document ACLs**:
  - **Self-Service Sign Up**: New users can register via `POST /api/auth/register` (`role='user'`).
  - **Super Admin** (`admin` / `admin123`): Upload/delete documents, generate/regenerate summaries, and configure per-document user access (`All Users` vs. `Selected Users`).
  - **Standard User** (`user` / `user123`): Dedicated dark **ChatGPT-style** interface with document switching, collapsible Summary drawer, starter prompts, and preserved multi-session **Chat History** (`New Chat` starts a fresh thread without deleting past conversations).
- **Configurable AI Provider**: Supports **Google Gemini** (`gemini-3.5-flash-lite` with `gemini-3.5-flash` fallback + `gemini-embedding-2`) or **OpenAI** (`gpt-4o-mini` + `text-embedding-3-small`) via `.env`.

## Tech Stack

- **Frontend**: React 19, TypeScript, Vite, Lucide Icons
- **Backend**: Python 3.11, FastAPI, SQLAlchemy 2.0, Pydantic v2, PyJWT, PyMuPDF (`fitz`), `pdfplumber`, `python-docx`, `pgvector`
- **Database**: PostgreSQL (`pharmsight_db`) via `psycopg` 3 (with `pgvector` auto-detection + `embedding_json` fallback)
- **AI**: Google Gemini (`google-genai`) or OpenAI (`openai`)

## Project Structure

```text
Case-Study/
├── backend/
│   ├── app/
│   │   ├── main.py                      # FastAPI entry point, CORS & /api/health
│   │   ├── config.py                    # Environment settings (.env)
│   │   ├── database.py                  # PostgreSQL connection, migrations & seeding
│   │   ├── models.py                    # SQLAlchemy ORM (6 tables)
│   │   ├── schemas.py                   # Pydantic request/response schemas
│   │   ├── routers/
│   │   │   ├── auth.py                  # Sign up, login, profile & user listing
│   │   │   └── documents.py             # Upload, ACLs, summarize, sessions & RAG ask
│   │   └── services/
│   │       ├── auth_service.py          # PBKDF2 hashing, HS256 JWT & RBAC guards
│   │       ├── document_parser.py       # Hybrid PDF (PyMuPDF + pdfplumber + OCR), DOCX & TXT extraction
│   │       ├── rag_service.py           # Chunking, embeddings & pgvector/cosine Top-K search
│   │       └── ai_service.py            # Summarization, grounded Q&A & Vision OCR
│   ├── tests/test_api.py                # 11 automated API, RBAC, ACL, RAG & OCR tests
│   ├── schema.sql                       # Optional manual PostgreSQL DDL script
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── public/pharmsight-logo.png
│   ├── src/
│   │   ├── api/client.ts                # Typed REST client with JWT Bearer auth
│   │   ├── components/
│   │   │   ├── LoginView.tsx            # Sign In / Create Account + demo accounts
│   │   │   ├── DocumentUpload.tsx       # PDF/DOCX/TXT upload & validation
│   │   │   ├── DocumentList.tsx         # Admin document library
│   │   │   ├── DocumentAccessPanel.tsx  # Per-document All/Selected user ACLs
│   │   │   ├── SummaryPanel.tsx         # 4-section summary viewer & regenerate
│   │   │   ├── ChatPanel.tsx            # Admin Q&A verification pane
│   │   │   └── UserChatGPTView.tsx      # Dark ChatGPT-style user interface
│   │   ├── App.tsx
│   │   └── index.css
│   ├── package.json
│   └── .env.example
├── docs/                                # Custom architecture & parser diagrams
├── sample_data/
│   ├── Pharma_Market_Research_Report_Nov2026.docx
│   ├── pharmsight_market_report_2025.pdf
│   └── pharmsight_market_report_2025.txt
├── ARCHITECTURE.md
├── Document-Ai-Assistant-documentation-V0.1.docx
└── README.md
```

## Setup & Execution Instructions

### 1. Ensure PostgreSQL is Running
1. Start your local **PostgreSQL** service (default port `5432`).
2. The backend automatically creates `pharmsight_db`, all 6 tables (`users`, `documents`, `document_access`, `document_chunks`, `chat_sessions`, `messages`), and demo accounts on startup. Optionally, you can run `backend/schema.sql` in **pgAdmin** or `psql`.

### 2. Backend Setup
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```
Edit `backend/.env` and set your AI API key (`GEMINI_API_KEY` or `OPENAI_API_KEY`) and your PostgreSQL password (`DB_PASSWORD`).

Start the backend server:
```powershell
uvicorn app.main:app --reload --port 8000
```
Interactive Swagger API docs are available at `http://127.0.0.1:8000/docs`.

### 3. Frontend Setup
```powershell
cd frontend
npm install
copy .env.example .env
npm run dev
```
Open `http://localhost:5173` in your browser.

## Demo Accounts

| Role | Username | Password | Capabilities |
| :--- | :--- | :--- | :--- |
| **Super Admin** | `admin` | `admin123` | Upload PDF/DOCX/TXT, generate summaries, manage user access, delete docs |
| **Standard User** | `user` | `user123` | View permitted docs & summaries, ChatGPT-style Vector RAG Q&A, multi-session history |

New standard user accounts can also be created directly from the **Create Account** tab on the login screen.

## Running Tests

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```
All **11 automated tests** cover auth/RBAC, document ACLs, PDF/DOCX/TXT parsing, Vision OCR on scanned PDFs, multi-session chat history, and cosine similarity retrieval.

## Hybrid OCR & `pgvector` Architecture

- **Hybrid PDF Extraction (`document_parser.py` + `ai_service.py`)**:
  - **Digital PDFs (`>= 40` chars/page)**: Extracted via PyMuPDF (`fitz`), with complex tables extracted into pipe-delimited rows via `pdfplumber`.
  - **Scanned / Image-Only PDFs (`< 40` chars/page)**: Rendered in memory at `200` DPI (`page.get_pixmap(dpi=200)`) and transcribed verbatim into Markdown + tables via **Gemini Vision (`gemini-3.5-flash-lite`)** (or OpenAI Vision when `AI_PROVIDER=openai`), capped at `MAX_OCR_PAGES=15` and flagged via `documents.ocr_used` (`· OCR` badge in UI).
- **Vector Storage (`database.py` + `rag_service.py`)**:
  - On startup, `init_db()` checks `pg_available_extensions` for `vector`. When `pgvector` is installed on PostgreSQL, `document_chunks.embedding` (`vector(3072)`) and native SQL cosine distance (`embedding <=> CAST(:qvec AS vector)`) are used; otherwise it automatically falls back to `embedding_json` + Python cosine similarity.

## Sample Data

Use any of the included sample files under `sample_data/`:
- `sample_data/Pharma_Market_Research_Report_Nov2026.docx` (multi-table market report)
- `sample_data/scanned_pharma_sample.pdf` (image-only scanned PDF for testing Vision OCR)
- `sample_data/pharmsight_market_report_2025.pdf` / `.txt`

Example questions to test:
- *What are the key findings of this report?*
- *Which pharmaceutical products are mentioned?*
- *What are the major market opportunities?*
- *What challenges are highlighted in the document?*
- *Summarize the competitive landscape.*
