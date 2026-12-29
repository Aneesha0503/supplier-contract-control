"""SQLAlchemy 2.0 ORM models for Document Extraction Persistence & Human Review (Migration 0009).

Five tenant-scoped tables with composite foreign keys, PostgreSQL RLS,
immutability triggers, and database-level separation-of-duties constraints:
  - document_extraction_runs
  - document_extracted_facts
  - document_obligation_candidates
  - document_fact_corrections
  - document_review_decisions
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.entities import JSONVariant, utcnow


class DocumentExtractionRun(Base):
    __tablename__ = "document_extraction_runs"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_doc_ext_runs_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_doc_ext_runs_org_document",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "extraction_status IN ('SUCCEEDED', 'PARTIAL', 'FAILED')",
            name="ck_doc_ext_runs_extraction_status",
        ),
        CheckConstraint(
            "review_status IN ('PENDING_REVIEW', 'APPROVED', 'REJECTED', 'NEEDS_CORRECTION', 'ESCALATED')",
            name="ck_doc_ext_runs_review_status",
        ),
        CheckConstraint(
            "classification_confidence >= 0.0 AND classification_confidence <= 1.0",
            name="ck_doc_ext_runs_cls_conf",
        ),
        Index("ix_doc_ext_runs_org_review_ts", "organization_id", "review_status", "extracted_at"),
        Index("ix_doc_ext_runs_org_doc_ts", "organization_id", "document_id", "extracted_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    document_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    document_name: Mapped[str] = mapped_column(String(255), nullable=False)
    document_version: Mapped[str] = mapped_column(String(64), nullable=False)
    document_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    document_preview_excerpt: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    classification_category: Mapped[str] = mapped_column(String(64), nullable=False)
    classification_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    classification_method: Mapped[str] = mapped_column(String(32), nullable=False, default="RULE_BASED")
    extraction_status: Mapped[str] = mapped_column(String(24), nullable=False, default="SUCCEEDED")
    parser_name: Mapped[str] = mapped_column(String(64), nullable=False)
    parser_version: Mapped[str] = mapped_column(String(64), nullable=False)
    ocr_engine: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    ocr_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    model_name: Mapped[str] = mapped_column(String(128), nullable=False)
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(64), nullable=False)
    schema_version: Mapped[str] = mapped_column(String(64), nullable=False)
    extracted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    validation_summary: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    processing_errors: Mapped[list[str]] = mapped_column(JSONVariant, nullable=False, default=list)
    prompt_injection_detected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING_REVIEW")
    fact_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pending_fact_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    obligation_candidate_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class DocumentExtractedFact(Base):
    __tablename__ = "document_extracted_facts"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_doc_ext_facts_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "extraction_run_id"],
            ["document_extraction_runs.organization_id", "document_extraction_runs.id"],
            name="fk_doc_ext_facts_org_run",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_doc_ext_facts_org_document",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "last_reviewed_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_doc_ext_facts_org_reviewer",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "last_submitted_correction_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_doc_ext_facts_org_corr_sub",
            ondelete="RESTRICT",
        ),
        CheckConstraint("confidence >= 0.0 AND confidence <= 1.0", name="ck_doc_ext_facts_conf"),
        CheckConstraint(
            "reviewer_status IN ('PENDING_REVIEW', 'APPROVED', 'REJECTED', 'NEEDS_CORRECTION', 'ESCALATED')",
            name="ck_doc_ext_facts_reviewer_status",
        ),
        Index("ix_doc_ext_facts_org_run", "organization_id", "extraction_run_id"),
        Index("ix_doc_ext_facts_org_status", "organization_id", "reviewer_status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    extraction_run_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    document_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    field_name: Mapped[str] = mapped_column(String(200), nullable=False)
    # Strictly immutable original AI-extracted values (enforced by PostgreSQL trigger)
    original_extracted_value: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    original_normalized_value: Mapped[Optional[Any]] = mapped_column(JSONVariant, nullable=True)
    # Mutable effective value updated only when an independent human correction is approved
    effective_value: Mapped[Optional[Any]] = mapped_column(JSONVariant, nullable=True)
    active_correction_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    data_type: Mapped[str] = mapped_column(String(32), nullable=False, default="STRING")
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    extraction_status: Mapped[str] = mapped_column(String(32), nullable=False)
    validation_status: Mapped[str] = mapped_column(String(32), nullable=False)
    evidence_reference: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONVariant, nullable=True)
    reviewer_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING_REVIEW")
    last_reviewed_by_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    last_reviewed_by_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    last_reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_submitted_correction_by_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class DocumentObligationCandidate(Base):
    __tablename__ = "document_obligation_candidates"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_doc_obl_cand_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "extraction_run_id"],
            ["document_extraction_runs.organization_id", "document_extraction_runs.id"],
            name="fk_doc_obl_cand_org_run",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_doc_obl_cand_org_document",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_doc_obl_cand_org_contract",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_version_id"],
            ["contract_versions.organization_id", "contract_versions.id"],
            name="fk_doc_obl_cand_org_ctr_ver",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "promoted_obligation_id"],
            ["obligations.organization_id", "obligations.id"],
            name="fk_doc_obl_cand_org_promoted",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "reviewed_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_doc_obl_cand_org_reviewer",
            ondelete="RESTRICT",
        ),
        CheckConstraint("confidence >= 0.0 AND confidence <= 1.0", name="ck_doc_obl_cand_conf"),
        CheckConstraint(
            "review_status IN ('PENDING_REVIEW', 'APPROVED_CANDIDATE', 'PROMOTED_TO_OBLIGATION', 'REJECTED', 'ESCALATED')",
            name="ck_doc_obl_cand_review_status",
        ),
        CheckConstraint(
            "promoted_obligation_id IS NULL OR review_status = 'PROMOTED_TO_OBLIGATION'",
            name="ck_doc_obl_cand_promoted_gate",
        ),
        Index("ix_doc_obl_cand_org_run", "organization_id", "extraction_run_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    extraction_run_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    document_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    contract_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    contract_version_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    authority_status: Mapped[str] = mapped_column(String(48), nullable=False, default="CONFLICTING_UNCLEAR")
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    clause_reference: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    responsible_party: Mapped[str] = mapped_column(String(64), nullable=False, default="SUPPLIER")
    threshold_or_target: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    penalty_or_remedy: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    evidence_reference: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONVariant, nullable=True)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING_REVIEW")
    reviewed_by_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    reviewed_by_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    promoted_obligation_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    escalation_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class DocumentFactCorrection(Base):
    __tablename__ = "document_fact_corrections"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_doc_fact_corr_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "extraction_run_id"],
            ["document_extraction_runs.organization_id", "document_extraction_runs.id"],
            name="fk_doc_fact_corr_org_run",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "fact_id"],
            ["document_extracted_facts.organization_id", "document_extracted_facts.id"],
            name="fk_doc_fact_corr_org_fact",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_doc_fact_corr_org_document",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "reviewer_id"],
            ["users.organization_id", "users.id"],
            name="fk_doc_fact_corr_org_reviewer",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "approved_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_doc_fact_corr_org_approver",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "approval_status IN ('PENDING_APPROVAL', 'APPROVED', 'REJECTED')",
            name="ck_doc_fact_corr_approval_status",
        ),
        CheckConstraint(
            "approved_by_id IS NULL OR approved_by_id <> reviewer_id",
            name="ck_doc_fact_corr_sod_approver",
        ),
        Index("ix_doc_fact_corr_org_fact", "organization_id", "fact_id", "submitted_at"),
        Index("ix_doc_fact_corr_org_run", "organization_id", "extraction_run_id", "submitted_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    extraction_run_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    fact_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    document_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    field_name: Mapped[str] = mapped_column(String(200), nullable=False)
    original_value: Mapped[Optional[Any]] = mapped_column(JSONVariant, nullable=True)
    corrected_value: Mapped[Optional[Any]] = mapped_column(JSONVariant, nullable=True)
    reviewer_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    reviewer_name: Mapped[str] = mapped_column(String(200), nullable=False)
    reviewer_role: Mapped[str] = mapped_column(String(64), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    approval_status: Mapped[str] = mapped_column(String(24), nullable=False, default="PENDING_APPROVAL")
    approved_by_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    approved_by_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    approval_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    audit_reference: Mapped[str] = mapped_column(String(64), nullable=False)


class DocumentReviewDecision(Base):
    """Append-only immutable review decision history protected by PostgreSQL trigger."""

    __tablename__ = "document_review_decisions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_doc_rev_dec_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "actor_id"],
            ["users.organization_id", "users.id"],
            name="fk_doc_rev_dec_org_actor",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "target_type IN ('EXTRACTION_RUN', 'EXTRACTED_FACT', 'OBLIGATION_CANDIDATE', 'CORRECTION')",
            name="ck_doc_rev_dec_target_type",
        ),
        Index("ix_doc_rev_dec_org_target", "organization_id", "target_type", "target_id", "decided_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    target_type: Mapped[str] = mapped_column(String(32), nullable=False)
    target_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    previous_status: Mapped[str] = mapped_column(String(32), nullable=False)
    new_status: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    actor_name: Mapped[str] = mapped_column(String(200), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(64), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    audit_reference: Mapped[str] = mapped_column(String(64), nullable=False)
