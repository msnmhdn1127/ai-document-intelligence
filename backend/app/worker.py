"""Document processing entry point, run in the background after upload.

ingest (text + OCR) → classify + extract with Claude → quality layer → HITL routing.
"""

import logging

from app.config import get_settings
from app.db import SessionLocal
from app.extraction.prompts import Strategy
from app.extraction.schemas import DocType
from app.extraction.service import extract_document
from app.ingestion.pipeline import ingest_document
from app.models import Document, DocumentStatus

log = logging.getLogger(__name__)


def process_document(
    document_id: str,
    strategy: str | None = None,
    doc_type: str | None = None,
    extract: bool | None = None,
) -> None:
    with SessionLocal() as session:
        document = session.get(Document, document_id)
        if document is None:
            log.warning("document %s vanished before processing", document_id)
            return
        if document.status not in (DocumentStatus.ingested,) or not document.pages:
            ingest_document(session, document)
            if document.status == DocumentStatus.failed:
                return
        if extract if extract is not None else get_settings().auto_extract:
            extract_document(
                session,
                document,
                strategy=Strategy(strategy) if strategy else None,
                doc_type=DocType(doc_type) if doc_type else None,
            )


def extract_only(document_id: str, strategy: str | None = None, doc_type: str | None = None):
    with SessionLocal() as session:
        document = session.get(Document, document_id)
        if document is None:
            return
        extract_document(
            session,
            document,
            strategy=Strategy(strategy) if strategy else None,
            doc_type=DocType(doc_type) if doc_type else None,
        )


def process_batch(batch_id: str, document_ids: list[str], strategy: str | None = None) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from datetime import UTC, datetime

    from app.models import Batch

    workers = max(1, get_settings().batch_concurrency)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for future in [pool.submit(process_document, d, strategy) for d in document_ids]:
            try:
                future.result()
            except Exception:  # one bad document must not stop the batch
                log.exception("batch %s: document failed", batch_id)
    with SessionLocal() as session:
        batch = session.get(Batch, batch_id)
        if batch:
            batch.finished_at = datetime.now(UTC)
            session.commit()
