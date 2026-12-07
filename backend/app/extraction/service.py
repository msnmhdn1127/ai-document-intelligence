"""Classify + extract a document with Claude, run the quality layer, persist the result."""

import logging
import time
from dataclasses import dataclass

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import get_settings
from app.extraction import quality
from app.extraction.llm import LLMResult, MessagesClient, Usage, cost_usd, structured_call
from app.extraction.prompts import (
    SYSTEM_PROMPT,
    PageContext,
    Strategy,
    classification_messages,
    extraction_messages,
)
from app.extraction.schemas import SCHEMAS, Classification, DocType
from app.models import (
    Document,
    DocumentStatus,
    ExtractedField,
    Extraction,
    ReviewStatus,
)
from app.storage import StorageBackend, get_storage

log = logging.getLogger(__name__)


@dataclass
class ExtractionOutcome:
    doc_type: DocType
    classification: Classification | None
    parsed: BaseModel
    records: list[quality.FieldRecord]
    document_errors: list[str]
    model: str
    usage: Usage
    cost_usd: float
    latency_ms: float


def page_contexts(
    document: Document, strategy: Strategy, storage: StorageBackend | None = None
) -> list[PageContext]:
    storage = storage or get_storage()
    need_images = strategy in (Strategy.multimodal, Strategy.hybrid)
    return [
        PageContext(
            number=p.number,
            text=p.text,
            text_source=p.text_source.value,
            ocr_confidence=p.ocr_confidence,
            image_png=storage.get(p.image_key) if need_images and p.image_key else None,
            tables=p.tables,
        )
        for p in document.pages
    ]


def classify(
    filename: str,
    pages: list[PageContext],
    strategy: Strategy,
    client: MessagesClient | None = None,
) -> LLMResult[Classification]:
    return structured_call(
        schema=Classification,
        system=SYSTEM_PROMPT,
        messages=classification_messages(filename, pages, strategy),
        max_tokens=4000,
        effort="low",
        client=client,
    )


def run_extraction(
    filename: str,
    pages: list[PageContext],
    strategy: Strategy,
    doc_type: DocType | None = None,
    client: MessagesClient | None = None,
) -> ExtractionOutcome:
    """Pure pipeline (no DB): used by the API worker and by the evaluation harness."""
    started = time.perf_counter()
    usage = Usage()
    models: list[str] = []
    cost = 0.0
    classification = None

    if doc_type is None:
        c = classify(filename, pages, strategy, client)
        classification = c.parsed
        doc_type = classification.doc_type
        usage, cost = usage + c.usage, cost + c.cost_usd
        models.append(c.model)

    schema = SCHEMAS[doc_type]
    max_tokens = 32000 if doc_type == DocType.contract else 16000
    e = structured_call(
        schema=schema,
        system=SYSTEM_PROMPT,
        messages=extraction_messages(filename, pages, strategy, doc_type),
        max_tokens=max_tokens,
        client=client,
    )
    usage, cost = usage + e.usage, cost + e.cost_usd
    models.append(e.model)

    records = quality.flatten(e.parsed)
    doc_errors = quality.validate(e.parsed, records, page_count=len(pages))
    quality.ground(records, {p.number: p.text for p in pages})
    ocr_conf = {p.number: p.ocr_confidence for p in pages if p.text_source == "ocr"}
    if strategy == Strategy.multimodal:
        ocr_conf = {}  # the model read the image; OCR quality only affects grounding text
    quality.score(records, ocr_conf, get_settings().review_threshold)

    return ExtractionOutcome(
        doc_type=doc_type,
        classification=classification,
        parsed=e.parsed,
        records=records,
        document_errors=doc_errors,
        model=models[-1],
        usage=usage,
        cost_usd=cost,
        latency_ms=(time.perf_counter() - started) * 1000,
    )


def extract_document(
    session: Session,
    document: Document,
    strategy: Strategy | None = None,
    doc_type: DocType | None = None,
    client: MessagesClient | None = None,
    storage: StorageBackend | None = None,
) -> Extraction:
    settings = get_settings()
    strategy = Strategy(strategy or settings.default_strategy)
    document.status = DocumentStatus.extracting
    session.commit()

    extraction = Extraction(
        document_id=document.id,
        strategy=strategy.value,
        model=settings.anthropic_model,
        doc_type=(doc_type or DocType.other).value,
    )
    try:
        pages = page_contexts(document, strategy, storage)
        out = run_extraction(document.filename, pages, strategy, doc_type, client)
    except Exception as exc:
        log.exception("extraction failed for %s", document.id)
        extraction.error = str(exc)
        session.add(extraction)
        document.status = DocumentStatus.failed
        document.error = f"extraction: {exc}"
        session.commit()
        return extraction

    extraction.model = out.model
    extraction.doc_type = out.doc_type.value
    extraction.classification = out.classification.model_dump() if out.classification else None
    extraction.result = out.parsed.model_dump(mode="json")
    extraction.document_errors = out.document_errors or None
    extraction.input_tokens = out.usage.input_tokens + out.usage.cache_read_tokens
    extraction.output_tokens = out.usage.output_tokens
    extraction.cost_usd = round(out.cost_usd, 6)
    extraction.latency_ms = round(out.latency_ms, 1)
    for r in out.records:
        extraction.fields.append(
            ExtractedField(
                name=r.name,
                group=r.group,
                value=r.value,
                source_quotes=r.quotes or None,
                page=r.page,
                model_confidence=r.model_confidence,
                grounding=r.grounding.value,
                grounding_score=r.grounding_score,
                validation_errors=r.validation_errors or None,
                confidence=r.confidence,
                is_hallucination=r.is_hallucination,
                needs_review=r.needs_review,
                review_status=ReviewStatus.pending
                if r.needs_review
                else ReviewStatus.auto_accepted,
            )
        )
    filled = [r for r in out.records if r.value is not None]
    extraction.field_count = len(filled)
    extraction.review_count = sum(r.needs_review for r in out.records)
    extraction.hallucination_count = sum(r.is_hallucination for r in out.records)
    extraction.mean_confidence = (
        round(sum(r.confidence for r in filled) / len(filled), 3) if filled else None
    )
    session.add(extraction)
    session.flush()

    document.doc_type = out.doc_type.value
    document.classification_confidence = (
        out.classification.confidence if out.classification else None
    )
    document.current_extraction_id = extraction.id
    document.error = None
    document.status = (
        DocumentStatus.needs_review
        if extraction.review_count or out.document_errors
        else DocumentStatus.completed
    )
    session.commit()
    return extraction


__all__ = ["ExtractionOutcome", "cost_usd", "extract_document", "page_contexts", "run_extraction"]
