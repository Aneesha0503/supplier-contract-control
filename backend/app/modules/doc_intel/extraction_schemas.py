"""Typed Pydantic v2 Semantic Extraction & Contract Obligation Schemas (Phase 1, Task 7).

Every extracted field carries original_value, normalized_value, data_type, confidence,
evidence reference, extraction_status (EXTRACTED | MISSING | AMBIGUOUS | INVALID | NEEDS_REVIEW),
and validation_status. Monetary/quantity values use string-encoded Decimals (no float math).
"""
from __future__ import annotations

from enum import Enum
from typing import Any, Generic, Literal, Optional, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class FieldExtractionStatus(str, Enum):
    EXTRACTED = "EXTRACTED"
    MISSING = "MISSING"
    AMBIGUOUS = "AMBIGUOUS"
    INVALID = "INVALID"
    NEEDS_REVIEW = "NEEDS_REVIEW"


class FieldValidationStatus(str, Enum):
    VALID = "VALID"
    INVALID_FORMAT = "INVALID_FORMAT"
    ARITHMETIC_MISMATCH = "ARITHMETIC_MISMATCH"
    MISSING_EVIDENCE = "MISSING_EVIDENCE"
    PENDING_REVIEW = "PENDING_REVIEW"
    HUMAN_VERIFIED = "HUMAN_VERIFIED"
    HUMAN_CORRECTED = "HUMAN_CORRECTED"


class EvidenceReference(BaseModel):
    """Exact provenance pointer linking an extracted fact back to its source document."""

    model_config = ConfigDict(extra="forbid")

    tenant_id: str
    document_id: str
    document_version: str
    sha256: str
    page_number: Optional[int] = None
    section_heading: Optional[str] = None
    paragraph_index: Optional[int] = None
    table_index: Optional[int] = None
    row_index: Optional[int] = None
    col_index: Optional[int] = None
    sheet_name: Optional[str] = None
    cell_ref: Optional[str] = None
    email_message_id: Optional[str] = None
    original_text: str = Field(min_length=1)
    text_origin: Literal["NATIVE_TEXT", "OCR_TEXT"] = "NATIVE_TEXT"


class ExtractedField(BaseModel, Generic[T]):
    model_config = ConfigDict(extra="forbid")

    original_value: Optional[str] = None
    normalized_value: Optional[T] = None
    data_type: Literal["STRING", "DECIMAL", "MONEY", "DATE", "DATETIME", "ENUM", "BOOLEAN", "LIST"] = "STRING"
    confidence: float = Field(ge=0.0, le=1.0, default=0.0)
    evidence: Optional[EvidenceReference] = None
    extraction_status: FieldExtractionStatus = FieldExtractionStatus.MISSING
    validation_status: FieldValidationStatus = FieldValidationStatus.PENDING_REVIEW
    notes: Optional[str] = None


def missing_field(data_type: str = "STRING", note: Optional[str] = None) -> ExtractedField[Any]:
    return ExtractedField(
        original_value=None,
        normalized_value=None,
        data_type=data_type,  # type: ignore[arg-type]
        confidence=0.0,
        evidence=None,
        extraction_status=FieldExtractionStatus.MISSING,
        validation_status=FieldValidationStatus.PENDING_REVIEW,
        notes=note,
    )


# ── A. Supplier Contract ─────────────────────────────────────────────────────


class ContractAuthorityStatus(str, Enum):
    EXECUTED_AGREEMENT = "EXECUTED_AGREEMENT"
    UNSIGNED_DRAFT = "UNSIGNED_DRAFT"
    AMENDMENT = "AMENDMENT"
    SUPERSEDED_VERSION = "SUPERSEDED_VERSION"
    EXPIRED_AGREEMENT = "EXPIRED_AGREEMENT"
    CONFLICTING_UNCLEAR = "CONFLICTING_UNCLEAR"


class SupplierContractExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = "contract_v1.0"
    authority_status: ContractAuthorityStatus = ContractAuthorityStatus.CONFLICTING_UNCLEAR
    contract_number: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    supplier_name: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    supplier_reference: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    buyer_name: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    effective_date: ExtractedField[str] = Field(default_factory=lambda: missing_field("DATE"))
    expiration_date: ExtractedField[str] = Field(default_factory=lambda: missing_field("DATE"))
    contract_currency: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    payment_terms: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    delivery_terms: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    quantity_commitments: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    unit_pricing: ExtractedField[str] = Field(default_factory=lambda: missing_field("MONEY"))
    quality_obligations: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    service_level_obligations: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    penalties: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    liquidated_damages: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    warranty_terms: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    termination_clauses: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    reporting_requirements: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    renewal_conditions: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    amendment_references: ExtractedField[list[str]] = Field(default_factory=lambda: missing_field("LIST"))


# ── B. Contract Amendment ────────────────────────────────────────────────────


class ContractAmendmentExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = "amendment_v1.0"
    authority_status: ContractAuthorityStatus = ContractAuthorityStatus.UNSIGNED_DRAFT
    amendment_number: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    original_contract_reference: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    amendment_date: ExtractedField[str] = Field(default_factory=lambda: missing_field("DATE"))
    effective_date: ExtractedField[str] = Field(default_factory=lambda: missing_field("DATE"))
    modified_clauses: ExtractedField[list[str]] = Field(default_factory=lambda: missing_field("LIST"))
    previous_values: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    proposed_new_values: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    execution_status: ExtractedField[str] = Field(default_factory=lambda: missing_field("ENUM"))
    parties_involved: ExtractedField[list[str]] = Field(default_factory=lambda: missing_field("LIST"))
    appears_to_supersede_earlier_version: ExtractedField[bool] = Field(default_factory=lambda: missing_field("BOOLEAN"))


# ── C. Invoice ───────────────────────────────────────────────────────────────


class ExtractedLineItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    line_number: int = 1
    item_code: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    description: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    quantity: ExtractedField[str] = Field(default_factory=lambda: missing_field("DECIMAL"))
    unit: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    unit_price: ExtractedField[str] = Field(default_factory=lambda: missing_field("MONEY"))
    line_amount: ExtractedField[str] = Field(default_factory=lambda: missing_field("MONEY"))


class InvoiceExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = "invoice_v1.0"
    invoice_number: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    supplier: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    po_reference: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    invoice_date: ExtractedField[str] = Field(default_factory=lambda: missing_field("DATE"))
    due_date: ExtractedField[str] = Field(default_factory=lambda: missing_field("DATE"))
    currency: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    line_items: list[ExtractedLineItem] = Field(default_factory=list)
    tax: ExtractedField[str] = Field(default_factory=lambda: missing_field("MONEY"))
    discounts: ExtractedField[str] = Field(default_factory=lambda: missing_field("MONEY"))
    total_amount: ExtractedField[str] = Field(default_factory=lambda: missing_field("MONEY"))
    payment_terms: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))


# ── D. Purchase Order ────────────────────────────────────────────────────────


class PurchaseOrderExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = "po_v1.0"
    po_number: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    supplier: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    contract_reference: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    po_date: ExtractedField[str] = Field(default_factory=lambda: missing_field("DATE"))
    delivery_deadline: ExtractedField[str] = Field(default_factory=lambda: missing_field("DATE"))
    line_items: list[ExtractedLineItem] = Field(default_factory=list)
    currency: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    total_amount: ExtractedField[str] = Field(default_factory=lambda: missing_field("MONEY"))


# ── E. Goods Receipt Note ────────────────────────────────────────────────────


class GoodsReceiptExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = "grn_v1.0"
    grn_number: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    po_reference: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    supplier: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    receipt_date: ExtractedField[str] = Field(default_factory=lambda: missing_field("DATE"))
    item_references: ExtractedField[list[str]] = Field(default_factory=lambda: missing_field("LIST"))
    received_quantity: ExtractedField[str] = Field(default_factory=lambda: missing_field("DECIMAL"))
    accepted_quantity: ExtractedField[str] = Field(default_factory=lambda: missing_field("DECIMAL"))
    rejected_quantity: ExtractedField[str] = Field(default_factory=lambda: missing_field("DECIMAL"))
    batch_references: ExtractedField[list[str]] = Field(default_factory=lambda: missing_field("LIST"))


