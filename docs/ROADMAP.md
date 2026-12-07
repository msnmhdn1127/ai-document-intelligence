# Enterprise AI Document Intelligence — Roadmap

Objective: turn unstructured documents (contracts, invoices, insurance forms, PDFs, scans)
into validated, structured business data, and measure how well OCR-based and multimodal-LLM
extraction do it.

## Decisions

| Area | Choice | Why |
|---|---|---|
| Backend | **FastAPI** (not ASP.NET Core) | The rest of the stack (OCR, PyMuPDF, Docling, Pydantic, eval) is Python; one language keeps schemas shared between API, pipeline and eval. |
| LLM | Claude API, `claude-opus-5-5` by default (configurable) | Current default Opus model; $4 / $20 per MTok in/out. Model id and prices live in one config table so cost-per-document is computed, not guessed. |
| Structured output | `client.messages.parse(output_format=<PydanticModel>)` | Schema-constrained decoding plus Pydantic validation on our side. |
| OCR | Tesseract (default), PaddleOCR (optional extra) | Tesseract is light and in the Docker image; PaddleOCR is heavier, installed via `pip install .[paddle]`. |
| Parsing | PyMuPDF for native text + page rendering; Docling optional for layout/tables | PyMuPDF is fast and dependency-free; Docling adds table structure when installed. |
| DB | PostgreSQL via SQLAlchemy 2 (SQLite for tests/dev) | |
| Storage | Azure Blob Storage, with a local-filesystem backend for dev/tests | Same interface, chosen by config. |
| Frontend | Angular (standalone components) | |
| Deploy | Docker Compose locally; Azure Container Apps + Azure Database for PostgreSQL + Blob | |

## Architecture

```
            ┌──────────── Angular dashboard ────────────┐
            │ upload · queue · review (HITL) · exports · metrics
            └───────────────────┬───────────────────────┘
                                │ REST
┌───────────────────────────────▼─────────────────────────────────┐
│ FastAPI                                                         │
│  /documents  /batches  /extractions  /reviews  /exports  /stats │
└──┬───────────────┬───────────────────┬──────────────────────────┘
   │               │                   │
   │  Storage      │  Pipeline (worker) │  PostgreSQL
   │  (Blob/local) │                   │  documents, pages, extractions,
   │               ▼                   │  fields, reviews, batches
   │   1. ingest: type sniff, PyMuPDF text + page images
   │   2. OCR when a page has no text layer (Tesseract / PaddleOCR)
   │   3. classify: contract / invoice / insurance_form / other
   │   4. extract with Claude, one of two strategies:
   │        a. "ocr"        — OCR/native text → Claude (text only)
   │        b. "multimodal" — page images (+ text) → Claude
   │   5. validate: Pydantic schema per doc type
   │   6. ground: every field carries a source quote; quotes are
   │      fuzzy-matched against the document text → hallucination flag
   │   7. score: confidence = f(model self-report, grounding, validation)
   │   8. route: low-confidence / ungrounded fields → HITL review queue
   └──────────────────────────────────────────────────────────────────
```

## Milestones (one PR each)

1. **Scaffold, ingestion and OCR** — repo layout, FastAPI app, config, DB models, storage
   backends (local + Azure Blob), PDF/image ingestion with PyMuPDF, per-page OCR fallback
   (Tesseract, PaddleOCR optional), upload + list + get document endpoints, tests.
2. **Claude extraction** — Pydantic schemas (contract incl. CUAD clause categories, invoice
   with line-item tables, insurance form), classification, prompt/context engineering
   (system prompt, per-type field guide, page-tagged context), the two extraction
   strategies, schema validation, grounding-based hallucination detection, confidence
   scoring, token/cost/latency accounting.
3. **Human-in-the-loop, batch, exports** — review queue, accept/correct/reject per field
   with audit trail, batch upload and concurrent background processing, JSON / CSV / Excel
   exports, dashboard stats. (Follow-up: a Message Batches API mode for 50% lower cost on
   non-urgent batches.)
4. **Angular dashboard** — upload, processing queue, document view with fields and
   confidence, review screen, batch status, metrics.
5. **CUAD evaluation harness** — loader for CUAD v1 (41 clause categories), runner that
   executes both strategies over a sample, metrics: precision, recall, F1, field-level
   accuracy by category, latency, cost per document, hallucination rate; Markdown/CSV report.
6. **Docker and Azure deployment** — production Dockerfiles, compose stack (Postgres,
   Azurite), Azure Bicep for Container Apps + PostgreSQL Flexible Server + Storage, CI.
