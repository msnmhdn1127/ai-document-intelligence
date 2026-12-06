"""API request/response models."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models import DocumentStatus, TextSource


class PageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    number: int
    text: str
    text_source: TextSource
    ocr_engine: str | None
    ocr_confidence: float | None
    width: float
    height: float
    tables: list | None


class DocumentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    filename: str
    content_type: str
    size_bytes: int
    status: DocumentStatus
    doc_type: str | None
    page_count: int
    is_scanned: bool | None
    batch_id: str | None
    error: str | None
    ingest_ms: float | None
    classification_confidence: float | None
    current_extraction_id: str | None
    created_at: datetime
    updated_at: datetime


class DocumentDetail(DocumentSummary):
    pages: list[PageOut]


class DocumentList(BaseModel):
    items: list[DocumentSummary]
    total: int


class FieldOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    group: str
    value: str | None
    final_value: str | None
    source_quotes: list[str] | None
    page: int | None
    model_confidence: float
    grounding: str
    grounding_score: float
    validation_errors: list[str] | None
    confidence: float
    is_hallucination: bool
    needs_review: bool
    review_status: str
    corrected_value: str | None
    reviewed_by: str | None
    reviewed_at: datetime | None
    review_comment: str | None


class ExtractionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    strategy: str
    model: str
    doc_type: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    latency_ms: float
    field_count: int
    review_count: int
    hallucination_count: int
    mean_confidence: float | None
    error: str | None
    created_at: datetime


class ExtractionDetail(ExtractionSummary):
    classification: dict | None
    result: dict | None
    document_errors: list[str] | None
    fields: list[FieldOut]
