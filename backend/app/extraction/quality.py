"""Post-extraction quality layer: flatten → validate → ground → score.

* Validation   — type checks (dates, amounts, page ranges) and cross-field business rules
                 (invoice arithmetic, date ordering).
* Grounding    — each value's source_quote must be found in the document text; values
                 must be consistent with their quote. Ungrounded values are flagged as
                 likely hallucinations.
* Confidence   — combines the model's self-reported confidence, grounding strength,
                 validation outcome and OCR quality into one score used for HITL routing.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import StrEnum

from dateutil import parser as dateparser
from pydantic import BaseModel
from rapidfuzz import fuzz

from app.extraction.schemas import (
    ContractExtraction,
    FieldValue,
    GenericExtraction,
    InsuranceFormExtraction,
    InvoiceExtraction,
)


class Grounding(StrEnum):
    grounded = "grounded"  # quote found (near-)verbatim and value consistent with it
    partial = "partial"  # quote found approximately, or value only loosely matches
    ungrounded = "ungrounded"  # quote not found in the document: likely hallucination
    unsupported = "unsupported"  # value given with no quote at all
    empty = "empty"  # null value: nothing to ground


HALLUCINATION_STATUSES = {Grounding.ungrounded, Grounding.unsupported}

DATE_FIELDS = {"invoice_date", "due_date", "effective_date", "expiration_date", "incident_date"}
AMOUNT_FIELDS = {
    "subtotal",
    "tax_amount",
    "total_amount",
    "coverage_limit",
    "deductible",
    "premium",
    "claim_amount",
}


@dataclass
class FieldRecord:
    name: str
    value: str | None
    quotes: list[str]
    page: int | None
    model_confidence: float
    group: str = "field"  # field | line_item | clause | key_value
    validation_errors: list[str] = field(default_factory=list)
    grounding: Grounding = Grounding.empty
    grounding_score: float = 0.0
    confidence: float = 0.0
    needs_review: bool = False

    @property
    def is_hallucination(self) -> bool:
        return self.value is not None and self.grounding in HALLUCINATION_STATUSES


# ------------------------------------------------------------------------------ flatten


def _fv(name: str, fv: FieldValue) -> FieldRecord:
    return FieldRecord(
        name=name,
        value=fv.value,
        quotes=[fv.source_quote] if fv.source_quote else [],
        page=fv.page,
        model_confidence=fv.confidence,
    )


def flatten(extraction: BaseModel) -> list[FieldRecord]:
    records: list[FieldRecord] = []
    for name, value in extraction:
        if isinstance(value, FieldValue):
            records.append(_fv(name, value))
    if isinstance(extraction, InvoiceExtraction):
        for i, item in enumerate(extraction.line_items):
            parts = [item.description, item.quantity, item.unit_price, item.amount]
            records.append(
                FieldRecord(
                    name=f"line_items[{i}]",
                    value=" | ".join(p or "" for p in parts),
                    quotes=[item.source_quote] if item.source_quote else [],
                    page=item.page,
                    model_confidence=item.confidence,
                    group="line_item",
                )
            )
    elif isinstance(extraction, ContractExtraction):
        for clause in extraction.clauses:
            records.append(
                FieldRecord(
                    name=f"clause:{clause.category}",
                    value=clause.answer or ("Yes" if clause.excerpts else None),
                    quotes=[q for q in clause.excerpts if q],
                    page=clause.pages[0] if clause.pages else None,
                    model_confidence=clause.confidence,
                    group="clause",
                )
            )
    elif isinstance(extraction, GenericExtraction):
        for kv in extraction.key_values:
            records.append(
                FieldRecord(
                    name=f"kv:{kv.key}",
                    value=kv.value,
                    quotes=[kv.source_quote] if kv.source_quote else [],
                    page=kv.page,
                    model_confidence=kv.confidence,
                    group="key_value",
                )
            )
    return records


# --------------------------------------------------------------------------- validation


def parse_amount(text: str | None) -> Decimal | None:
    if text is None:
        return None
    cleaned = re.sub(r"[^\d.\-]", "", text.replace(",", ""))
    if cleaned in ("", "-", "."):
        return None
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def parse_date(text: str | None) -> date | None:
    if not text:
        return None
    try:
        return dateparser.parse(text).date()
    except (ValueError, OverflowError):
        return None


def validate(extraction: BaseModel, records: list[FieldRecord], page_count: int) -> list[str]:
    """Annotate records with field-level errors; return document-level (cross-field) errors."""
    by_name = {r.name: r for r in records}
    for r in records:
        if r.page is not None and not 1 <= r.page <= max(page_count, 1):
            r.validation_errors.append(f"page {r.page} outside document (1-{page_count})")
        if r.value is None:
            continue
        if r.name in DATE_FIELDS and parse_date(r.value) is None:
            r.validation_errors.append("not a valid date")
        if r.name in AMOUNT_FIELDS and parse_amount(r.value) is None:
            r.validation_errors.append("not a valid amount")
        if not 0.0 <= r.model_confidence <= 1.0:
            r.validation_errors.append("confidence outside 0-1")
            r.model_confidence = min(max(r.model_confidence, 0.0), 1.0)

    doc_errors: list[str] = []

    def order(a: str, b: str) -> None:
        da = parse_date(by_name[a].value) if a in by_name else None
        db = parse_date(by_name[b].value) if b in by_name else None
        if da and db and da > db:
            msg = f"{a} ({da}) is after {b} ({db})"
            doc_errors.append(msg)
            by_name[b].validation_errors.append(msg)

    if isinstance(extraction, InvoiceExtraction):
        order("invoice_date", "due_date")
        sub = parse_amount(extraction.subtotal.value)
        tax = parse_amount(extraction.tax_amount.value) or Decimal(0)
        total = parse_amount(extraction.total_amount.value)
        tol = Decimal("0.02")
        if sub is not None and total is not None and abs(sub + tax - total) > tol:
            msg = f"subtotal {sub} + tax {tax} != total {total}"
            doc_errors.append(msg)
            by_name["total_amount"].validation_errors.append(msg)
        amounts = [parse_amount(li.amount) for li in extraction.line_items]
        if amounts and all(a is not None for a in amounts):
            line_sum = sum(amounts, Decimal(0))
            target = sub if sub is not None else total
            if (
                target is not None
                and abs(line_sum - target) > tol
                and (sub is not None or abs(line_sum + tax - target) > tol)
            ):
                doc_errors.append(f"line items sum to {line_sum}, document says {target}")
                by_name["subtotal" if sub is not None else "total_amount"].validation_errors.append(
                    f"line items sum to {line_sum}"
                )
    elif isinstance(extraction, InsuranceFormExtraction):
        order("effective_date", "expiration_date")
    return doc_errors


# ---------------------------------------------------------------------------- grounding

_QUOTE_MAP = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-", " ": " "})


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_QUOTE_MAP).lower()
    return re.sub(r"\s+", " ", text).strip()


def _alnum(text: str) -> str:
    return re.sub(r"[^0-9a-z]", "", normalize(text))


def quote_match(quote: str, haystack: str) -> float:
    """0-1 score for how well `quote` occurs in `haystack` (already normalized)."""
    q = normalize(quote)
    if not q:
        return 0.0
    if q in haystack:
        return 1.0
    if len(q) < 4:
        return 0.0
    return fuzz.partial_ratio(q, haystack) / 100.0


def value_consistent(value: str, quote: str, name: str) -> bool:
    """Is the (normalized) value plausibly what the quote says?"""
    if name in DATE_FIELDS or (name.startswith("clause:") and parse_date(value)):
        d = parse_date(value)
        if d is None:
            return False
        q = _find_date(quote)
        return q is None or q == d or (str(d.year) in quote and str(d.day) in quote)
    if name in AMOUNT_FIELDS:
        v = parse_amount(value)
        return v is not None and any(v == a for a in _amounts_in(quote))
    if name == "currency":
        symbols = _CURRENCY_SYMBOLS.get(value.upper(), ())
        return value.upper() in quote.upper() or any(sym in quote for sym in symbols)
    if name.startswith("clause:") or name.startswith("line_items"):
        return True  # answers summarise excerpts; the excerpts carry the grounding
    v, q = _alnum(value), _alnum(quote)
    if not v:
        return True
    return v in q or fuzz.partial_ratio(normalize(value), normalize(quote)) >= 85


_CURRENCY_SYMBOLS = {
    "USD": ("$", "US$"),
    "EUR": ("€",),
    "GBP": ("£",),
    "JPY": ("¥",),
    "CNY": ("¥", "元"),
    "INR": ("₹",),
    "CAD": ("C$", "CA$", "$"),
    "AUD": ("A$", "AU$", "$"),
    "CHF": ("Fr.",),
}


def _find_date(text: str) -> date | None:
    try:
        return dateparser.parse(text, fuzzy=True).date()
    except (ValueError, OverflowError):
        return None


def _amounts_in(text: str) -> list[Decimal]:
    out = []
    for m in re.findall(r"-?\d[\d,]*(?:\.\d+)?", text):
        a = parse_amount(m)
        if a is not None:
            out.append(a)
    return out


def ground(records: list[FieldRecord], page_texts: dict[int, str]) -> None:
    pages = {n: normalize(t) for n, t in page_texts.items()}
    whole = " ".join(pages[n] for n in sorted(pages))
    for r in records:
        if r.value is None:
            r.grounding, r.grounding_score = Grounding.empty, 1.0
            continue
        if not r.quotes:
            r.grounding, r.grounding_score = Grounding.unsupported, 0.0
            continue
        scores = []
        for quote in r.quotes:
            score = quote_match(quote, pages.get(r.page, "")) if r.page in pages else 0.0
            if score < 0.9:
                score = max(score, quote_match(quote, whole))
            scores.append(score)
        score = sum(scores) / len(scores)
        consistent = any(value_consistent(r.value, q, r.name) for q in r.quotes)
        if not consistent:
            score *= 0.6
        r.grounding_score = round(score, 3)
        if score >= 0.9:
            r.grounding = Grounding.grounded
        elif score >= 0.7:
            r.grounding = Grounding.partial
        else:
            r.grounding = Grounding.ungrounded


# --------------------------------------------------------------------------- confidence

REVIEW_THRESHOLD = 0.75


def score(
    records: list[FieldRecord],
    page_ocr_confidence: dict[int, float | None],
    threshold: float = REVIEW_THRESHOLD,
) -> None:
    for r in records:
        if r.value is None:
            r.confidence = round(r.model_confidence, 3)
            r.needs_review = False
            continue
        validation = 1.0 if not r.validation_errors else 0.3
        combined = 0.35 * r.model_confidence + 0.45 * r.grounding_score + 0.20 * validation
        ocr_conf = page_ocr_confidence.get(r.page) if r.page is not None else None
        if ocr_conf is not None:
            combined *= 0.5 + 0.5 * ocr_conf
        r.confidence = round(combined, 3)
        r.needs_review = r.confidence < threshold or r.is_hallucination or bool(r.validation_errors)
