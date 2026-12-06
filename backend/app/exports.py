"""Export reviewed extraction results as JSON, CSV or Excel.

Exports always use each field's *final* value: the human correction when there is one,
nothing when a reviewer rejected it, and the model's value otherwise.
"""

import csv
import io
import json
from collections.abc import Sequence
from typing import Literal

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Document, Extraction

ExportFormat = Literal["json", "csv", "xlsx"]

MEDIA_TYPES = {
    "json": "application/json",
    "csv": "text/csv",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}

FIELD_COLUMNS = [
    "document_id",
    "filename",
    "doc_type",
    "field",
    "group",
    "value",
    "model_value",
    "confidence",
    "grounding",
    "hallucination",
    "review_status",
    "reviewed_by",
    "page",
]


def load_documents(
    session: Session,
    document_ids: Sequence[str] | None = None,
    batch_id: str | None = None,
    doc_type: str | None = None,
) -> list[tuple[Document, Extraction | None]]:
    stmt = select(Document).order_by(Document.created_at)
    if document_ids:
        stmt = stmt.where(Document.id.in_(document_ids))
    if batch_id:
        stmt = stmt.where(Document.batch_id == batch_id)
    if doc_type:
        stmt = stmt.where(Document.doc_type == doc_type)
    docs = session.scalars(stmt).all()
    ext_ids = [d.current_extraction_id for d in docs if d.current_extraction_id]
    exts = {
        e.id: e
        for e in session.scalars(
            select(Extraction)
            .where(Extraction.id.in_(ext_ids))
            .options(selectinload(Extraction.fields))
        )
    }
    return [(d, exts.get(d.current_extraction_id)) for d in docs]


def document_record(doc: Document, ext: Extraction | None) -> dict:
    record = {
        "document_id": doc.id,
        "filename": doc.filename,
        "status": doc.status.value,
        "doc_type": doc.doc_type,
        "page_count": doc.page_count,
        "batch_id": doc.batch_id,
        "extraction": None,
    }
    if ext is None:
        return record
    fields, line_items, clauses, key_values = {}, [], [], {}
    result = ext.result or {}
    for f in ext.fields:
        if f.group == "line_item":
            continue
        entry = {
            "value": f.final_value,
            "confidence": f.confidence,
            "grounding": f.grounding,
            "review_status": f.review_status.value,
            "page": f.page,
        }
        if f.group == "clause":
            entry["category"] = f.name.removeprefix("clause:")
            entry["excerpts"] = f.source_quotes or []
            clauses.append(entry)
        elif f.group == "key_value":
            key_values[f.name.removeprefix("kv:")] = entry
        else:
            fields[f.name] = entry
    # Line items keep their structure from the model output, with review status attached.
    li_fields = [f for f in ext.fields if f.group == "line_item"]
    for item, f in zip(result.get("line_items", []), li_fields, strict=False):
        if f.review_status.value == "rejected":
            continue
        line_items.append({**item, "review_status": f.review_status.value})
    record["extraction"] = {
        "id": ext.id,
        "strategy": ext.strategy,
        "model": ext.model,
        "cost_usd": ext.cost_usd,
        "latency_ms": ext.latency_ms,
        "mean_confidence": ext.mean_confidence,
        "document_errors": ext.document_errors or [],
        "fields": fields,
        "line_items": line_items,
        "clauses": clauses,
        "key_values": key_values,
        "tables": result.get("tables", []),
    }
    return record


def field_rows(rows: list[tuple[Document, Extraction | None]]) -> list[list]:
    out = []
    for doc, ext in rows:
        if ext is None:
            continue
        for f in ext.fields:
            out.append(
                [
                    doc.id,
                    doc.filename,
                    doc.doc_type,
                    f.name,
                    f.group,
                    f.final_value,
                    f.value,
                    f.confidence,
                    f.grounding,
                    f.is_hallucination,
                    f.review_status.value,
                    f.reviewed_by,
                    f.page,
                ]
            )
    return out


