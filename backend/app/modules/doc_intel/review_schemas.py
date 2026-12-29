"""Pydantic v2 Schemas for Document Extraction Persistence & Human Review (Phase 1, Task 8).

Strict security & privacy rules:
- Never expose internal object storage keys, buckets, or credentials in any review DTO.
- Preserve immutable original AI-extracted values alongside non-destructive corrections.
- Distinguish AI-proposed obligation candidates from authoritative `obligations` records.
"""
from __future__ import annotations

from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.modules.doc_intel.extraction_schemas import (
    ContractAuthorityStatus,
    EvidenceReference,
    FieldExtractionStatus,
    FieldValidationStatus,
)


class ReviewDecisionStatus(str, Enum):
    PENDING_REVIEW = "PENDING_REVIEW"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    NEEDS_CORRECTION = "NEEDS_CORRECTION"
    ESCALATED = "ESCALATED"


class CorrectionApprovalStatus(str, Enum):
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class ObligationReviewStatus(str, Enum):
    PENDING_REVIEW = "PENDING_REVIEW"
    APPROVED_CANDIDATE = "APPROVED_CANDIDATE"
    PROMOTED_TO_OBLIGATION = "PROMOTED_TO_OBLIGATION"
    REJECTED = "REJECTED"
    ESCALATED = "ESCALATED"


class PersistedValidationSummaryDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mean_extraction_confidence: float = Field(ge=0.0, le=1.0)
    structural_valid: bool
    evidence_complete: bool
    cross_field_consistent: bool
    human_review_required: bool
    review_reasons: list[str] = Field(default_factory=list)
    structural_errors: list[str] = Field(default_factory=list)
    consistency_warnings: list[str] = Field(default_factory=list)


class HumanCorrectionDTO(BaseModel):
    """Immutable human correction record; original AI value is never mutated."""

    model_config = ConfigDict(extra="forbid")

    correction_id: str
    tenant_id: str
    run_id: str
    fact_id: str
    document_id: str
    field_name: str
    original_value: Any
    corrected_value: Any
    reviewer_id: str
    reviewer_name: str
    reviewer_role: str
    reason: str = Field(min_length=3, max_length=1000)
    submitted_at: str
    approval_status: CorrectionApprovalStatus = CorrectionApprovalStatus.PENDING_APPROVAL
    approved_by_id: Optional[str] = None
    approved_by_name: Optional[str] = None
    approved_at: Optional[str] = None
    approval_note: Optional[str] = None
    audit_reference: str


class ReviewDecisionRecordDTO(BaseModel):
    """Immutable append-only review state transition entry."""

    model_config = ConfigDict(extra="forbid")

    decision_id: str
    tenant_id: str
    target_type: Literal["EXTRACTION_RUN", "EXTRACTED_FACT", "OBLIGATION_CANDIDATE", "CORRECTION"]
    target_id: str
    previous_status: str
    new_status: str
    actor_id: str
    actor_name: str
    actor_role: str
    reason: str
    decided_at: str
    audit_reference: str


class ExtractionAuditEventDTO(BaseModel):
    """Sanitized append-only audit event (zero raw document text or credentials)."""

    model_config = ConfigDict(extra="forbid")

    audit_id: str
    tenant_id: str
    actor_id: str
    actor_name: str
    actor_role: str
    module: str = "DOCUMENT_INTELLIGENCE"
    action: str
    entity_type: str
    entity_id: str
    outcome: Literal["SUCCESS", "DENIED", "CONFLICT"] = "SUCCESS"
    details: str
    created_at: str


