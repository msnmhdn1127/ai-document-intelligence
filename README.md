# Enterprise AI Document Intelligence

[![CI](https://github.com/msnmhdn1127/ai-document-intelligence/actions/workflows/ci.yml/badge.svg)](https://github.com/msnmhdn1127/ai-document-intelligence/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-FastAPI-009688)
![Angular](https://img.shields.io/badge/frontend-Angular-dd0031)
![Claude](https://img.shields.io/badge/LLM-Claude-d97757)

Transform unstructured documents (contracts, invoices, insurance forms, PDFs, scans) into
validated, structured business data using OCR and multimodal large language models (Claude).
Every extracted value carries a confidence score and a source quote from the document, so
ungrounded values are flagged and routed to a human reviewer instead of reaching downstream
systems.

- OCR + native-text ingestion (PyMuPDF, Tesseract, PaddleOCR, Docling)
- Classification and field/table extraction with Claude, validated by Pydantic schemas
- Three extraction strategies: OCR text, page images (multimodal), or both (hybrid)
- Confidence scoring and grounding-based hallucination detection
- Human-in-the-loop review with an audit trail, batch processing, JSON/CSV/Excel exports
- Token, cost and latency accounting per document
- Angular dashboard
- CUAD benchmark comparing OCR-based vs multimodal LLM extraction
- Docker Compose locally, Azure Container Apps + PostgreSQL + Blob Storage in the cloud

## Screenshots

**Document review**: the source page next to every extracted field, with confidence,
grounding evidence and accept / correct / reject actions.

![Document review](docs/screenshots/review.png)

**Overview**: upload, extraction strategy, and live quality metrics (confidence,
hallucination rate, cost and latency per document).

![Overview dashboard](docs/screenshots/overview.png)

**Documents**: status, detected type and exports.

![Documents list](docs/screenshots/documents.png)

<details>
<summary><b>REST API</b> (OpenAPI / Swagger at <code>/docs</code>)</summary>

![API docs](docs/screenshots/api-docs.png)

</details>

## Architecture

```mermaid
flowchart LR
    UI["Angular dashboard<br/>upload · review · batches · exports"] -->|REST| API["FastAPI<br/>/documents /extractions /reviews<br/>/batches /exports /stats"]
    API --> ST[("Storage<br/>Azure Blob / local")]
    API --> DB[("PostgreSQL<br/>documents, fields, reviews")]
    API --> W["Pipeline worker"]

    subgraph Pipeline
        direction TB
        I["1. Ingest<br/>PyMuPDF text + page images"] --> O["2. OCR fallback<br/>Tesseract / PaddleOCR"]
        O --> C["3. Classify<br/>contract · invoice · insurance form"]
        C --> X["4. Extract with Claude<br/>ocr · multimodal · hybrid"]
        X --> V["5. Validate<br/>Pydantic schema per type"]
        V --> G["6. Ground<br/>fuzzy-match source quotes"]
        G --> S["7. Score confidence"]
        S --> R{"8. Route"}
    end

    W --> I
    R -->|confident + grounded| A["Auto-accepted"]
    R -->|low confidence / ungrounded| H["Human review queue"]
```

More detail and design decisions: [docs/ROADMAP.md](docs/ROADMAP.md).

## Results

### Sample invoice (end-to-end run)

A one-page digital invoice, hybrid strategy (page image + text), `claude-opus-5-5`.
This is the run shown in the screenshots above.

| Metric | Result |
|---|---|
| Classification | invoice, 99% confidence |
| Header fields | 13 of 13 present fields extracted, plus 1 correctly reported as not stated (vendor tax id) |
| Line items | 4 of 4 (description, quantity, unit price, amount) |
| Grounding | every extracted value matched to a quote in the document |
| Mean confidence | 99% |
| Hallucination rate | 0% |
| Tokens | 9,737 in / 1,360 out |
| Cost | $0.066 per document |
| Latency | 21.4 s per document |

Every field was auto-accepted, so nothing went to the review queue.

### CUAD contract benchmark

The evaluation harness in [`backend/eval/`](backend/eval) runs the same production pipeline
over CUAD v1 contracts (41 clause categories) with four strategies (keyword-rules baseline,
OCR text, multimodal, hybrid). It reports precision, recall, F1, field-level accuracy per
category, latency, cost per document and hallucination rate. Method, metrics and how to run
it: [docs/EVALUATION.md](docs/EVALUATION.md).

## Quick start

```bash
cp .env.example .env    # set ANTHROPIC_API_KEY
docker compose up --build
# dashboard http://localhost:8080 · API docs http://localhost:8000/docs
```

Development without Docker: see [backend/README.md](backend/README.md) and
[frontend/README.md](frontend/README.md). Azure: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Tech stack

| Layer | Technologies |
|---|---|
| Backend | Python, FastAPI, Pydantic, SQLAlchemy 2, PostgreSQL |
| Document processing | PyMuPDF, Tesseract, PaddleOCR (optional), Docling (optional) |
| LLM | Claude API, structured outputs validated by Pydantic |
| Frontend | Angular (standalone components), TypeScript |
| Infrastructure | Docker Compose, Azure Container Apps, Azure Database for PostgreSQL, Azure Blob Storage, Bicep |
| CI | GitHub Actions: backend tests, frontend build, Docker image builds |

## Repository layout

```
backend/    FastAPI app (app/), CUAD evaluation harness (eval/), tests
frontend/   Angular dashboard
infra/      Azure Bicep + deploy script
docs/       roadmap, evaluation, deployment, screenshots
```

## License

[MIT](LICENSE)