def to_json(rows) -> bytes:
    data = [document_record(d, e) for d, e in rows]
    return json.dumps(data, indent=2, default=str).encode()


def to_csv(rows) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(FIELD_COLUMNS)
    writer.writerows(field_rows(rows))
    return buf.getvalue().encode("utf-8-sig")  # BOM so Excel opens UTF-8 correctly


_HEADER_FONT = Font(bold=True, color="FFFFFF")
_HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
_REVIEW_FILL = PatternFill("solid", fgColor="FCE4D6")


def _sheet(wb: Workbook, title: str, header: list[str], data: list[list], first=False):
    ws = wb.active if first else wb.create_sheet()
    ws.title = title
    ws.append(header)
    for cell in ws[1]:
        cell.font, cell.fill = _HEADER_FONT, _HEADER_FILL
    for row in data:
        ws.append(row)
    ws.freeze_panes = "A2"
    for i, col in enumerate(header, start=1):
        width = max([len(str(col))] + [len(str(r[i - 1] or "")) for r in data[:200]])
        ws.column_dimensions[get_column_letter(i)].width = min(max(width + 2, 10), 60)
    if data:
        ws.auto_filter.ref = ws.dimensions
    return ws


def to_xlsx(rows) -> bytes:
    wb = Workbook()
    records = [document_record(d, e) for d, e in rows]

    # Summary: one row per document, scalar fields as columns.
    scalar_names: list[str] = []
    for r in records:
        for name in (r["extraction"] or {}).get("fields", {}):
            if name not in scalar_names:
                scalar_names.append(name)
    summary_header = [
        "document_id",
        "filename",
        "status",
        "doc_type",
        "strategy",
        "mean_confidence",
        "cost_usd",
        *scalar_names,
    ]
    summary = []
    for r in records:
        ext = r["extraction"] or {}
        fields = ext.get("fields", {})
        summary.append(
            [
                r["document_id"],
                r["filename"],
                r["status"],
                r["doc_type"],
                ext.get("strategy"),
                ext.get("mean_confidence"),
                ext.get("cost_usd"),
                *[(fields.get(n) or {}).get("value") for n in scalar_names],
            ]
        )
    _sheet(wb, "Summary", summary_header, summary, first=True)

    ws = _sheet(wb, "Fields", FIELD_COLUMNS, field_rows(rows))
    status_col = FIELD_COLUMNS.index("review_status")
    for row in ws.iter_rows(min_row=2):
        if row[status_col].value == "pending":
            for cell in row:
                cell.fill = _REVIEW_FILL

    li_header = [
        "document_id",
        "filename",
        "description",
        "quantity",
        "unit_price",
        "amount",
        "page",
        "confidence",
    ]
    li = [
        [
            r["document_id"],
            r["filename"],
            i.get("description"),
            i.get("quantity"),
            i.get("unit_price"),
            i.get("amount"),
            i.get("page"),
            i.get("confidence"),
        ]
        for r in records
        for i in (r["extraction"] or {}).get("line_items", [])
    ]
    if li:
        _sheet(wb, "Line Items", li_header, li)

    cl = [
        [
            r["document_id"],
            r["filename"],
            c["category"],
            c["value"],
            " | ".join(c["excerpts"]),
            c["confidence"],
            c["grounding"],
            c["review_status"],
        ]
        for r in records
        for c in (r["extraction"] or {}).get("clauses", [])
    ]
    if cl:
        _sheet(
            wb,
            "Clauses",
            [
                "document_id",
                "filename",
                "category",
                "answer",
                "excerpts",
                "confidence",
                "grounding",
                "review_status",
            ],
            cl,
        )

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export(rows, fmt: ExportFormat) -> bytes:
    return {"json": to_json, "csv": to_csv, "xlsx": to_xlsx}[fmt](rows)
