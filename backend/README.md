# Backend (FastAPI)

```bash
uv venv && uv pip install -e ".[dev]"      # needs the tesseract binary on PATH
cp .env.example .env                       # defaults to SQLite + local storage if unset
uvicorn app.main:app --reload
pytest
```

Optional extras: `.[paddle]` for PaddleOCR, `.[docling]` for Docling layout parsing.

## Pipeline (phase 1)

Upload → magic-byte type check → original stored (local or Azure Blob) → each page is
rendered with PyMuPDF; pages with a native text layer keep it (plus detected tables),
pages without one are OCR'd (Tesseract by default, PaddleOCR optional) and get a mean
word confidence → pages and page images persisted.

## API

| Method | Path | |
|---|---|---|
| POST | `/api/documents` | multipart upload (`file`), starts processing |
| GET | `/api/documents` | list, filter by `status`, `doc_type`, `batch_id` |
| GET | `/api/documents/{id}` | detail with pages |
| POST | `/api/documents/{id}/process` | re-run processing |
| GET | `/api/documents/{id}/file` | original file |
| GET | `/api/documents/{id}/pages/{n}/image` | rendered page PNG |
| DELETE | `/api/documents/{id}` | delete document and blobs |
