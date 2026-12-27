# NEXUS AI — Intelligent Document Research Assistant

NEXUS AI is a full-stack Retrieval-Augmented Generation (RAG) document research assistant inspired by Apple product design and macOS. Upload PDFs, inspect extracted text and vector embeddings, search semantically across multiple documents, preview cited PDF pages directly, and ask grounded questions powered by **FastAPI**, **PyMuPDF**, **Sentence Transformers**, **ChromaDB**, **Google Gemini (`google-genai`)**, and **React + Vite**.

---

## Features

- **Editorial Landing Page & Workspace UI:** Minimal Apple-inspired light and dark themes, responsive mobile navigation, and clean typography.
- **Full PDF Lifecycle:** Drag-and-drop or browse PDFs (on `/documents`, `/dashboard`, or directly via the paperclip icon inside `/chat`) to automatically **upload → extract & chunk → embed & index**.
- **In-App PDF Preview & Citation Jumps:** Click **`Preview PDF`** in the library or **`View PDF at page N`** on any source citation to open the exact PDF page with the cited excerpt shown above it.
- **Multi-Document Grounded Chat:** Toggle **Scope Chips** to query all indexed PDFs or filter to specific PDFs (`document_ids`). Balanced per-document retrieval and filename-aware matching prevent one PDF from crowding out another.
- **Strict No-Answer Gating:** Two-layer protection (`MIN_RELEVANCE_SCORE = 0.15` + structured JSON support validation) returns `status: "not_found"` and `sources: []` when the answer is not in your documents — preventing hallucinated answers and irrelevant citations.
- **Rich Markdown & Math Rendering:** Safe React rendering (`react-markdown`, `remark-gfm`, `remark-math`, `rehype-katex`) supporting headings, tables, code blocks, clickable links, inline `$...$` math, and centered `$$...$$` equations.
- **Chat History Management:** URL-synced threads (`/chat/:conversationId`), search filter, inline rename, delete, Markdown export (`.md`), copy answer, retry failed queries, and stop generation (`AbortController`).
- **Semantic Search Page (`/search`):** Query ChromaDB directly with adjustable `top_k` and document filtering (no Gemini quota spent).
- **Live RAG Evaluation Dashboard (`/evaluation`):** Genuine ChromaDB vector counts, average words per chunk, storage footprints, and a runnable live retrieval benchmark measuring real cosine scores and millisecond latency.
- **Phase 7 Jupyter Notebooks (`notebooks/`):** Five executable step-by-step notebooks covering extraction, chunking, embeddings, vector search, and end-to-end RAG evaluation.

---

## Technology Stack

| Layer | Technologies |
| --- | --- |
| **Frontend** | React 18, Vite 6, React Router 6, CSS custom properties (light/dark), Lucide React, `react-markdown`, `remark-gfm`, `remark-math`, `rehype-katex`, KaTeX |
| **Backend** | Python 3.11+, FastAPI, Uvicorn, Pydantic, `python-dotenv`, `python-multipart` |
| **PDF Ingestion** | PyMuPDF (`pymupdf`) with 1-based page tracking & overlapping word chunker (`800` words / `120` overlap) |
| **Embeddings & Vector DB** | Sentence Transformers (`sentence-transformers/all-MiniLM-L6-v2`, 384-D L2-normalized), persistent local ChromaDB (`nexus_documents`) |
| **LLM** | Google Gemini via the official `google-genai` Python SDK (default `gemini-3.5-flash-lite`) |
| **Experiments** | JupyterLab, `ipykernel`, Pandas, Matplotlib |

---

## Architecture Overview

```text
Upload PDF
  → PyMuPDF Page Extraction (1-based page numbers, empty-page handling)
  → Word-Based Chunking (800 words, 120-word overlap, rich metadata)
  → Sentence Transformers Embeddings (all-MiniLM-L6-v2, 384-D L2-normalized)
  → Persistent ChromaDB Storage (backend/storage/chroma/)

User Question (React UI)
  → POST /api/chat (FastAPI)
  → Query Embedding (same model)
  → Balanced / Filename-Aware Retrieval (ChromaDB)
  → Pre-LLM Relevance Gate (MIN_RELEVANCE_SCORE = 0.15)
  → Grounded Gemini Prompt (strict system instruction)
  → Structured JSON Response (supported, answer, used_source_numbers)
  → Validated Page-Deduplicated Source Citations → UI + KaTeX + PDF Jump
```

