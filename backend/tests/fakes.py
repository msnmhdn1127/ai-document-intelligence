"""A fake `client.beta.messages` that returns canned structured outputs."""

from types import SimpleNamespace

from app.extraction.schemas import (
    Classification,
    ClauseFinding,
    ContractExtraction,
    DocType,
    ExtractedTable,
    FieldValue,
    InvoiceExtraction,
    LineItem,
)


def fv(value, quote=None, page=1, conf=0.97):
    return FieldValue(
        value=value, source_quote=quote, page=page if value else None, confidence=conf
    )


def canned_invoice() -> InvoiceExtraction:
    return InvoiceExtraction(
        invoice_number=fv("INV-2024-0042", "Invoice Number: INV-2024-0042"),
        invoice_date=fv("2024-03-15", "Date: 2024-03-15"),
        due_date=fv(None),
        vendor_name=fv(None),
        vendor_address=fv(None),
        # Hallucinated: this text appears nowhere in the document.
        vendor_tax_id=fv("DE123456789", "VAT ID: DE123456789", conf=0.9),
        customer_name=fv("Contoso Ltd", "Bill To: Contoso Ltd"),
        customer_address=fv(None),
        purchase_order=fv(None),
        currency=fv("USD", "$1,250.00", conf=0.85),
        payment_terms=fv(None),
        subtotal=fv(None),
        tax_amount=fv(None),
        # Unsupported: a value with no evidence quote.
        total_amount=fv("1250.00", None, conf=0.95),
        line_items=[
            LineItem(
                description="Consulting",
                quantity="1",
                unit_price="1250.00",
                amount="1250.00",
                source_quote=None,
                page=1,
                confidence=0.5,
            )
        ],
        tables=[ExtractedTable(title=None, page=1, headers=["a"], rows=[["b"]])],
    )


def canned_contract() -> ContractExtraction:
    none = fv(None)
    return ContractExtraction(
        title=fv("Distribution Agreement", "DISTRIBUTION AGREEMENT"),
        contract_type=none,
        clauses=[
            ClauseFinding(
                category="Governing Law",
                answer="New York",
                pages=[1],
                confidence=0.95,
                excerpts=["This Agreement shall be governed by the laws of the State of New York."],
            ),
            # Not in the contract: a hallucinated clause.
            ClauseFinding(
                category="Audit Rights",
                answer="Yes",
                pages=[1],
                confidence=0.6,
                excerpts=["Supplier may audit Distributor's books once per year."],
            ),
        ],
        tables=[],
    )


class FakeMessages:
    def __init__(self):
        self.calls: list[dict] = []

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        schema = kwargs["output_format"]
        if schema is ContractExtraction:
            parsed = canned_contract()
            usage = SimpleNamespace(
                input_tokens=5000,
                output_tokens=1500,
                cache_read_input_tokens=0,
                cache_creation_input_tokens=0,
            )
            return SimpleNamespace(
                parsed_output=parsed, usage=usage, stop_reason="end_turn", model=kwargs["model"]
            )
        if schema is Classification:
            parsed = Classification(
                doc_type=DocType.invoice,
                subtype="invoice",
                confidence=0.98,
                rationale="Says INVOICE.",
            )
            usage = SimpleNamespace(
                input_tokens=1200,
                output_tokens=60,
                cache_read_input_tokens=0,
                cache_creation_input_tokens=0,
            )
        else:
            parsed = canned_invoice()
            usage = SimpleNamespace(
                input_tokens=3000,
                output_tokens=900,
                cache_read_input_tokens=0,
                cache_creation_input_tokens=0,
            )
        return SimpleNamespace(
            parsed_output=parsed, usage=usage, stop_reason="end_turn", model=kwargs["model"]
        )
