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
    created_at: datetime
    updated_at: datetime


class DocumentDetail(DocumentSummary):
    pages: list[PageOut]


class DocumentList(BaseModel):
    items: list[DocumentSummary]
    total: int
