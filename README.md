# Enterprise AI Document Intelligence

Transform unstructured documents (contracts, invoices, insurance forms, PDFs, scans) into
validated, structured business data using OCR and multimodal large language models (Claude).

- OCR + native-text ingestion (PyMuPDF, Tesseract, PaddleOCR, Docling)
- Classification and field/table extraction with Claude, validated by Pydantic schemas
- Confidence scoring and grounding-based hallucination detection
- Human-in-the-loop review, batch processing, JSON/CSV/Excel exports
- Angular dashboard
- CUAD benchmark comparing OCR-based vs multimodal LLM extraction

See [docs/ROADMAP.md](docs/ROADMAP.md) for architecture and milestones and
[docs/EVALUATION.md](docs/EVALUATION.md) for the CUAD benchmark.
