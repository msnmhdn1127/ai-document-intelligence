# Enterprise AI Document Intelligence

Transform unstructured documents (contracts, invoices, insurance forms, PDFs, scans) into
validated, structured business data using OCR and multimodal large language models (Claude).

- OCR + native-text ingestion (PyMuPDF, Tesseract, PaddleOCR, Docling)
- Classification and field/table extraction with Claude, validated by Pydantic schemas
- Confidence scoring and grounding-based hallucination detection
- Human-in-the-loop review, batch processing, JSON/CSV/Excel exports
- Angular dashboard
- CUAD benchmark comparing OCR-based vs multimodal LLM extraction

## Quick start

```bash
cp .env.example .env    # set ANTHROPIC_API_KEY
docker compose up --build
# dashboard http://localhost:8080 · API docs http://localhost:8000/docs
```

Development without Docker: see [backend/README.md](backend/README.md) and
[frontend/README.md](frontend/README.md). Azure: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Repository layout

```
backend/    FastAPI app (app/), CUAD evaluation harness (eval/), tests
frontend/   Angular dashboard
infra/      Azure Bicep + deploy script
docs/       roadmap, evaluation, deployment
```

See [docs/ROADMAP.md](docs/ROADMAP.md) for architecture and milestones and
[docs/EVALUATION.md](docs/EVALUATION.md) for the CUAD benchmark.
