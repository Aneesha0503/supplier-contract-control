"""Typed Pydantic v2 schemas for the SCC Contract Knowledge Model & Obligation Lifecycle.

All financial and quantitative values use strict Decimal parsing (no float inputs)
and preserve verbatim source text alongside normalized structured representations.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal, Optional
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.contracts.schemas import parse_decimal_4, validate_iso4217


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:12]}"


# ── Canonical Enumerations ───────────────────────────────────────────────────


class ContractType(StrEnum):
    SUPPLIER_CONTRACT = "SUPPLIER_CONTRACT"
    MASTER_SERVICE_AGREEMENT = "MASTER_SERVICE_AGREEMENT"
    STATEMENT_OF_WORK = "STATEMENT_OF_WORK"
    PURCHASE_AGREEMENT = "PURCHASE_AGREEMENT"
    SERVICE_AGREEMENT = "SERVICE_AGREEMENT"
    DELIVERY_AGREEMENT = "DELIVERY_AGREEMENT"
    QUALITY_AGREEMENT = "QUALITY_AGREEMENT"
    AMENDMENT = "AMENDMENT"
    CONTRACT_SCHEDULE = "CONTRACT_SCHEDULE"
    ANNEXURE = "ANNEXURE"
    SUPPORTING_DOCUMENT = "SUPPORTING_DOCUMENT"
    OTHER = "OTHER"


class ExecutionStatus(StrEnum):
    DRAFT = "DRAFT"
    UNDER_REVIEW = "UNDER_REVIEW"
    APPROVED_UNSIGNED = "APPROVED_UNSIGNED"
    EXECUTED = "EXECUTED"
    SUPERSEDED = "SUPERSEDED"
    TERMINATED = "TERMINATED"
    EXPIRED = "EXPIRED"


class ContractStatus(StrEnum):
    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    EXPIRING_SOON = "EXPIRING_SOON"
    EXPIRED = "EXPIRED"
    TERMINATED = "TERMINATED"
    SUPERSEDED = "SUPERSEDED"
    SUSPENDED = "SUSPENDED"


class VersionKind(StrEnum):
    ORIGINAL = "ORIGINAL"
    EXECUTED = "EXECUTED"
    DRAFT = "DRAFT"
    REVISED = "REVISED"
    SUPERSEDED = "SUPERSEDED"
    AMENDMENT_LINKED = "AMENDMENT_LINKED"
    RENEWAL = "RENEWAL"
    TERMINATED = "TERMINATED"
    EXPIRED = "EXPIRED"
    CORRECTION = "CORRECTION"


class AmendmentLifecycleState(StrEnum):
    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    UNDER_REVIEW = "UNDER_REVIEW"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EXECUTED = "EXECUTED"
    EFFECTIVE = "EFFECTIVE"
    SUPERSEDED = "SUPERSEDED"
    WITHDRAWN = "WITHDRAWN"


class ObligationCategory(StrEnum):
    DELIVERY = "DELIVERY"
    QUANTITY = "QUANTITY"
    QUALITY = "QUALITY"
    PRICING = "PRICING"
    PAYMENT = "PAYMENT"
    SERVICE_LEVEL = "SERVICE_LEVEL"
    WARRANTY = "WARRANTY"
    CERTIFICATION = "CERTIFICATION"
    COMPLIANCE = "COMPLIANCE"
    DOCUMENTATION = "DOCUMENTATION"
    REPORTING = "REPORTING"
    RENEWAL = "RENEWAL"
    TERMINATION = "TERMINATION"
    PENALTY = "PENALTY"
    LIABILITY = "LIABILITY"
    OTHER = "OTHER"


class ObligationLifecycleState(StrEnum):
    DETECTED = "DETECTED"
    EXTRACTED = "EXTRACTED"
    PENDING_REVIEW = "PENDING_REVIEW"
    APPROVED = "APPROVED"
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    FULFILLED = "FULFILLED"
    BREACHED = "BREACHED"
    EXPIRED = "EXPIRED"
    SUPERSEDED = "SUPERSEDED"
    REJECTED = "REJECTED"
    WITHDRAWN = "WITHDRAWN"


class AuthorityStatus(StrEnum):
    AUTHORITATIVE = "AUTHORITATIVE"
    PENDING_EXECUTION = "PENDING_EXECUTION"
    PENDING_EFFECTIVE_DATE = "PENDING_EFFECTIVE_DATE"
    PENDING_REVIEW = "PENDING_REVIEW"
    CONFLICTED = "CONFLICTED"
    SUPERSEDED = "SUPERSEDED"
    EXPIRED = "EXPIRED"
    UNVERIFIED = "UNVERIFIED"


class ReviewStatus(StrEnum):
    NOT_REQUIRED = "NOT_REQUIRED"
    PENDING_REVIEW = "PENDING_REVIEW"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CORRECTED = "CORRECTED"
    ESCALATED = "ESCALATED"


class ClauseCategory(StrEnum):
    PAYMENT_TERMS = "PAYMENT_TERMS"
    DELIVERY_SCHEDULE = "DELIVERY_SCHEDULE"
    LEAD_TIME = "LEAD_TIME"
    MIN_ORDER_QUANTITY = "MIN_ORDER_QUANTITY"
    MAX_ORDER_QUANTITY = "MAX_ORDER_QUANTITY"
    PRICING_ADJUSTMENT = "PRICING_ADJUSTMENT"
    QUALITY_ACCEPTANCE = "QUALITY_ACCEPTANCE"
    REJECTION_THRESHOLD = "REJECTION_THRESHOLD"
    WARRANTY = "WARRANTY"
    SERVICE_LEVEL_AGREEMENT = "SERVICE_LEVEL_AGREEMENT"
    PENALTY_LIQUIDATED_DAMAGES = "PENALTY_LIQUIDATED_DAMAGES"
    CERTIFICATION = "CERTIFICATION"
    RENEWAL = "RENEWAL"
    TERMINATION = "TERMINATION"


class ConflictStatus(StrEnum):
    OPEN = "OPEN"
    UNDER_REVIEW = "UNDER_REVIEW"
    RESOLVED = "RESOLVED"
    DISMISSED = "DISMISSED"


class SeverityLevel(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class OriginType(StrEnum):
    INTEGRATION = "INTEGRATION"
    AI_EXTRACTED = "AI_EXTRACTED"
    HUMAN_AUTHORED = "HUMAN_AUTHORED"
    SUPPLIER_CLAIM = "SUPPLIER_CLAIM"


# ── Provenance & Shared Value Objects ────────────────────────────────────────


class EvidenceProvenance(BaseModel):
    """Verifiable source provenance without exposing internal storage paths or credentials."""

    model_config = ConfigDict(extra="forbid")

    source_system: str = Field(min_length=1, max_length=80)
    source_record_id: str = Field(min_length=1, max_length=160)
    document_id: Optional[str] = Field(default=None, max_length=160)
    document_sha256: Optional[str] = Field(default=None, min_length=64, max_length=64)
    page: Optional[int] = Field(default=None, ge=1)
    paragraph: Optional[str] = Field(default=None, max_length=120)
    table_ref: Optional[str] = Field(default=None, max_length=120)
    cell_ref: Optional[str] = Field(default=None, max_length=120)
    extraction_run_id: Optional[str] = Field(default=None, max_length=160)
    correlation_link_id: Optional[str] = Field(default=None, max_length=160)
    correlation_status: Optional[Literal["VERIFIED", "PROPOSED", "AMBIGUOUS", "REJECTED"]] = None
    excerpt: Optional[str] = Field(default=None, max_length=2000)


class ContractingParty(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["BUYER", "SUPPLIER", "GUARANTOR", "AFFILIATE", "SUBCONTRACTOR"]
    legal_name: str = Field(min_length=1, max_length=255)
    entity_id: Optional[str] = Field(default=None, max_length=160)


# ── Canonical Contract, Version & Amendment Models ───────────────────────────


class ContractKnowledgeRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contract_id: str = Field(default_factory=lambda: new_id("ctr"))
    tenant_id: str = Field(min_length=1, max_length=120)
    organization_id: str = Field(min_length=1, max_length=120)
    supplier_id: str = Field(min_length=1, max_length=120)
    supplier_name: str = Field(default="", max_length=255)
    parent_contract_id: Optional[str] = Field(default=None, max_length=120)
    contract_reference: str = Field(min_length=2, max_length=120)
    title: str = Field(min_length=2, max_length=255)
    contract_type: ContractType
    contracting_parties: list[ContractingParty] = Field(default_factory=list)
    execution_status: ExecutionStatus = ExecutionStatus.DRAFT
    effective_date: date
    expiry_date: Optional[date] = None
    renewal_date: Optional[date] = None
    governing_currency: str = Field(default="USD", min_length=3, max_length=8)
    contract_value: Optional[Decimal] = None
    payment_terms: str = Field(default="Net 45", max_length=120)
    delivery_terms: str = Field(default="", max_length=255)
    contract_status: ContractStatus = ContractStatus.DRAFT
    authority_status: AuthorityStatus = AuthorityStatus.UNVERIFIED
    source_system: str = Field(default="ApexDMS", max_length=80)
    source_record_id: str = Field(min_length=1, max_length=160)
    original_document_refs: list[str] = Field(default_factory=list)
    provenance: list[EvidenceProvenance] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    @field_validator("contract_value", mode="before")
    @classmethod
    def _v_val(cls, v: Any) -> Optional[Decimal]:
        if v is None:
            return None
        dec = parse_decimal_4(v, field_name="contract_value")
        if dec < Decimal("0.0000"):
            raise ValueError("contract_value must be non-negative.")
        return dec

    @field_validator("governing_currency")
    @classmethod
    def _v_cur(cls, v: str) -> str:
        return validate_iso4217(v)

    @model_validator(mode="after")
    def _v_dates(self) -> "ContractKnowledgeRecord":
        if self.expiry_date is not None and self.expiry_date < self.effective_date:
            raise ValueError("expiry_date cannot precede effective_date.")
        return self


class ContractVersionRecord(BaseModel):
    """Immutable finalized contract version snapshot."""

    model_config = ConfigDict(extra="forbid")

    version_id: str = Field(default_factory=lambda: new_id("ver"))
    tenant_id: str = Field(min_length=1, max_length=120)
    contract_id: str = Field(min_length=1, max_length=120)
    sequence_number: int = Field(ge=1)
    version_number: str = Field(min_length=1, max_length=40)
    version_kind: VersionKind = VersionKind.ORIGINAL
    amendment_id: Optional[str] = Field(default=None, max_length=120)
    source_document_ref: Optional[str] = Field(default=None, max_length=160)
    document_sha256: Optional[str] = Field(default=None, min_length=64, max_length=64)
    source_system: str = Field(default="ApexDMS", max_length=80)
    source_record_id: str = Field(min_length=1, max_length=160)
    execution_status: ExecutionStatus = ExecutionStatus.DRAFT
    effective_date: date
    expiry_date: Optional[date] = None
    supersedes_version_id: Optional[str] = Field(default=None, max_length=120)
    superseded_by_version_id: Optional[str] = Field(default=None, max_length=120)
    approval_status: ReviewStatus = ReviewStatus.PENDING_REVIEW
    authority_status: AuthorityStatus = AuthorityStatus.UNVERIFIED
    is_finalized: bool = False
    terms_snapshot: dict[str, Any] = Field(default_factory=dict)
    provenance: list[EvidenceProvenance] = Field(default_factory=list)
    uploaded_at: datetime = Field(default_factory=utcnow)
    created_at: datetime = Field(default_factory=utcnow)
    created_by: Optional[str] = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def _v_dates(self) -> "ContractVersionRecord":
        if self.expiry_date is not None and self.expiry_date < self.effective_date:
            raise ValueError("expiry_date cannot precede effective_date.")
        return self


class ContractAmendmentRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amendment_id: str = Field(default_factory=lambda: new_id("amd"))
    tenant_id: str = Field(min_length=1, max_length=120)
    contract_id: str = Field(min_length=1, max_length=120)
    amendment_reference: str = Field(min_length=2, max_length=120)
    amendment_number: int = Field(ge=1)
    title: str = Field(min_length=2, max_length=255)
    source_document_ref: Optional[str] = Field(default=None, max_length=160)
    document_sha256: Optional[str] = Field(default=None, min_length=64, max_length=64)
    changed_clauses: list[str] = Field(default_factory=list)
    original_terms: dict[str, Any] = Field(default_factory=dict)
    proposed_revised_terms: dict[str, Any] = Field(default_factory=dict)
    lifecycle_state: AmendmentLifecycleState = AmendmentLifecycleState.DRAFT
    approval_status: ReviewStatus = ReviewStatus.PENDING_REVIEW
    execution_status: ExecutionStatus = ExecutionStatus.DRAFT
    authority_status: AuthorityStatus = AuthorityStatus.PENDING_REVIEW
    origin_type: OriginType = OriginType.INTEGRATION
    effective_date: date
    expiry_date: Optional[date] = None
    supersedes_amendment_id: Optional[str] = Field(default=None, max_length=120)
    resulting_version_id: Optional[str] = Field(default=None, max_length=120)
    submitted_by: Optional[str] = Field(default=None, max_length=120)
    approved_by: Optional[str] = Field(default=None, max_length=120)
    executed_by: Optional[str] = Field(default=None, max_length=120)
    executed_document_ref: Optional[str] = Field(default=None, max_length=160)
    executed_document_sha256: Optional[str] = Field(default=None, min_length=64, max_length=64)
    human_review_decision: Optional[str] = Field(default=None, max_length=120)
    review_reason: str = Field(default="", max_length=1000)
    evidence_references: list[EvidenceProvenance] = Field(default_factory=list)
    uploaded_at: datetime = Field(default_factory=utcnow)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    @model_validator(mode="after")
    def _v_dates(self) -> "ContractAmendmentRecord":
        if self.expiry_date is not None and self.expiry_date < self.effective_date:
            raise ValueError("expiry_date cannot precede effective_date.")
        return self


# ── Obligation Knowledge Model & Transition History ──────────────────────────


class ObligationTransitionRecord(BaseModel):
    """Immutable state-transition record for an obligation."""

    model_config = ConfigDict(extra="forbid")

    transition_id: str = Field(default_factory=lambda: new_id("otr"))
    tenant_id: str = Field(min_length=1, max_length=120)
    obligation_id: str = Field(min_length=1, max_length=120)
    previous_state: ObligationLifecycleState
    new_state: ObligationLifecycleState
    actor_id: str = Field(min_length=1, max_length=120)
    actor_role: str = Field(min_length=1, max_length=80)
    reason: str = Field(min_length=1, max_length=1000)
    comments: str = Field(default="", max_length=2000)
    evidence_references: list[EvidenceProvenance] = Field(default_factory=list)
    timestamp: datetime = Field(default_factory=utcnow)


class ContractObligationRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    obligation_id: str = Field(default_factory=lambda: new_id("obl"))
    tenant_id: str = Field(min_length=1, max_length=120)
    contract_id: str = Field(min_length=1, max_length=120)
    contract_version_id: Optional[str] = Field(default=None, max_length=120)
    amendment_reference: Optional[str] = Field(default=None, max_length=120)
    supplier_id: str = Field(min_length=1, max_length=120)
    category: ObligationCategory
    title: str = Field(min_length=2, max_length=255)
    description: str = Field(default="", max_length=4000)
    responsible_party: str = Field(min_length=1, max_length=160)
    beneficiary: str = Field(min_length=1, max_length=160)
    trigger_condition: str = Field(default="", max_length=500)
    expected_action: str = Field(min_length=1, max_length=500)
    expected_quantity: Optional[Decimal] = None
    expected_value: Optional[Decimal] = None
    currency: Optional[str] = Field(default=None, min_length=3, max_length=8)
    unit_of_measurement: Optional[str] = Field(default=None, max_length=40)
    frequency: str = Field(default="PER_ORDER", max_length=80)
    start_date: Optional[date] = None
    due_date: Optional[date] = None
    recurring_schedule: Optional[str] = Field(default=None, max_length=120)
    expiry_date: Optional[date] = None
    tolerance_threshold: Optional[str] = Field(default=None, max_length=200)
    severity: SeverityLevel = SeverityLevel.MEDIUM
    is_mandatory: bool = True
    origin_type: OriginType = OriginType.AI_EXTRACTED
    lifecycle_state: ObligationLifecycleState = ObligationLifecycleState.EXTRACTED
    authority_status: AuthorityStatus = AuthorityStatus.PENDING_REVIEW
    review_status: ReviewStatus = ReviewStatus.PENDING_REVIEW
    source_document_ref: Optional[str] = Field(default=None, max_length=160)
    provenance: list[EvidenceProvenance] = Field(default_factory=list)
    extraction_run_id: Optional[str] = Field(default=None, max_length=160)
    extraction_candidate_id: Optional[str] = Field(default=None, max_length=160)
    proposed_by: Optional[str] = Field(default=None, max_length=120)
    approved_by: Optional[str] = Field(default=None, max_length=120)
    approved_at: Optional[datetime] = None
    approval_rationale: Optional[str] = Field(default=None, max_length=1000)
    superseded_by_obligation_id: Optional[str] = Field(default=None, max_length=120)
    supersedes_obligation_id: Optional[str] = Field(default=None, max_length=120)
    correction_history: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    @field_validator("expected_quantity", "expected_value", mode="before")
    @classmethod
    def _v_num(cls, v: Any) -> Optional[Decimal]:
        if v is None:
            return None
        return parse_decimal_4(v, field_name="expected_value")

    @field_validator("currency")
    @classmethod
    def _v_cur(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        return validate_iso4217(v)


# ── Clause & Term Knowledge ──────────────────────────────────────────────────


class ContractClauseRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clause_id: str = Field(default_factory=lambda: new_id("cls"))
    tenant_id: str = Field(min_length=1, max_length=120)
    contract_id: str = Field(min_length=1, max_length=120)
    contract_version_id: str = Field(min_length=1, max_length=120)
    clause_ref: str = Field(min_length=1, max_length=80)
    clause_category: ClauseCategory
    original_clause_text: str = Field(min_length=1, max_length=8000)
    normalized_terms: dict[str, Any] = Field(default_factory=dict)
    is_ambiguous: bool = False
    ambiguity_note: Optional[str] = Field(default=None, max_length=1000)
    source_location: Optional[EvidenceProvenance] = None
    extraction_run_id: Optional[str] = Field(default=None, max_length=160)
    review_status: ReviewStatus = ReviewStatus.PENDING_REVIEW
    authority_status: AuthorityStatus = AuthorityStatus.PENDING_REVIEW
    reviewed_by: Optional[str] = Field(default=None, max_length=120)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


# ── Conflicts & Authority Resolution ─────────────────────────────────────────


class ContractConflictRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conflict_id: str = Field(default_factory=lambda: new_id("cnf"))
    tenant_id: str = Field(min_length=1, max_length=120)
    contract_id: str = Field(min_length=1, max_length=120)
    conflict_type: Literal[
        "AMENDMENT_OVERLAP",
        "CLAUSE_CONTRADICTION",
        "AMBIGUOUS_CLAUSE",
        "UNVERIFIED_CLAIM",
        "EFFECTIVE_DATE_COLLISION",
    ]
    affected_clause_or_term: str = Field(min_length=1, max_length=160)
    conflicting_entity_ids: list[str] = Field(min_length=1)
    description: str = Field(min_length=5, max_length=2000)
    status: ConflictStatus = ConflictStatus.OPEN
    detected_by: str = Field(default="SYSTEM_AUTHORITY_ENGINE", max_length=120)
    winning_entity_id: Optional[str] = Field(default=None, max_length=120)
    resolution_rationale: Optional[str] = Field(default=None, max_length=2000)
    resolved_by: Optional[str] = Field(default=None, max_length=120)
    resolved_at: Optional[datetime] = None
    evidence_references: list[EvidenceProvenance] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utcnow)


class AuthorityItemAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entity_type: Literal["CONTRACT_VERSION", "AMENDMENT", "OBLIGATION", "CLAUSE", "SUPPLIER_CLAIM"]
    entity_id: str
    reference: str
    authority_status: AuthorityStatus
    effective_date: Optional[date] = None
    expiry_date: Optional[date] = None
    reason: str
    evidence_references: list[EvidenceProvenance] = Field(default_factory=list)


class AuthorityResolutionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resolution_id: str = Field(default_factory=lambda: new_id("auth"))
    tenant_id: str
    contract_id: str
    as_of_date: date
    overall_authority_status: AuthorityStatus
    authoritative_version_id: Optional[str] = None
    applied_amendment_ids: list[str] = Field(default_factory=list)
    effective_terms: dict[str, Any] = Field(default_factory=dict)
    assessments: list[AuthorityItemAssessment] = Field(default_factory=list)
    conflicts: list[ContractConflictRecord] = Field(default_factory=list)
    reasoning: list[str] = Field(default_factory=list)
    evidence_references: list[EvidenceProvenance] = Field(default_factory=list)
    resolved_at: datetime = Field(default_factory=utcnow)


class ContractKnowledgeAuditEvent(BaseModel):
    """Append-only audit entry for contract knowledge operations."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str = Field(default_factory=lambda: new_id("ckaud"))
    tenant_id: str
    contract_id: str
    entity_type: str
    entity_id: str
    action: str
    actor_id: str
    actor_role: str
    reason: str = ""
    previous_state: Optional[dict[str, Any]] = None
    new_state: Optional[dict[str, Any]] = None
    timestamp: datetime = Field(default_factory=utcnow)
