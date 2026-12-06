"""Pydantic schemas Claude fills in (via structured outputs) for each document type.

Every extracted value carries its evidence: a verbatim ``source_quote`` and the ``page``
it came from, plus the model's own ``confidence``. Evidence is what makes grounding-based
hallucination detection possible downstream.
"""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class DocType(StrEnum):
    contract = "contract"
    invoice = "invoice"
    insurance_form = "insurance_form"
    other = "other"


class Classification(BaseModel):
    doc_type: DocType
    subtype: str | None = Field(
        description="Finer label, e.g. 'license agreement', 'credit note', 'auto claim form'."
    )
    confidence: float = Field(description="0.0-1.0 probability that doc_type is correct.")
    rationale: str = Field(description="One sentence on the decisive evidence.")


class FieldValue(BaseModel):
    value: str | None = Field(
        description="Normalized value, or null when the document does not state it. "
        "Dates as YYYY-MM-DD, amounts as plain decimals without currency symbols."
    )
    source_quote: str | None = Field(
        description="Verbatim span copied from the document that supports the value "
        "(null only when value is null)."
    )
    page: int | None = Field(description="1-based page number of source_quote.")
    confidence: float = Field(description="0.0-1.0 calibrated confidence in value.")


class ExtractedTable(BaseModel):
    title: str | None
    page: int | None
    headers: list[str]
    rows: list[list[str | None]]


# ----------------------------------------------------------------------------- invoice


class LineItem(BaseModel):
    description: str | None
    quantity: str | None
    unit_price: str | None
    amount: str | None
    source_quote: str | None = Field(description="Verbatim text of the line item row.")
    page: int | None
    confidence: float


class InvoiceExtraction(BaseModel):
    invoice_number: FieldValue
    invoice_date: FieldValue
    due_date: FieldValue
    vendor_name: FieldValue
    vendor_address: FieldValue
    vendor_tax_id: FieldValue
    customer_name: FieldValue
    customer_address: FieldValue
    purchase_order: FieldValue
    currency: FieldValue = Field(description="ISO 4217 code, e.g. USD.")
    payment_terms: FieldValue
    subtotal: FieldValue
    tax_amount: FieldValue
    total_amount: FieldValue
    line_items: list[LineItem]
    tables: list[ExtractedTable]


# ----------------------------------------------------------------------- insurance form


class InsuranceFormExtraction(BaseModel):
    form_type: FieldValue = Field(description="e.g. policy declaration, claim form, ACORD 25.")
    policy_number: FieldValue
    claim_number: FieldValue
    insurer_name: FieldValue
    insured_name: FieldValue
    insured_address: FieldValue
    policy_type: FieldValue
    effective_date: FieldValue
    expiration_date: FieldValue
    coverage_limit: FieldValue
    deductible: FieldValue
    premium: FieldValue
    incident_date: FieldValue
    claim_amount: FieldValue
    agent_or_broker: FieldValue
    tables: list[ExtractedTable]


# ----------------------------------------------------------------------------- contract

# The 41 clause categories of CUAD v1 (Contract Understanding Atticus Dataset).
CUAD_CATEGORIES: tuple[str, ...] = (
    "Document Name",
    "Parties",
    "Agreement Date",
    "Effective Date",
    "Expiration Date",
    "Renewal Term",
    "Notice Period To Terminate Renewal",
    "Governing Law",
    "Most Favored Nation",
    "Non-Compete",
    "Exclusivity",
    "No-Solicit Of Customers",
    "Competitive Restriction Exception",
    "No-Solicit Of Employees",
    "Non-Disparagement",
    "Termination For Convenience",
    "Rofr/Rofo/Rofn",
    "Change Of Control",
    "Anti-Assignment",
    "Revenue/Profit Sharing",
    "Price Restrictions",
    "Minimum Commitment",
    "Volume Restriction",
    "Ip Ownership Assignment",
    "Joint Ip Ownership",
    "License Grant",
    "Non-Transferable License",
    "Affiliate License-Licensor",
    "Affiliate License-Licensee",
    "Unlimited/All-You-Can-Eat-License",
    "Irrevocable Or Perpetual License",
    "Source Code Escrow",
    "Post-Termination Services",
    "Audit Rights",
    "Uncapped Liability",
    "Cap On Liability",
    "Liquidated Damages",
    "Warranty Duration",
    "Insurance",
    "Covenant Not To Sue",
    "Third Party Beneficiary",
)

CuadCategory = Literal[CUAD_CATEGORIES]  # type: ignore[valid-type]


class ClauseFinding(BaseModel):
    category: CuadCategory
    excerpts: list[str] = Field(
        description="Verbatim spans from the contract that evidence this category, each "
        "copied exactly (one sentence or clause each)."
    )
    answer: str | None = Field(
        description="Short normalized answer where meaningful: a date (YYYY-MM-DD), a "
        "jurisdiction, a duration, party names joined by '; ', or 'Yes'."
    )
    pages: list[int]
    confidence: float


class ContractExtraction(BaseModel):
    title: FieldValue
    contract_type: FieldValue
    clauses: list[ClauseFinding] = Field(
        description="One entry per CUAD category that the contract contains. Omit "
        "categories that are absent."
    )
    tables: list[ExtractedTable]


# ------------------------------------------------------------------------------- other


class KeyValue(BaseModel):
    key: str
    value: str | None
    source_quote: str | None
    page: int | None
    confidence: float


class GenericExtraction(BaseModel):
    title: FieldValue
    summary: str
    key_values: list[KeyValue]
    tables: list[ExtractedTable]


SCHEMAS: dict[DocType, type[BaseModel]] = {
    DocType.contract: ContractExtraction,
    DocType.invoice: InvoiceExtraction,
    DocType.insurance_form: InsuranceFormExtraction,
    DocType.other: GenericExtraction,
}
