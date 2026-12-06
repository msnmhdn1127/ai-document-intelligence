from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.documents import read_upload, save_document
from app.config import get_settings
from app.db import get_session
from app.models import Batch, Document, DocumentStatus
from app.worker import process_batch

router = APIRouter(prefix="/api/batches", tags=["batches"])

_DONE = {DocumentStatus.completed, DocumentStatus.needs_review, DocumentStatus.failed}


class BatchOut(BaseModel):
    id: str
    name: str
    strategy: str | None
    document_count: int
    status_counts: dict[str, int]
    progress: float
    finished: bool
    total_cost_usd: float
    created_at: object
    finished_at: object | None


def _batch_out(session: Session, batch: Batch) -> BatchOut:
    counts = dict(
        session.execute(
            select(Document.status, func.count())
            .where(Document.batch_id == batch.id)
            .group_by(Document.status)
        ).all()
    )
    from app.models import Extraction

    cost = session.scalar(
        select(func.coalesce(func.sum(Extraction.cost_usd), 0.0))
        .join(Document, Document.id == Extraction.document_id)
        .where(Document.batch_id == batch.id)
    )
    done = sum(n for s, n in counts.items() if s in _DONE)
    return BatchOut(
        id=batch.id,
        name=batch.name,
        strategy=batch.strategy,
        document_count=batch.document_count,
        status_counts={s.value: n for s, n in counts.items()},
        progress=done / batch.document_count if batch.document_count else 1.0,
        finished=batch.finished_at is not None,
        total_cost_usd=round(cost or 0.0, 6),
        created_at=batch.created_at,
        finished_at=batch.finished_at,
    )


@router.post("", response_model=BatchOut, status_code=201)
async def create_batch(
    background: BackgroundTasks,
    files: list[UploadFile] = File(...),
    name: str | None = Form(None),
    strategy: Literal["ocr", "multimodal", "hybrid"] | None = Form(None),
    session: Session = Depends(get_session),
):
    if len(files) > get_settings().max_batch_files:
        raise HTTPException(413, f"at most {get_settings().max_batch_files} files per batch")
    # Validate every file before storing any, so a bad file doesn't leave a partial batch.
    uploads = [(f.filename or "upload", *(await read_upload(f))) for f in files]
    batch = Batch(name=name or f"Batch of {len(files)}", strategy=strategy)
    session.add(batch)
    session.flush()
    ids = [save_document(session, fn, data, ct, batch.id).id for fn, data, ct in uploads]
    batch.document_count = len(ids)
    session.commit()
    background.add_task(process_batch, batch.id, ids, strategy)
    return _batch_out(session, batch)


@router.get("", response_model=list[BatchOut])
def list_batches(session: Session = Depends(get_session)):
    batches = session.scalars(select(Batch).order_by(Batch.created_at.desc()).limit(100)).all()
    return [_batch_out(session, b) for b in batches]


@router.get("/{batch_id}", response_model=BatchOut)
def get_batch(batch_id: str, session: Session = Depends(get_session)):
    batch = session.get(Batch, batch_id)
    if batch is None:
        raise HTTPException(404, "batch not found")
    return _batch_out(session, batch)