---

## Project Folder Structure

```text
NEXUS-AI/
  .gitignore
  README.md
  backend/
    .env.example              # Safe environment variable template
    requirements.txt          # Backend Python dependencies
    app/
      main.py                 # FastAPI app, CORS, error handler, routers
      config.py               # Environment settings & storage paths
      models/
        schemas.py            # Pydantic request/response schemas
      ingestion/
        pdf_extractor.py      # PyMuPDF page-wise text extraction
        chunker.py            # Overlapping word-based chunker
      vectorstore/
        embeddings.py         # Lazy Sentence Transformers cache
        chroma_store.py       # Persistent ChromaDB wrapper
      services/
        document_processing_service.py  # Atomic registry + extraction orchestration
        indexing_service.py             # Extraction → embed → ChromaDB upsert
        llm_service.py                  # Official google-genai client wrapper
        chat_service.py                 # Grounded multi-PDF RAG pipeline
      routes/
        health.py             # GET /api/health
        documents.py          # Upload, list, file preview, process, index, delete
        search.py             # POST /api/search
        chat.py               # POST /api/chat
        evaluation.py         # GET /api/evaluation/stats, POST /api/evaluation/run-retrieval
    storage/
      uploads/.gitkeep        # Uploaded PDFs (gitignored)
      chroma/.gitkeep         # Persistent ChromaDB files (gitignored)
    tests/
      test_api_endpoints.py
      test_multi_pdf_rag.py
      test_no_answer_handling.py
  frontend/
    index.html
    package.json
    vite.config.js
    src/
      App.jsx
      main.jsx
      components/             # Reusable UI, Chat, PDF viewer, Upload, Citations
      context/                # AppContext (live API state) & ThemeContext
      data/                   # Defaults, suggested prompts, roadmap metadata
      hooks/                  # useDocuments & useChat
      layouts/                # MainLayout
      pages/                  # Landing, Dashboard, Chat, Documents, Search, Evaluation, Settings
      services/               # api.js (centralized FastAPI client)
      styles/                 # Modular CSS files (global, landing, dashboard, chat, documents)
  notebooks/
    requirements.txt          # Notebook-only deps (ipykernel, jupyterlab, pandas, matplotlib)
    01_data_extraction.ipynb
    02_text_chunking.ipynb
    03_embeddings.ipynb
    04_vector_search.ipynb
    05_rag_pipeline.ipynb
```

---

## Prerequisites

- **Python 3.11+**
- **Node.js 18+** and **npm**
- A **Google Gemini API key** from Google AI Studio (kept strictly in `backend/.env`)

---

## Local Installation & Setup

### 1. Configure Backend Environment

Copy `backend/.env.example` to `backend/.env` and add your Gemini API key:

```powershell
Copy-Item backend\.env.example backend\.env
```

Open `backend/.env` and update:

```env
GEMINI_API_KEY="your_real_gemini_api_key"
GEMINI_MODEL="gemini-3.5-flash-lite"
```

> **Security:** Never commit `backend/.env` or place API keys in frontend code. `backend/.env` is already excluded by `.gitignore`.

### 2. Install Backend Dependencies

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\pip.exe install -r backend\requirements.txt
```

*(On macOS/Linux, use `python3 -m venv backend/.venv` and `backend/.venv/bin/pip install -r backend/requirements.txt`.)*

### 3. Install Frontend Dependencies

```powershell
npm --prefix frontend install
```

---

## Running the Application

Open two terminals from the repository root:

**Terminal 1 — FastAPI Backend:**

```powershell
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

- Health check: `http://127.0.0.1:8000/api/health`
- Interactive Swagger docs: `http://127.0.0.1:8000/docs`

