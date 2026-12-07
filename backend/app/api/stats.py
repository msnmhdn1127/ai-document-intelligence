from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import Document, ExtractedField, Extraction, ReviewStatus

router = APIRouter(tags=["stats"])


@router.get("/api/stats")
def stats(session: Session = Depends(get_session)):
    """Aggregates for the dashboard, over each document's current extraction."""
    by_status = dict(
        session.execute(select(Document.status, func.count()).group_by(Document.status)).all()
    )
    by_type = dict(
        session.execute(
            select(Document.doc_type, func.count())
            .where(Document.doc_type.is_not(None))
            .group_by(Document.doc_type)
        ).all()
    )
    current = select(Document.current_extraction_id).where(
        Document.current_extraction_id.is_not(None)
    )
    agg = session.execute(
        select(
            func.count(Extraction.id),
            func.coalesce(func.sum(Extraction.cost_usd), 0.0),
            func.avg(Extraction.cost_usd),
            func.avg(Extraction.latency_ms),
            func.avg(Extraction.mean_confidence),
            func.coalesce(func.sum(Extraction.field_count), 0),
            func.coalesce(func.sum(Extraction.hallucination_count), 0),
        ).where(Extraction.id.in_(current))
    ).one()
    n_ext, total_cost, avg_cost, avg_latency, avg_conf, n_fields, n_halluc = agg
    by_strategy = [
        {
            "strategy": s,
            "extractions": n,
            "avg_cost_usd": c,
            "avg_latency_ms": lat,
            "avg_confidence": conf,
        }
        for s, n, c, lat, conf in session.execute(
            select(
                Extraction.strategy,
                func.count(),
                func.avg(Extraction.cost_usd),
                func.avg(Extraction.latency_ms),
                func.avg(Extraction.mean_confidence),
            )
            .where(Extraction.error.is_(None))
            .group_by(Extraction.strategy)
        ).all()
    ]
    review = dict(
        session.execute(
            select(ExtractedField.review_status, func.count())
            .where(ExtractedField.extraction_id.in_(current))
            .group_by(ExtractedField.review_status)
        ).all()
    )
    return {
        "documents": sum(by_status.values()),
        "by_status": {s.value: n for s, n in by_status.items()},
        "by_doc_type": by_type,
        "extractions": n_ext,
        "total_cost_usd": round(total_cost, 6),
        "avg_cost_per_document_usd": round(avg_cost, 6) if avg_cost is not None else None,
        "avg_latency_ms": round(avg_latency, 1) if avg_latency is not None else None,
        "avg_confidence": round(avg_conf, 3) if avg_conf is not None else None,
        "fields_extracted": n_fields,
        "hallucination_rate": round(n_halluc / n_fields, 4) if n_fields else None,
        "review": {s.value: n for s, n in review.items()},
        "review_queue": review.get(ReviewStatus.pending, 0),
        "by_strategy": by_strategy,
    }
