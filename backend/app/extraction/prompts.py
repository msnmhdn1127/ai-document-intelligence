"""Prompt and context engineering.

Layout of every request (long-context best practice: material first, instructions last):

    system:  role + evidence rules + confidence calibration
    user:    <document> page-tagged content </document>
             <field_guide> per-type guidance </field_guide>
             task instruction

Two context strategies feed the same prompt:
  * ``ocr``        — page text from the native layer or OCR, tagged with its source and
                      OCR confidence, plus tables detected by PyMuPDF.
  * ``multimodal`` — page images, each preceded by a page label.
  * ``hybrid``     — both.
"""

import base64
import io
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from PIL import Image

from app.extraction.schemas import CUAD_CATEGORIES, DocType


class Strategy(StrEnum):
    ocr = "ocr"
    multimodal = "multimodal"
    hybrid = "hybrid"


@dataclass
class PageContext:
    number: int
    text: str
    text_source: str  # native | ocr | none
    ocr_confidence: float | None = None
    image_png: bytes | None = None
    tables: list | None = None


SYSTEM_PROMPT = """\
You are a document-intelligence engine that converts business documents (contracts, \
invoices, insurance forms and others) into structured data for downstream systems that \
act on it without a human re-reading the source. Accuracy matters more than coverage: a \
wrong value is worse than a missing one.

Evidence rules:
- Extract only what the document states. When a field is not stated, return null for \
its value and quote; do not infer it from typical documents or outside knowledge.
- For every non-null value, copy the supporting text into source_quote exactly as it \
appears (same words, numbers and punctuation; whitespace may differ), and give the \
1-based page number shown in the page tag.
- Normalize values: dates as YYYY-MM-DD, money as a plain decimal (1250.00) with the \
currency in its own field, names as written.
- Text marked source="ocr" may contain recognition errors. When a page image is \
available, trust the image. When only OCR text is available and a character is \
ambiguous, lower your confidence rather than guessing silently.

Confidence (0.0-1.0) is a calibrated probability that the value is exactly right:
- 0.95+: stated explicitly and unambiguously, clean text.
- 0.80-0.94: stated, but required normalization or minor interpretation.
- 0.50-0.79: partly legible, conflicting mentions, or interpretation needed.
- below 0.50: weak evidence; prefer null unless some value is clearly better than none.
"""

CLASSIFY_INSTRUCTION = """\
Classify this document as one of: contract (any agreement between parties, including \
amendments and licenses), invoice (invoices, bills, credit notes, receipts requesting \
payment), insurance_form (policies, declarations pages, certificates, claim forms), or \
other. Base the decision on the pages shown."""

FIELD_GUIDES: dict[DocType, str] = {
    DocType.invoice: """\
- invoice_number: the issuer's invoice identifier, not a PO, customer or order number.
- invoice_date / due_date: if only payment terms are given (e.g. Net 30), leave due_date \
null and put the terms in payment_terms.
- vendor_* is the issuer of the invoice; customer_* is the billed party ("Bill To").
- subtotal, tax_amount, total_amount: the final figures printed on the invoice. Do not \
compute a figure the document does not print.
- line_items: one entry per billed line, in document order, amounts as printed.
- tables: any other tabular data (e.g. tax breakdowns, payment schedules).""",
    DocType.insurance_form: """\
- Identify the form type first (declarations page, certificate of insurance, claim form).
- policy_number and claim_number are different identifiers; never copy one into the other.
- coverage_limit, deductible, premium: the amounts for the primary coverage; put \
per-coverage breakdowns into tables.
- insurer_name is the carrier; agent_or_broker is the producer, if listed.""",
    DocType.contract: f"""\
For each category below that the contract contains, add one clauses entry with every \
relevant verbatim excerpt (a sentence or clause each, not whole sections). Omit \
categories that are absent. Categories (CUAD v1):
{chr(10).join("- " + c for c in CUAD_CATEGORIES)}

Notes: "Parties" answer = party names joined by "; ". Dates as YYYY-MM-DD. \
"Governing Law" answer = jurisdiction. "Renewal Term" / "Notice Period To Terminate \
Renewal" / "Warranty Duration" answers = durations as written (e.g. "1 year"). For \
yes/no categories (e.g. "Non-Compete", "Audit Rights"), answer "Yes" when present.""",
    DocType.other: """\
- title: the document's title or heading.
- summary: two sentences on what the document is and who it concerns.
- key_values: the business-relevant facts (identifiers, parties, dates, amounts, \
addresses), each with its evidence.""",
}

