"""Human-in-the-loop review: apply decisions to fields, keep an audit trail, close documents."""

from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Document,
    DocumentStatus,
    ExtractedField,
    Extraction,
    ReviewEvent,
    ReviewStatus,
)


class ReviewAction(StrEnum):
    accept = "accept"
    correct = "correct"
    reject = "reject"


class ReviewError(ValueError):
    pass


_STATUS = {
    ReviewAction.accept: ReviewStatus.accepted,
    ReviewAction.correct: ReviewStatus.corrected,
    ReviewAction.reject: ReviewStatus.rejected,
}


def apply_review(
    session: Session,
    field: ExtractedField,
    action: ReviewAction,
    reviewer: str,
    corrected_value: str | None = None,
    comment: str | None = None,
) -> ExtractedField:
    if action == ReviewAction.correct and corrected_value is None:
        raise ReviewError("corrected_value is required for a correction")
    extraction = field.extraction
    old = field.final_value
    field.review_status = _STATUS[action]
    field.corrected_value = corrected_value if action == ReviewAction.correct else None
    field.reviewed_by = reviewer
    field.reviewed_at = datetime.now(UTC)
    field.review_comment = comment
    session.add(
        ReviewEvent(
            field_id=field.id,
            document_id=extraction.document_id,
            action=action.value,
            old_value=old,
            new_value=field.final_value,
            reviewer=reviewer,
            comment=comment,
        )
    )
    session.flush()
    refresh_document_status(session, extraction)
    session.commit()
    return field


def pending_count(session: Session, extraction_id: str) -> int:
    return len(
        session.scalars(
            select(ExtractedField.id).where(
                ExtractedField.extraction_id == extraction_id,
                ExtractedField.review_status == ReviewStatus.pending,
            )
        ).all()
    )


def refresh_document_status(session: Session, extraction: Extraction) -> None:
    document = session.get(Document, extraction.document_id)
    if document is None or document.current_extraction_id != extraction.id:
        return
    if document.status == DocumentStatus.needs_review and not pending_count(session, extraction.id):
        document.status = DocumentStatus.completed


def accept_all(session: Session, document: Document, reviewer: str) -> int:
    if not document.current_extraction_id:
        raise ReviewError("document has no extraction")
    fields = session.scalars(
        select(ExtractedField).where(
            ExtractedField.extraction_id == document.current_extraction_id,
            ExtractedField.review_status == ReviewStatus.pending,
        )
    ).all()
    for f in fields:
        apply_review(session, f, ReviewAction.accept, reviewer, comment="bulk accept")
    if not fields:
        refresh_document_status(session, session.get(Extraction, document.current_extraction_id))
        session.commit()
    return len(fields)
