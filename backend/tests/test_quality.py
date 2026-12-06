from app.extraction import quality
from app.extraction.quality import Grounding
from tests.fakes import canned_invoice

DOC = {
    1: "INVOICE\nInvoice Number: INV-2024-0042\nDate: 2024-03-15\nBill To: Contoso Ltd\n"
    "Total Due: $1,250.00"
}


def _run(ext):
    records = quality.flatten(ext)
    errors = quality.validate(ext, records, page_count=1)
    quality.ground(records, DOC)
    quality.score(records, {})
    return {r.name: r for r in records}, errors


def test_grounded_fields_pass():
    recs, _ = _run(canned_invoice())
    inv = recs["invoice_number"]
    assert inv.grounding == Grounding.grounded
    assert not inv.needs_review and inv.confidence > 0.9
    assert recs["invoice_date"].grounding == Grounding.grounded


def test_hallucination_detected():
    recs, _ = _run(canned_invoice())
    tax_id = recs["vendor_tax_id"]
    assert tax_id.grounding == Grounding.ungrounded
    assert tax_id.is_hallucination and tax_id.needs_review


def test_value_without_quote_is_unsupported():
    recs, _ = _run(canned_invoice())
    assert recs["total_amount"].grounding == Grounding.unsupported
    assert recs["total_amount"].needs_review


def test_null_fields_are_not_reviewed():
    recs, _ = _run(canned_invoice())
    assert recs["due_date"].grounding == Grounding.empty
    assert not recs["due_date"].needs_review


def test_value_must_match_quote():
    ext = canned_invoice()
    ext.invoice_number.value = "INV-2024-9999"  # quote is real, value is not
    recs, _ = _run(ext)
    assert recs["invoice_number"].grounding != Grounding.grounded


def test_invoice_arithmetic():
    ext = canned_invoice()
    ext.subtotal.value, ext.subtotal.source_quote = "1000.00", "Total Due: $1,250.00"
    ext.tax_amount.value = "100.00"
    recs, errors = _run(ext)
    assert any("!= total" in e for e in errors)
    assert recs["total_amount"].validation_errors


def test_bad_date_and_page():
    ext = canned_invoice()
    ext.invoice_date.value = "not a date"
    ext.invoice_number.page = 7
    recs, _ = _run(ext)
    assert "not a valid date" in recs["invoice_date"].validation_errors
    assert any("outside document" in e for e in recs["invoice_number"].validation_errors)


def test_ocr_confidence_lowers_score():
    ext = canned_invoice()
    records = quality.flatten(ext)
    quality.validate(ext, records, 1)
    quality.ground(records, DOC)
    quality.score(records, {1: 0.4})
    inv = next(r for r in records if r.name == "invoice_number")
    assert inv.confidence < 0.9 and inv.needs_review


def test_fuzzy_quote_tolerates_ocr_noise():
    assert quality.quote_match("Bill To: Contoso Ltd.", quality.normalize(DOC[1])) > 0.9


def test_contract_clauses_grounded_per_excerpt():
    from app.extraction.schemas import ClauseFinding, ContractExtraction, FieldValue

    text = (
        "This Agreement shall be governed by the laws of the State of New York. "
        "Neither party may assign this Agreement without prior written consent."
    )
    nothing = FieldValue(value=None, source_quote=None, page=None, confidence=0.5)
    ext = ContractExtraction(
        title=nothing,
        contract_type=nothing,
        clauses=[
            ClauseFinding(
                category="Governing Law",
                answer="New York",
                pages=[1],
                confidence=0.95,
                excerpts=["governed by the laws of the State of New York"],
            ),
            ClauseFinding(
                category="Audit Rights",
                answer="Yes",
                pages=[1],
                confidence=0.6,
                excerpts=["Licensor may audit Licensee's books annually."],
            ),
        ],
        tables=[],
    )
    records = {r.name: r for r in quality.flatten(ext)}
    quality.ground(list(records.values()), {1: text})
    assert records["clause:Governing Law"].grounding == Grounding.grounded
    assert records["clause:Audit Rights"].grounding == Grounding.ungrounded
