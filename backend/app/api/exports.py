from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.db import get_session
from app.exports import MEDIA_TYPES, export, load_documents

router = APIRouter(tags=["exports"])


def _respond(data: bytes, fmt: str, stem: str) -> Response:
    return Response(
        data,
        media_type=MEDIA_TYPES[fmt],
        headers={"Content-Disposition": f'attachment; filename="{stem}.{fmt}"'},
    )


@router.get("/api/exports")
def export_documents(
    format: Literal["json", "csv", "xlsx"] = "json",
    document_ids: list[str] | None = Query(None),
    batch_id: str | None = None,
    doc_type: str | None = None,
    session: Session = Depends(get_session),
):
    rows = load_documents(session, document_ids, batch_id, doc_type)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    return _respond(export(rows, format), format, f"docintel-export-{stamp}")


@router.get("/api/documents/{document_id}/export")
def export_document(
    document_id: str,
    format: Literal["json", "csv", "xlsx"] = "json",
    session: Session = Depends(get_session),
):
    rows = load_documents(session, [document_id])
    if not rows:
        raise HTTPException(404, "document not found")
    return _respond(export(rows, format), format, f"{document_id}")
