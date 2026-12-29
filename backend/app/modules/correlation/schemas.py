"""Pydantic v2 Schemas for Cross-Source Evidence Correlation Engine (Phase 1, Task 10).

Supports all 26 cross-source relationship families across ApexERP, ApexDMS, ApexQMS, and ApexMail,
all 6 explicit correlation states, transparent scoring, conflict preservation, and audit history.
Never exposes internal object storage keys or credentials.
"""
from __future__ import annotations

from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class CorrelationState(str, Enum):
    VERIFIED = "VERIFIED"
    AI_PROPOSED = "AI_PROPOSED"
    PENDING_REVIEW = "PENDING_REVIEW"
    AMBIGUOUS = "AMBIGUOUS"
    REJECTED = "REJECTED"
    REVOKED = "REVOKED"


class RelationshipType(str, Enum):
    # A. Contract and procurement (6)
    SUPPLIER_CONTRACT = "SUPPLIER_CONTRACT"
    CONTRACT_AMENDMENT = "CONTRACT_AMENDMENT"
    CONTRACT_VERSION = "CONTRACT_VERSION"
    CONTRACT_PURCHASE_ORDER = "CONTRACT_PURCHASE_ORDER"
    OBLIGATION_PO_LINE = "OBLIGATION_PO_LINE"
    PURCHASE_ORDER_GOODS_RECEIPT = "PURCHASE_ORDER_GOODS_RECEIPT"
    # B. Procurement and finance (7)
    PURCHASE_ORDER_INVOICE = "PURCHASE_ORDER_INVOICE"
    PO_LINE_INVOICE_LINE = "PO_LINE_INVOICE_LINE"
    GOODS_RECEIPT_INVOICE = "GOODS_RECEIPT_INVOICE"
    GRN_LINE_INVOICE_LINE = "GRN_LINE_INVOICE_LINE"
    INVOICE_CREDIT_NOTE = "INVOICE_CREDIT_NOTE"
    INVOICE_DEBIT_NOTE = "INVOICE_DEBIT_NOTE"
    INVOICE_PAYMENT = "INVOICE_PAYMENT"
    # C. Quality assurance (6)
    GOODS_RECEIPT_QUALITY_INSPECTION = "GOODS_RECEIPT_QUALITY_INSPECTION"
    QUALITY_INSPECTION_DEFECT = "QUALITY_INSPECTION_DEFECT"
    DEFECT_NCR = "DEFECT_NCR"
    NCR_CAPA = "NCR_CAPA"
    QUALITY_CERTIFICATE_SUPPLIER = "QUALITY_CERTIFICATE_SUPPLIER"
    QUALITY_CERTIFICATE_CONTRACT_OR_PO = "QUALITY_CERTIFICATE_CONTRACT_OR_PO"
    # D. Email and supporting evidence (7)
    SUPPLIER_EMAIL_THREAD = "SUPPLIER_EMAIL_THREAD"
    EMAIL_THREAD_MESSAGE = "EMAIL_THREAD_MESSAGE"
    EMAIL_MESSAGE_CONTRACT = "EMAIL_MESSAGE_CONTRACT"
    EMAIL_MESSAGE_PO = "EMAIL_MESSAGE_PO"
    EMAIL_MESSAGE_INVOICE = "EMAIL_MESSAGE_INVOICE"
    EMAIL_ATTACHMENT_SUPPORTING_DOC = "EMAIL_ATTACHMENT_SUPPORTING_DOC"
    EMAIL_ATTACHMENT_BUSINESS_RECORD = "EMAIL_ATTACHMENT_BUSINESS_RECORD"


class EvidencePriorityTier(str, Enum):
    TIER_1_EXACT_SOURCE_ID = "TIER_1_EXACT_SOURCE_ID"
    TIER_2_EXACT_CANONICAL_ID = "TIER_2_EXACT_CANONICAL_ID"
    TIER_3_VERIFIED_BUSINESS_REF = "TIER_3_VERIFIED_BUSINESS_REF"
    TIER_4_DOCUMENT_CONTRACT_REF = "TIER_4_DOCUMENT_CONTRACT_REF"
    TIER_5_CONTEXTUAL_METADATA = "TIER_5_CONTEXTUAL_METADATA"


class MatchingEvidenceItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    priority_tier: EvidencePriorityTier
    source_field: str
    target_field: str
    matched_value: str
    description: str


class ConflictingEvidenceItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conflict_code: str
    field_name: str
    source_value: Any = None
    target_value: Any = None
    description: str
    severity: Literal["ERROR", "WARNING"] = "WARNING"


class ScoreBreakdown(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_tier_score: float = Field(ge=0.0, le=1.0)
    corroborating_bonus: float = Field(ge=0.0, le=0.25)
    conflict_penalty: float = Field(ge=0.0, le=1.0)
    ambiguity_penalty: float = Field(ge=0.0, le=1.0)
    final_score: float = Field(ge=0.0, le=1.0)
    explanation: str


class CorrelationValidationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_valid: bool
    auto_verify_eligible: bool
    checks_passed: list[str] = Field(default_factory=list)
    checks_failed: list[str] = Field(default_factory=list)
    recommended_state: CorrelationState


class CorrelationProvenance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_id: str
    rule_id: str
    rule_version: str
    source_system: str
    source_entity_type: str
    source_canonical_id: str
    source_record_id: str
    source_version_fingerprint: str
    target_system: str
    target_entity_type: str
    target_canonical_id: str
    target_record_id: str
    target_version_fingerprint: str
    idempotency_key: str
    created_at_utc: str


class CorrelationCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    relationship_type: RelationshipType
    source_entity_type: str
    source_canonical_id: str
    source_record_id: str
    source_system: str
    source_version_fingerprint: str
    target_entity_type: str
    target_canonical_id: str
    target_record_id: str
    target_system: str
    target_version_fingerprint: str
    rule_id: str
    rule_version: str = "1.0.0"
    priority_tier: EvidencePriorityTier
    matching_evidence: list[MatchingEvidenceItem] = Field(default_factory=list)
    conflicting_evidence: list[ConflictingEvidenceItem] = Field(default_factory=list)
    is_ambiguous: bool = False
    ambiguity_reason: Optional[str] = None
    requires_human_review: bool = False
    human_review_reason: Optional[str] = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class CorrelationHistoryEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    history_id: str
    correlation_id: str
    tenant_id: str
    previous_state: Optional[CorrelationState] = None
    new_state: CorrelationState
    actor_id: Optional[str] = None
    actor_name: str
    actor_role: str
    reason: str
    decided_at_utc: str
    audit_reference: str


class CorrelationRecord(BaseModel):
    """Persisted/service-level cross-source evidence relationship."""

    model_config = ConfigDict(extra="forbid")

    correlation_id: str
    tenant_id: str
    relationship_type: RelationshipType
    state: CorrelationState
    source_entity_type: str
    source_canonical_id: str
    source_record_id: str
    source_system: str
    target_entity_type: str
    target_canonical_id: str
    target_record_id: str
    target_system: str
    rule_id: str
    rule_version: str
    score: ScoreBreakdown
    matching_evidence: list[MatchingEvidenceItem] = Field(default_factory=list)
    conflicting_evidence: list[ConflictingEvidenceItem] = Field(default_factory=list)
    validation: CorrelationValidationResult
    provenance: CorrelationProvenance
    proposed_by_actor_id: Optional[str] = None
    reviewed_by_id: Optional[str] = None
    reviewed_by_name: Optional[str] = None
    reviewed_at_utc: Optional[str] = None
    resolution_reason: Optional[str] = None
    change_status: Literal["NEW", "UNCHANGED_DUPLICATE", "VERSION_UPDATED"] = "NEW"
    history: list[CorrelationHistoryEntry] = Field(default_factory=list)


class CorrelationAuditEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    audit_id: str
    tenant_id: str
    actor_id: Optional[str] = None
    actor_name: str
    actor_role: str
    action: str
    correlation_id: str
    outcome: Literal["SUCCESS", "DENIED", "CONFLICT"] = "SUCCESS"
    details: str
    created_at_utc: str


class CorrelationBatchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_id: str
    total_candidates: int
    created_count: int
    duplicate_count: int
    version_updated_count: int
    state_counts: dict[str, int] = Field(default_factory=dict)
    correlations: list[CorrelationRecord] = Field(default_factory=list)


# ── API Request Payloads ─────────────────────────────────────────────────────


class CorrelateRecordsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    normalized_records: list[dict[str, Any]] = Field(min_length=1)


class CorrelationDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=5, max_length=1000)


class RevokeCorrelationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=5, max_length=1000)