# ── F. Quality Reports (Inspection / NCR / CAPA) ────────────────────────────


class QualityReportExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = "quality_v1.0"
    inspection_id: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    supplier: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    po_reference: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    batch_or_lot_number: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    inspection_date: ExtractedField[str] = Field(default_factory=lambda: missing_field("DATE"))
    inspected_quantity: ExtractedField[str] = Field(default_factory=lambda: missing_field("DECIMAL"))
    accepted_quantity: ExtractedField[str] = Field(default_factory=lambda: missing_field("DECIMAL"))
    rejected_quantity: ExtractedField[str] = Field(default_factory=lambda: missing_field("DECIMAL"))
    defect_descriptions: ExtractedField[list[str]] = Field(default_factory=lambda: missing_field("LIST"))
    ncr_references: ExtractedField[list[str]] = Field(default_factory=lambda: missing_field("LIST"))
    capa_references: ExtractedField[list[str]] = Field(default_factory=lambda: missing_field("LIST"))


# ── G. Supplier Emails ───────────────────────────────────────────────────────


class SupplierEmailClaim(BaseModel):
    """Explicitly distinguishes an unverified supplier claim from independently verified evidence."""

    model_config = ConfigDict(extra="forbid")

    claim_type: Literal["DELIVERY_COMMITMENT", "DELAY_EXPLANATION", "DISPUTE", "QUALITY_CLAIM", "PROMISED_CAPA", "OTHER"]
    claim_text: str
    verification_classification: Literal["SUPPLIER_CLAIM_UNVERIFIED"] = "SUPPLIER_CLAIM_UNVERIFIED"
    evidence: Optional[EvidenceReference] = None


class SupplierEmailExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = "email_v1.0"
    sender: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    recipient: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    subject: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    sent_timestamp: ExtractedField[str] = Field(default_factory=lambda: missing_field("DATETIME"))
    thread_reference: ExtractedField[str] = Field(default_factory=lambda: missing_field("STRING"))
    po_references: ExtractedField[list[str]] = Field(default_factory=lambda: missing_field("LIST"))
    contract_references: ExtractedField[list[str]] = Field(default_factory=lambda: missing_field("LIST"))
    invoice_references: ExtractedField[list[str]] = Field(default_factory=lambda: missing_field("LIST"))
    supplier_claims: list[SupplierEmailClaim] = Field(default_factory=list)
    attachment_references: ExtractedField[list[str]] = Field(default_factory=lambda: missing_field("LIST"))


# ── H. Contract Obligations ──────────────────────────────────────────────────


class ObligationCategory(str, Enum):
    DELIVERY = "DELIVERY"
    QUANTITY = "QUANTITY"
    PRICING = "PRICING"
    PAYMENT = "PAYMENT"
    QUALITY = "QUALITY"
    SERVICE_LEVEL = "SERVICE_LEVEL"
    WARRANTY = "WARRANTY"
    REPORTING = "REPORTING"
    PENALTY = "PENALTY"
    TERMINATION = "TERMINATION"
    OTHER = "OTHER"


class ExtractedObligation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    obligation_id: str
    contract_reference: str
    supplier_reference: str
    category: ObligationCategory
    description: str
    required_action: str
    responsible_party: Literal["SUPPLIER", "BUYER", "MUTUAL"] = "SUPPLIER"
    value_numeric: Optional[str] = None  # Decimal string (qty, amount, or percentage)
    unit: Optional[str] = None
    currency: Optional[str] = None
    effective_date: Optional[str] = None
    due_date_or_schedule: Optional[str] = None
    conditions: Optional[str] = None
    penalty_or_consequence: Optional[str] = None
    source_clause: str
    evidence: Optional[EvidenceReference] = None
    confidence_score: float = Field(ge=0.0, le=1.0)
    review_status: Literal["PENDING_HUMAN_REVIEW", "HUMAN_VERIFIED", "HUMAN_REJECTED", "AMBIGUOUS_CONFLICT"] = "PENDING_HUMAN_REVIEW"
