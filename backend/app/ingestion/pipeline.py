"""Ingestion stage: load pages, OCR the ones without a usable text layer, persist."""

import io
import logging
import time

from PIL import Image
from sqlalchemy.orm import Session

from app.config import get_settings
from app.ingestion.loader import load_document
from app.models import Document, DocumentStatus, Page, TextSource
from app.ocr import OCREngine, get_ocr_engine
from app.storage import StorageBackend, get_storage

log = logging.getLogger(__name__)


def page_image_key(document_id: str, number: int) -> str:
    return f"{document_id}/pages/{number:04d}.png"


def ingest_document(
    session: Session,
    document: Document,
    storage: StorageBackend | None = None,
    ocr: OCREngine | None = None,
) -> Document:
    settings = get_settings()
    storage = storage or get_storage()
    started = time.perf_counter()

    document.status = DocumentStatus.ingesting
    document.error = None
    session.commit()

    try:
        data = storage.get(document.storage_key)
        loaded = load_document(data, document.content_type, dpi=settings.render_dpi)
        document.pages.clear()
        ocr_pages = 0
        for lp in loaded:
            key = storage.put(page_image_key(document.id, lp.number), lp.image_png, "image/png")
            page = Page(
                number=lp.number,
                image_key=key,
                width=lp.width,
                height=lp.height,
                tables=lp.tables or None,
            )
            if len(lp.native_text) >= settings.ocr_min_native_chars:
                page.text = lp.native_text
                page.text_source = TextSource.native
            else:
                engine = ocr or get_ocr_engine()
                result = engine.recognize(Image.open(io.BytesIO(lp.image_png)))
                page.text = result.text
                page.text_source = TextSource.ocr if result.text.strip() else TextSource.none
                page.ocr_engine = result.engine
                page.ocr_confidence = result.confidence
                ocr_pages += 1
            document.pages.append(page)

        document.page_count = len(loaded)
        document.is_scanned = bool(loaded) and ocr_pages == len(loaded)
        document.status = DocumentStatus.ingested
    except Exception as exc:
        log.exception("ingestion failed for %s", document.id)
        document.status = DocumentStatus.failed
        document.error = f"ingestion: {exc}"
    finally:
        document.ingest_ms = (time.perf_counter() - started) * 1000
        session.commit()
    return document