class PersistedExtractedFactDTO(BaseModel):
    """Extracted fact with immutable original AI values and separate effective/reviewer state."""

    model_config = ConfigDict(extra="forbid")

    fact_id: str
    run_id: str
    tenant_id: str
    document_id: str
    field_name: str
    original_extracted_value: Optional[str] = None
    original_normalized_value: Any = None
    effective_value: Any = None
    active_correction_id: Optional[str] = None
    data_type: str
    confidence: float = Field(ge=0.0, le=1.0)
    extraction_status: FieldExtractionStatus
    validation_status: FieldValidationStatus
    evidence: Optional[EvidenceReference] = None
    reviewer_status: ReviewDecisionStatus = ReviewDecisionStatus.PENDING_REVIEW
    last_reviewed_by_id: Optional[str] = None
    last_reviewed_by_name: Optional[str] = None
    last_reviewed_at: Optional[str] = None
    last_submitted_correction_by_id: Optional[str] = None


class PersistedObligationCandidateDTO(BaseModel):
    """AI-extracted obligation candidate isolated from authoritative `obligations` until approved."""

    model_config = ConfigDict(extra="forbid")

    candidate_id: str
    run_id: str
    tenant_id: str
    document_id: str
    contract_id: Optional[str] = None
    contract_version_id: Optional[str] = None
    authority_status: ContractAuthorityStatus = ContractAuthorityStatus.CONFLICTING_UNCLEAR
    category: str
    clause_reference: Optional[str] = None
    summary: str
    responsible_party: str
    threshold_or_target: Optional[str] = None
    penalty_or_remedy: Optional[str] = None
    confidence: float = Field(ge=0.0, le=1.0)
    evidence: Optional[EvidenceReference] = None
    review_status: ObligationReviewStatus = ObligationReviewStatus.PENDING_REVIEW
    reviewed_by_id: Optional[str] = None
    reviewed_by_name: Optional[str] = None
    reviewed_at: Optional[str] = None
    promoted_obligation_id: Optional[str] = None
    escalation_reason: Optional[str] = None


class PersistedExtractionRunDTO(BaseModel):
    """Extraction run header — never exposes internal storage_key or secrets."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    tenant_id: str
    document_id: str
    document_name: str
    document_version: str
    document_checksum: str
    document_preview_excerpt: Optional[str] = None
    classification_category: str
    classification_confidence: float = Field(ge=0.0, le=1.0)
    classification_method: str
    extraction_status: Literal["SUCCEEDED", "PARTIAL", "FAILED"] = "SUCCEEDED"
    parser_name: str
    parser_version: str
    ocr_engine: Optional[str] = None
    ocr_version: Optional[str] = None
    model_name: str
    model_version: str
    prompt_version: str
    schema_version: str
    extracted_at: str
    validation_summary: PersistedValidationSummaryDTO
    processing_errors: list[str] = Field(default_factory=list)
    prompt_injection_detected: bool = False
    review_status: ReviewDecisionStatus = ReviewDecisionStatus.PENDING_REVIEW
    fact_count: int = 0
    pending_fact_count: int = 0
    obligation_candidate_count: int = 0


class PendingDocumentReviewSummaryDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    document_id: str
    document_name: str
    document_version: str
    document_checksum: str
    classification_category: str
    review_status: ReviewDecisionStatus
    mean_confidence: float
    human_review_required: bool
    review_reasons: list[str]
    total_facts: int
    pending_facts: int
    obligation_candidates: int
    extracted_at: str


class ExtractionRunDetailResponseDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run: PersistedExtractionRunDTO
    facts: list[PersistedExtractedFactDTO]
    obligations: list[PersistedObligationCandidateDTO]
    corrections: list[HumanCorrectionDTO]
    review_history: list[ReviewDecisionRecordDTO]


# ── API Request Payloads ─────────────────────────────────────────────────────


class FactDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=1000)


class SubmitCorrectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    corrected_value: Any
    reason: str = Field(min_length=3, max_length=1000)


class ReviewCorrectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["APPROVE", "REJECT"]
    note: str = Field(min_length=3, max_length=1000)


class ObligationDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["APPROVE", "REJECT", "ESCALATE", "PROMOTE"]
    reason: str = Field(min_length=3, max_length=1000)
    contract_id: Optional[str] = None
    contract_version_id: Optional[str] = None


class EscalateReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=5, max_length=1000)
    clause_reference: Optional[str] = None
