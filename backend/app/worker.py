"""Document processing entry point, run in the background after upload.

Phase 1 runs ingestion (text + OCR). Later phases append classification and extraction.
"""

import logging

from app.db import SessionLocal
from app.ingestion.pipeline import ingest_document
from app.models import Document, DocumentStatus

log = logging.getLogger(__name__)


def process_document(document_id: str) -> None:
    with SessionLocal() as session:
        document = session.get(Document, document_id)
        if document is None:
            log.warning("document %s vanished before processing", document_id)
            return
        ingest_document(session, document)
        if document.status == DocumentStatus.failed:
            return
