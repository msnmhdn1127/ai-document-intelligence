import hashlib
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.db import get_session
from app.ingestion.loader import SUPPORTED_TYPES, UnsupportedDocument, sniff_content_type
from app.models import Document, DocumentStatus, Page
from app.schemas import DocumentDetail, DocumentList, DocumentSummary
from app.storage import get_storage
from app.worker import process_document

router = APIRouter(prefix="/api/documents", tags=["documents"])


def _get_or_404(session: Session, document_id: str, with_pages: bool = False) -> Document:
    stmt = select(Document).where(Document.id == document_id)
    if with_pages:
        stmt = stmt.options(selectinload(Document.pages))
    doc = session.scalar(stmt)
    if doc is None:
        raise HTTPException(404, "document not found")
    return doc


async def read_upload(file: UploadFile) -> tuple[bytes, str]:
    """Read and validate an upload; returns (bytes, sniffed content type)."""
    settings = get_settings()
    data = await file.read()
    if not data:
        raise HTTPException(400, f"{file.filename}: empty file")
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"{file.filename}: larger than {settings.max_upload_mb} MB")
    try:
        content_type = sniff_content_type(data, file.content_type)
    except UnsupportedDocument as exc:
        raise HTTPException(415, f"{file.filename}: {exc}") from exc
    if content_type not in SUPPORTED_TYPES:
        raise HTTPException(415, f"{file.filename}: unsupported type {content_type}")
    return data, content_type


def save_document(
    session: Session, filename: str, data: bytes, content_type: str, batch_id: str | None = None
) -> Document:
    doc = Document(
        filename=filename or "upload",
        content_type=content_type,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        storage_key="",
        batch_id=batch_id,
    )
    session.add(doc)
    session.flush()
    ext = content_type.split("/")[-1].replace("jpeg", "jpg")
    doc.storage_key = get_storage().put(f"{doc.id}/original.{ext}", data, content_type)
    return doc


async def store_upload(session: Session, file: UploadFile) -> Document:
    data, content_type = await read_upload(file)
    doc = save_document(session, file.filename or "upload", data, content_type)
    session.commit()
    return doc


@router.post("", response_model=DocumentSummary, status_code=201)
async def upload_document(
    file: UploadFile,
    background: BackgroundTasks,
    process: bool = Query(True, description="Start processing immediately"),
    strategy: Literal["ocr", "multimodal", "hybrid"] | None = None,
    session: Session = Depends(get_session),
):
    doc = await store_upload(session, file)
    if process:
        background.add_task(process_document, doc.id, strategy)
    return doc


@router.get("", response_model=DocumentList)
def list_documents(
    status: DocumentStatus | None = None,
    doc_type: str | None = None,
    batch_id: str | None = None,
    limit: int = Query(50, le=500),
    offset: int = 0,
    session: Session = Depends(get_session),
):
    stmt = select(Document)
    if status:
        stmt = stmt.where(Document.status == status)
    if doc_type:
        stmt = stmt.where(Document.doc_type == doc_type)
    if batch_id:
        stmt = stmt.where(Document.batch_id == batch_id)
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = session.scalars(
        stmt.order_by(Document.created_at.desc()).limit(limit).offset(offset)
    ).all()
    return DocumentList(items=items, total=total)


@router.get("/{document_id}", response_model=DocumentDetail)
def get_document(document_id: str, session: Session = Depends(get_session)):
    return _get_or_404(session, document_id, with_pages=True)


@router.post("/{document_id}/process", response_model=DocumentSummary, status_code=202)
def reprocess_document(
    document_id: str, background: BackgroundTasks, session: Session = Depends(get_session)
):
    doc = _get_or_404(session, document_id)
    background.add_task(process_document, doc.id)
    return doc


@router.get("/{document_id}/file")
def download_original(document_id: str, session: Session = Depends(get_session)):
    doc = _get_or_404(session, document_id)
    return Response(
        get_storage().get(doc.storage_key),
        media_type=doc.content_type,
        headers={"Content-Disposition": f'inline; filename="{doc.filename}"'},
    )


@router.get("/{document_id}/pages/{number}/image")
def page_image(document_id: str, number: int, session: Session = Depends(get_session)):
    page = session.scalar(
        select(Page).where(Page.document_id == document_id, Page.number == number)
    )
    if page is None or not page.image_key:
        raise HTTPException(404, "page not found")
    return Response(get_storage().get(page.image_key), media_type="image/png")


@router.delete("/{document_id}", status_code=204)
def delete_document(document_id: str, session: Session = Depends(get_session)):
    doc = _get_or_404(session, document_id, with_pages=True)
    storage = get_storage()
    for key in [doc.storage_key, *(p.image_key for p in doc.pages if p.image_key)]:
        storage.delete(key)
    session.delete(doc)
    session.commit()
