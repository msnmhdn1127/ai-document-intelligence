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

## Extraction (phase 2)

```
classify (Claude, effort=low, first 3 pages)  →  extract (Claude, Pydantic schema per type)
   →  validate (types, dates, invoice arithmetic, page ranges)
   →  ground (every value's verbatim quote fuzzy-matched against the page text)
   →  score (model confidence · grounding · validation · OCR quality)  →  HITL routing
```

- Schemas: `app/extraction/schemas.py` (contract with the 41 CUAD categories, invoice with
  line items, insurance form, generic key/values; tables on all of them).
- Prompts: `app/extraction/prompts.py`. Strategies: `ocr` (page text only),
  `multimodal` (page images only), `hybrid` (both, default).
- Model: `claude-opus-5-5` with adaptive thinking, structured outputs via
  `client.beta.messages.parse`, and server-side refusal fallbacks. Cost is computed from
  the response's token usage and the pricing table in `app/extraction/llm.py`.
- A field is a **hallucination** when it has a value but no quote, or its quote isn't in
  the document (`ungrounded` / `unsupported`). A field **needs review** when its combined
  confidence is below `DOCINTEL_REVIEW_THRESHOLD` (0.75), it is a hallucination, or it
  failed validation.

| Method | Path | |
|---|---|---|
| POST | `/api/documents/{id}/extract?strategy=&doc_type=` | run (or re-run) extraction |
| GET | `/api/documents/{id}/extractions` | extraction runs for a document |
| GET | `/api/extractions/{id}` | result, fields, grounding, confidence, cost, latency |

## Review, batches, exports (phase 3)

| Method | Path | |
|---|---|---|
| GET | `/api/reviews/queue?doc_type=&hallucinations_only=` | pending fields, lowest confidence first |
| POST | `/api/fields/{id}/review` | `{action: accept\|correct\|reject, reviewer, corrected_value?, comment?}` |
| POST | `/api/documents/{id}/review/accept-all` | accept every pending field |
| GET | `/api/documents/{id}/review/history` | audit trail |
| POST | `/api/batches` | multipart `files[]`, `name?`, `strategy?`; processed concurrently |
| GET | `/api/batches`, `/api/batches/{id}` | progress, status counts, cost |
| GET | `/api/exports?format=json\|csv\|xlsx&batch_id=&doc_type=&document_ids=` | bulk export |
| GET | `/api/documents/{id}/export?format=` | single document |
| GET | `/api/stats` | dashboard aggregates (cost, latency, confidence, hallucination rate) |

A document whose extraction has pending fields is `needs_review`; it becomes `completed`
when the last pending field is reviewed. Exports use the final value (correction, or
nothing if rejected). The Excel export has Summary, Fields (pending rows highlighted),
Line Items and Clauses sheets. In Excel, amounts, quantities and dates are written as real
numbers and dates (`#,##0.00` for money, `yyyy-mm-dd` for dates) so they sum and sort;
a value that does not parse cleanly is kept as text. JSON and CSV keep values as extracted.
