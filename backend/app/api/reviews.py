from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.db import get_session
from app.models import Document, ExtractedField, Extraction, ReviewEvent, ReviewStatus
from app.review import ReviewAction, ReviewError, accept_all, apply_review
from app.schemas import FieldOut

router = APIRouter(tags=["review"])


class ReviewRequest(BaseModel):
    action: ReviewAction
    reviewer: str
    corrected_value: str | None = None
    comment: str | None = None


class QueueItem(BaseModel):
    document_id: str
    filename: str
    doc_type: str | None
    extraction_id: str
    field: FieldOut


class ReviewEventOut(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    field_id: int
    action: str
    old_value: str | None
    new_value: str | None
    reviewer: str
    comment: str | None
    created_at: object


@router.get("/api/reviews/queue", response_model=list[QueueItem])
def review_queue(
    doc_type: str | None = None,
    hallucinations_only: bool = False,
    limit: int = Query(100, le=1000),
    session: Session = Depends(get_session),
):
    """Pending fields on each document's current extraction, lowest confidence first."""
    stmt = (
        select(ExtractedField, Document)
        .join(Extraction, ExtractedField.extraction_id == Extraction.id)
        .join(Document, Document.current_extraction_id == Extraction.id)
        .where(ExtractedField.review_status == ReviewStatus.pending)
        .order_by(ExtractedField.confidence)
        .limit(limit)
    )
    if doc_type:
        stmt = stmt.where(Document.doc_type == doc_type)
    if hallucinations_only:
        stmt = stmt.where(ExtractedField.is_hallucination.is_(True))
    return [
        QueueItem(
            document_id=doc.id,
            filename=doc.filename,
            doc_type=doc.doc_type,
            extraction_id=f.extraction_id,
            field=FieldOut.model_validate(f),
        )
        for f, doc in session.execute(stmt).all()
    ]


@router.post("/api/fields/{field_id}/review", response_model=FieldOut)
def review_field(field_id: int, body: ReviewRequest, session: Session = Depends(get_session)):
    field = session.scalar(
        select(ExtractedField)
        .where(ExtractedField.id == field_id)
        .options(joinedload(ExtractedField.extraction))
    )
    if field is None:
        raise HTTPException(404, "field not found")
    try:
        return apply_review(
            session, field, body.action, body.reviewer, body.corrected_value, body.comment
        )
    except ReviewError as exc:
        raise HTTPException(422, str(exc)) from exc


class AcceptAllRequest(BaseModel):
    reviewer: str


@router.post("/api/documents/{document_id}/review/accept-all")
def accept_all_fields(
    document_id: str, body: AcceptAllRequest, session: Session = Depends(get_session)
):
    doc = session.get(Document, document_id)
    if doc is None:
        raise HTTPException(404, "document not found")
    try:
        n = accept_all(session, doc, body.reviewer)
    except ReviewError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"accepted": n, "status": doc.status}


@router.get("/api/documents/{document_id}/review/history", response_model=list[ReviewEventOut])
def review_history(document_id: str, session: Session = Depends(get_session)):
    return session.scalars(
        select(ReviewEvent)
        .where(ReviewEvent.document_id == document_id)
        .order_by(ReviewEvent.created_at)
    ).all()