EXTRACT_INSTRUCTION = """\
Extract the fields defined by the output schema from the document above, following the \
evidence rules and the field guide. Return null for anything the document does not state."""

# Claude downsizes images whose long edge exceeds ~1568 px; doing it here saves upload
# bytes and keeps the token cost predictable (~w*h/750 tokens per image).
MAX_IMAGE_EDGE = 1568


def encode_page_image(png: bytes, max_edge: int = MAX_IMAGE_EDGE) -> tuple[str, str]:
    img = Image.open(io.BytesIO(png)).convert("RGB")
    img.thumbnail((max_edge, max_edge))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85, optimize=True)
    return "image/jpeg", base64.b64encode(buf.getvalue()).decode()


def _table_markdown(table: list[list[str | None]]) -> str:
    if not table:
        return ""
    rows = [[(c or "").replace("\n", " ").strip() for c in row] for row in table]
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    lines = ["| " + " | ".join(rows[0]) + " |", "|" + "---|" * width]
    lines += ["| " + " | ".join(r) + " |" for r in rows[1:]]
    return "\n".join(lines)


def _page_text_block(page: PageContext) -> str:
    attrs = f'number="{page.number}" source="{page.text_source}"'
    if page.ocr_confidence is not None:
        attrs += f' ocr_confidence="{page.ocr_confidence:.2f}"'
    body = page.text.strip() or "(no text recognised on this page)"
    tables = "".join(f"\n<table>\n{_table_markdown(t)}\n</table>" for t in (page.tables or []) if t)
    return f"<page {attrs}>\n{body}{tables}\n</page>"


def build_document_content(
    filename: str, pages: Sequence[PageContext], strategy: Strategy
) -> list[dict]:
    """Content blocks for the <document> part of the user turn."""
    blocks: list[dict] = [
        {"type": "text", "text": f'<document filename="{filename}" pages="{len(pages)}">'}
    ]
    for page in pages:
        if strategy in (Strategy.multimodal, Strategy.hybrid) and page.image_png:
            media_type, data = encode_page_image(page.image_png)
            blocks.append({"type": "text", "text": f'<page_image number="{page.number}"/>'})
            blocks.append(
                {
                    "type": "image",
                    "source": {"type": "base64", "media_type": media_type, "data": data},
                }
            )
        if strategy in (Strategy.ocr, Strategy.hybrid):
            blocks.append({"type": "text", "text": _page_text_block(page)})
    blocks.append({"type": "text", "text": "</document>"})
    return blocks


def classification_messages(
    filename: str, pages: Sequence[PageContext], strategy: Strategy, max_pages: int = 3
) -> list[dict]:
    content = build_document_content(filename, list(pages)[:max_pages], strategy)
    content.append({"type": "text", "text": CLASSIFY_INSTRUCTION})
    return [{"role": "user", "content": content}]


def extraction_messages(
    filename: str, pages: Sequence[PageContext], strategy: Strategy, doc_type: DocType
) -> list[dict]:
    content = build_document_content(filename, pages, strategy)
    content.append(
        {
            "type": "text",
            "text": f'<field_guide doc_type="{doc_type}">\n{FIELD_GUIDES[doc_type]}\n'
            f"</field_guide>\n\n{EXTRACT_INSTRUCTION}",
        }
    )
    return [{"role": "user", "content": content}]
