"""Export reviewed extraction results as JSON, CSV or Excel.

Exports always use each field's *final* value: the human correction when there is one,
nothing when a reviewer rejected it, and the model's value otherwise.
"""

import csv
import io
import json
import re
from collections.abc import Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.extraction.quality import AMOUNT_FIELDS, DATE_FIELDS, parse_date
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


# Excel number formats. Extracted values are stored as text, so the Excel export converts
# amounts and dates into real cells; JSON and CSV keep the values exactly as extracted.
MONEY_FORMAT = "#,##0.00"
QUANTITY_FORMAT = "#,##0.##"
DATE_FORMAT = "yyyy-mm-dd"
CONFIDENCE_FORMAT = "0.00"
COST_FORMAT = "$#,##0.0000"

_CURRENCY_NOISE = re.compile(r"[\s$€£¥₹]|\b[A-Z]{3}\b")
# Plain decimals, or US-style thousands separators. Anything else (e.g. "1.250,00") stays text
# rather than risk writing a wrong number.
_NUMBER = re.compile(r"-?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?")


def excel_number(value) -> Decimal | None:
    """Parse an extracted amount ("1,250.00", "$ 99", "USD 12.5", "(40.00)") or None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int | float | Decimal):
        return Decimal(str(value))
    text = _CURRENCY_NOISE.sub("", str(value)).strip()
    negative = text.startswith("(") and text.endswith(")")
    if negative:
        text = text[1:-1]
    if not _NUMBER.fullmatch(text):
        return None
    try:
        number = Decimal(text.replace(",", ""))
    except InvalidOperation:
        return None
    return -number if negative else number


def excel_date(value) -> date | None:
    """Parse an extracted date, preferring the ISO form the extractor is asked for."""
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        pass
    if not re.search(r"[A-Za-z/\-]", value):  # bare numbers like "2024" are not dates
        return None
    return parse_date(value)


def _typed(value, kind: str | None):
    """Return (cell value, number format) for a value of the given kind ("money", "date", ...).

    Anything that does not parse is written unchanged as text, so nothing is lost.
    """
    if value is None or kind is None:
        return value, None
    if kind == "date":
        d = excel_date(value)
        return (d, DATE_FORMAT) if d else (value, None)
    n = excel_number(value)
    if n is None:
        return value, None
    fmt = {
        "money": MONEY_FORMAT,
        "quantity": QUANTITY_FORMAT,
        "confidence": CONFIDENCE_FORMAT,
        "cost": COST_FORMAT,
    }.get(kind)
    return n, fmt


def field_kind(name: str | None) -> str | None:
    if name in AMOUNT_FIELDS:
        return "money"
    if name in DATE_FIELDS:
        return "date"
    return None


def _sheet(
    wb: Workbook,
    title: str,
    header: list[str],
    data: list[list],
    first=False,
    kinds=None,
):
    """Write a sheet. ``kinds(row_index, col_index)`` gives a cell's kind for number formats."""
    ws = wb.active if first else wb.create_sheet()
    ws.title = title
    ws.append(header)
    for cell in ws[1]:
        cell.font, cell.fill = _HEADER_FONT, _HEADER_FILL
    for r, row in enumerate(data, start=2):
        for c, raw in enumerate(row, start=1):
            value, fmt = _typed(raw, kinds(r - 2, c - 1) if kinds else None)
            cell = ws.cell(row=r, column=c, value=value)
            if fmt:
                cell.number_format = fmt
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
    summary_kinds = [
        {"mean_confidence": "confidence", "cost_usd": "cost"}.get(col) or field_kind(col)
        for col in summary_header
    ]
    _sheet(
        wb,
        "Summary",
        summary_header,
        summary,
        first=True,
        kinds=lambda _r, c: summary_kinds[c],
    )

    # Fields: one row per field, so the value columns are typed by each row's field name.
    frows = field_rows(rows)
    name_col = FIELD_COLUMNS.index("field")
    value_cols = {FIELD_COLUMNS.index("value"), FIELD_COLUMNS.index("model_value")}
    conf_col = FIELD_COLUMNS.index("confidence")

    def fields_kind(r: int, c: int) -> str | None:
        if c in value_cols:
            return field_kind(frows[r][name_col])
        return "confidence" if c == conf_col else None

    ws = _sheet(wb, "Fields", FIELD_COLUMNS, frows, kinds=fields_kind)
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
    li_kinds = {
        "quantity": "quantity",
        "unit_price": "money",
        "amount": "money",
        "confidence": "confidence",
    }
    li_col_kinds = [li_kinds.get(col) for col in li_header]
    if li:
        _sheet(wb, "Line Items", li_header, li, kinds=lambda _r, c: li_col_kinds[c])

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
            kinds=lambda _r, c: "confidence" if c == 5 else None,
        )

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export(rows, fmt: ExportFormat) -> bytes:
    return {"json": to_json, "csv": to_csv, "xlsx": to_xlsx}[fmt](rows)
