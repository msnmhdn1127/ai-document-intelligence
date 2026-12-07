from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db import get_session
from app.extraction.schemas import DocType
from app.models import Document, Extraction
from app.schemas import ExtractionDetail, ExtractionSummary
from app.worker import extract_only

router = APIRouter(tags=["extractions"])


@router.post("/api/documents/{document_id}/extract", status_code=202)
def start_extraction(
    document_id: str,
    background: BackgroundTasks,
    strategy: Literal["ocr", "multimodal", "hybrid"] | None = None,
    doc_type: DocType | None = None,
    session: Session = Depends(get_session),
):
    doc = session.get(Document, document_id)
    if doc is None:
        raise HTTPException(404, "document not found")
    if not doc.page_count:
        raise HTTPException(409, "document has not been ingested yet")
    background.add_task(extract_only, document_id, strategy, doc_type.value if doc_type else None)
    return {"document_id": document_id, "strategy": strategy, "doc_type": doc_type}


@router.get("/api/documents/{document_id}/extractions", response_model=list[ExtractionSummary])
def list_extractions(document_id: str, session: Session = Depends(get_session)):
    return session.scalars(
        select(Extraction)
        .where(Extraction.document_id == document_id)
        .order_by(Extraction.created_at.desc())
    ).all()


@router.get("/api/extractions/{extraction_id}", response_model=ExtractionDetail)
def get_extraction(extraction_id: str, session: Session = Depends(get_session)):
    ext = session.scalar(
        select(Extraction)
        .where(Extraction.id == extraction_id)
        .options(selectinload(Extraction.fields))
    )
    if ext is None:
        raise HTTPException(404, "extraction not found")
    return ext
