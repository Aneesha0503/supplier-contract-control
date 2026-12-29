"""Pydantic v2 Schemas for Read-Only Supplier Assurance Evaluation Engine (Phase 1, Task 11).

All monetary and quantity values are string-encoded Python Decimals (never float math).
Read-only by construction: never creates cases, payment holds, invoice changes, or emails.
"""
from __future__ import annotations

from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class EvaluationScope(str, Enum):
    SUPPLIER = "SUPPLIER"
    PURCHASE_ORDER = "PURCHASE_ORDER"
    INVOICE = "INVOICE"
    CONTRACT = "CONTRACT"


class FindingSeverity(str, Enum):
    INFO = "INFO"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class FindingClassification(str, Enum):
    CONFIRMED_DEVIATION = "CONFIRMED_DEVIATION"
    POTENTIAL_DEVIATION = "POTENTIAL_DEVIATION"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    CONFLICTING_EVIDENCE = "CONFLICTING_EVIDENCE"
    NO_DEVIATION = "NO_DEVIATION"


class FindingCategory(str, Enum):
    CONTRACTUAL = "CONTRACTUAL"
    DELIVERY = "DELIVERY"
    QUANTITY = "QUANTITY"
    QUALITY = "QUALITY"
    FINANCIAL = "FINANCIAL"
    EVIDENCE = "EVIDENCE"


class CaseReadinessLevel(str, Enum):
    READY_FOR_INVESTIGATION = "READY_FOR_INVESTIGATION"
    HUMAN_REVIEW_REQUIRED = "HUMAN_REVIEW_REQUIRED"
    MONITOR_ONLY = "MONITOR_ONLY"
    NO_ACTION_REQUIRED = "NO_ACTION_REQUIRED"


class EvidencePointer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_system: str
    entity_type: str
    source_record_id: str
    canonical_id: Optional[str] = None
    correlation_id: Optional[str] = None
    correlation_state: Optional[str] = None
    evidence_role: Literal["AUTHORITATIVE", "OPERATIONAL", "SUPPLIER_CLAIM_UNVERIFIED", "CONFLICTING"] = "OPERATIONAL"
    excerpt: Optional[str] = None


class AssuranceFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    finding_id: str
    tenant_id: str
    supplier_code: Optional[str] = None
    contract_number: Optional[str] = None
    po_number: Optional[str] = None
    invoice_number: Optional[str] = None
    category: FindingCategory
    rule_id: str
    rule_version: str
    classification: FindingClassification
    severity: FindingSeverity
    financial_exposure: Optional[str] = None  # Decimal string
    currency: Optional[str] = None
    explanation: str
    expected_value: Optional[Any] = None
    observed_value: Optional[Any] = None
    supporting_evidence: list[EvidencePointer] = Field(default_factory=list)
    correlation_states: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    conflicting_evidence: list[str] = Field(default_factory=list)
    recommended_next_action: str
    evaluated_at_utc: str
    evaluation_version: int = 1


class FinancialSummaryDTO(BaseModel):
    """Decimal-string financial summary distinguishing gross, confirmed, and recoverable exposure."""

    model_config = ConfigDict(extra="forbid")

    currency: Optional[str] = None
    currencies_observed: list[str] = Field(default_factory=list)
    currency_mismatch_detected: bool = False
    ordered_value: str = "0.0000"
    accepted_payable_value: str = "0.0000"
    rejected_value: str = "0.0000"
    quality_pending_value: str = "0.0000"
    total_invoiced: str = "0.0000"
    credit_debit_offset: str = "0.0000"
    net_invoiced: str = "0.0000"
    gross_exposure: str = "0.0000"
    confirmed_variance: str = "0.0000"
    proposed_recoverable_amount: str = "0.0000"


class QuantitySummaryDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ordered_qty: str = "0.0000"
    delivered_qty: str = "0.0000"
    accepted_qty: str = "0.0000"
    rejected_qty: str = "0.0000"
    quality_pending_qty: str = "0.0000"
    invoiced_qty: str = "0.0000"


class CaseReadinessRecommendation(BaseModel):
    """Advisory recommendation only; never creates cases or starts workflows."""

    model_config = ConfigDict(extra="forbid")

    readiness_level: CaseReadinessLevel
    human_approval_required: Literal[True] = True
    auto_created_case: Literal[False] = False
    recommended_case_type: Optional[str] = None
    triggering_finding_ids: list[str] = Field(default_factory=list)
    rationale: str


class EvaluationProvenance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_id: str
    evaluation_scope: EvaluationScope
    target_identifier: str
    engine_version: str = "1.0.0"
    evaluation_version: int = 1
    input_fingerprint: str
    evaluated_at_utc: str
    evaluated_by_actor_id: Optional[str] = None
    evaluated_by_name: str = "Assurance Engine"
    record_count: int = 0
    correlation_count: int = 0


class SupplierAssuranceEvaluationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evaluation_id: str
    tenant_id: str
    scope: EvaluationScope
    target_identifier: str
    supplier_code: Optional[str] = None
    contract_number: Optional[str] = None
    po_number: Optional[str] = None
    invoice_number: Optional[str] = None
    overall_classification: FindingClassification
    highest_severity: FindingSeverity
    authoritative_contract_version: Optional[str] = None
    unsigned_drafts_excluded: list[str] = Field(default_factory=list)
    quantity_summary: QuantitySummaryDTO
    financial_summary: FinancialSummaryDTO
    findings: list[AssuranceFinding] = Field(default_factory=list)
    case_readiness: CaseReadinessRecommendation
    provenance: EvaluationProvenance
    change_status: Literal["NEW", "UNCHANGED_IDEMPOTENT", "VERSION_INCREMENTED"] = "NEW"
    read_only_mode: Literal[True] = True


class EvaluationAuditEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    audit_id: str
    tenant_id: str
    actor_id: Optional[str] = None
    actor_name: str
    actor_role: str
    action: str
    evaluation_id: str
    details: str
    created_at_utc: str


class RunSupplierAssuranceEvalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    normalized_records: list[dict[str, Any]] = Field(min_length=1)
    correlations: list[dict[str, Any]] = Field(default_factory=list)
    as_of_date: Optional[str] = None