**Terminal 2 — React Frontend (Vite):**

```powershell
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173
```

- App URL: `http://127.0.0.1:5173/`

*(Optional: set `VITE_API_BASE_URL` in `frontend/.env` if your backend runs on a different URL.)*

---

## Running Backend Tests & Frontend Build

```powershell
# Run all backend unit & API integration tests (isolated temp storage)
backend\.venv\Scripts\python.exe -m unittest backend/tests/test_no_answer_handling.py backend/tests/test_multi_pdf_rag.py backend/tests/test_api_endpoints.py -v

# Build the React frontend for production
npm --prefix frontend run build
```

---

## Jupyter Notebooks (Experiments & Walkthrough)

Install notebook-only packages into `backend/.venv` and register the kernel:

```powershell
backend\.venv\Scripts\pip.exe install -r notebooks\requirements.txt
backend\.venv\Scripts\python.exe -m ipykernel install --user --name nexus-ai --display-name "NEXUS AI (Python 3.11)"
backend\.venv\Scripts\jupyter.exe lab notebooks
```

Recommended reading order:
1. `01_data_extraction.ipynb` — PyMuPDF extraction & empty-page detection
2. `02_text_chunking.ipynb` — Whole-word chunking, overlap & metadata
3. `03_embeddings.ipynb` — 384-D normalized vectors & cosine similarity
4. `04_vector_search.ipynb` — Read-only ChromaDB inspection & top-k filtering
5. `05_rag_pipeline.ipynb` — End-to-end grounded RAG evaluation

---

## API Endpoint Reference

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/` | API welcome & metadata |
| `GET` | `/api/health` | Backend status, storage readiness, and safe `gemini_configured` boolean |
| `POST` | `/api/documents/upload` | Validate & store a PDF (`multipart/form-data`, streaming size guard) |
| `GET` | `/api/documents` | List uploaded documents and processing/indexing status |
| `GET` | `/api/documents/{document_id}/file` | Serve an uploaded PDF inline for in-app preview (`nosniff`) |
| `POST` | `/api/documents/{document_id}/process` | Extract PDF text & split into overlapping word chunks |
| `POST` | `/api/documents/{document_id}/index` | Embed chunks & store vectors in persistent ChromaDB |
| `DELETE` | `/api/documents/{document_id}` | Delete PDF file, metadata entry, and associated vectors |
| `POST` | `/api/search` | Direct semantic search over ChromaDB (`question`, optional `document_id`, `top_k`) |
| `POST` | `/api/chat` | Grounded multi-PDF RAG chat (`question`, optional `document_id`/`document_ids`, `top_k`) |
| `GET` | `/api/evaluation/stats` | Live document, chunk, word, storage, and config metrics |
| `POST` | `/api/evaluation/run-retrieval` | Measure real retrieval latency, cosine scores, and gate pass rate |

---

## Screenshots

> *Add screenshots after running the app locally (store images under a `docs/screenshots/` folder and update the links below).*

- Landing Page: `![Landing Page](docs/screenshots/landing.png)`
- Overview Dashboard: `![Dashboard](docs/screenshots/dashboard.png)`
- Grounded Chat with Citations & Math: `![Chat Interface](docs/screenshots/chat.png)`
- In-App PDF Citation Viewer: `![PDF Viewer](docs/screenshots/pdf-viewer.png)`
- Semantic Search & Evaluation Dashboard: `![Evaluation Dashboard](docs/screenshots/evaluation.png)`

---

## Future Improvements

- OCR support for scanned PDFs and embedded screenshots (currently PyMuPDF extracts selectable text only).
- Multi-turn conversational query rewriting for follow-up questions.
- Hybrid keyword (BM25) + dense vector reranking for larger corpora.
- Production database and cloud object storage for multi-user deployment.
- Frontend code-splitting (`manualChunks`) to reduce main bundle size (KaTeX + Markdown).
- Containerization (`Dockerfile` / `docker-compose.yml`) and CI workflow for automated tests.
