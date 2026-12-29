"""SQLAlchemy 2 ORM models for Migration 0013 Cross-Source Correlation Persistence.

Unified onto the shared `app.core.database.Base` declarative registry.
Preserves existing `correlation_links` (`0002`) completely untouched.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


_RELATIONSHIP_TYPES_SQL = (
    "'SUPPLIER_CONTRACT','CONTRACT_AMENDMENT','CONTRACT_VERSION','CONTRACT_PURCHASE_ORDER',"
    "'OBLIGATION_PO_LINE','PURCHASE_ORDER_GOODS_RECEIPT','PURCHASE_ORDER_INVOICE',"
    "'PO_LINE_INVOICE_LINE','GOODS_RECEIPT_INVOICE','GRN_LINE_INVOICE_LINE',"
    "'INVOICE_CREDIT_NOTE','INVOICE_DEBIT_NOTE','INVOICE_PAYMENT',"
    "'GOODS_RECEIPT_QUALITY_INSPECTION','QUALITY_INSPECTION_DEFECT','DEFECT_NCR','NCR_CAPA',"
    "'QUALITY_CERTIFICATE_SUPPLIER','QUALITY_CERTIFICATE_CONTRACT_OR_PO',"
    "'SUPPLIER_EMAIL_THREAD','EMAIL_THREAD_MESSAGE','EMAIL_MESSAGE_CONTRACT',"
    "'EMAIL_MESSAGE_PO','EMAIL_MESSAGE_INVOICE','EMAIL_ATTACHMENT_SUPPORTING_DOC',"
    "'EMAIL_ATTACHMENT_BUSINESS_RECORD'"
)

_STATES_SQL = "'VERIFIED','AI_PROPOSED','PENDING_REVIEW','AMBIGUOUS','REJECTED','REVOKED'"


class CrossSourceCorrelationORM(Base):
    __tablename__ = "cross_source_correlations"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_cs_corr_org_id"),
        UniqueConstraint(
            "organization_id",
            "relationship_type",
            "source_entity_type",
            "source_canonical_id",
            "target_entity_type",
            "target_canonical_id",
            name="uq_cs_corr_org_edge",
        ),
        UniqueConstraint("organization_id", "idempotency_key", name="uq_cs_corr_org_idemp"),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_cs_corr_org_src_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "target_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_cs_corr_org_tgt_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "proposed_by_actor_id"],
            ["users.organization_id", "users.id"],
            name="fk_cs_corr_org_proposer",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "reviewed_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_cs_corr_org_reviewer",
            ondelete="RESTRICT",
        ),
        CheckConstraint(f"relationship_type IN ({_RELATIONSHIP_TYPES_SQL})", name="ck_cs_corr_rel_type"),
        CheckConstraint(f"state IN ({_STATES_SQL})", name="ck_cs_corr_state"),
        CheckConstraint(
            "change_status IN ('NEW','UNCHANGED_DUPLICATE','VERSION_UPDATED')",
            name="ck_cs_corr_change_status",
        ),
        CheckConstraint("confidence_score >= 0 AND confidence_score <= 1", name="ck_cs_corr_conf_bounds"),
        CheckConstraint("version_stamp >= 1", name="ck_cs_corr_ver_pos"),
        CheckConstraint(
            "NOT (source_entity_type = target_entity_type AND source_canonical_id = target_canonical_id)",
            name="ck_cs_corr_no_self_edge",
        ),
        CheckConstraint(
            "state <> 'VERIFIED' OR proposed_by_actor_id IS NULL "
            "OR (reviewed_by_id IS NOT NULL AND proposed_by_actor_id <> reviewed_by_id)",
            name="ck_cs_corr_sod_no_self_verify",
        ),
        Index("ix_cs_corr_org_state", "organization_id", "state", "updated_at"),
        Index("ix_cs_corr_org_src", "organization_id", "source_entity_type", "source_canonical_id"),
        Index("ix_cs_corr_org_tgt", "organization_id", "target_entity_type", "target_canonical_id"),
        Index(
            "ix_cs_corr_org_pending",
            "organization_id",
            "updated_at",
            postgresql_where=text("state IN ('AI_PROPOSED','PENDING_REVIEW','AMBIGUOUS')"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    relationship_type: Mapped[str] = mapped_column(String(64), nullable=False)
    state: Mapped[str] = mapped_column(String(24), nullable=False)
    change_status: Mapped[str] = mapped_column(String(24), nullable=False, default="NEW")
    source_system: Mapped[str] = mapped_column(String(64), nullable=False)
    source_system_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    source_entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    source_canonical_id: Mapped[str] = mapped_column(String(160), nullable=False)
    source_record_id: Mapped[str] = mapped_column(String(160), nullable=False)
    source_version_fingerprint: Mapped[str] = mapped_column(String(128), nullable=False)
    target_system: Mapped[str] = mapped_column(String(64), nullable=False)
    target_system_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    target_entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_canonical_id: Mapped[str] = mapped_column(String(160), nullable=False)
    target_record_id: Mapped[str] = mapped_column(String(160), nullable=False)
    target_version_fingerprint: Mapped[str] = mapped_column(String(128), nullable=False)
    canonical_correlation_link_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    rule_id: Mapped[str] = mapped_column(String(80), nullable=False)
    rule_version: Mapped[str] = mapped_column(String(32), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)
    confidence_score: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    score_breakdown_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    matching_evidence_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    conflicting_evidence_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    validation_result_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    proposed_by_actor_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    reviewed_by_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    reviewed_by_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    version_stamp: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class CrossSourceCorrelationHistoryORM(Base):
    __tablename__ = "cross_source_correlation_history"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_cs_corr_hist_org_id"),
        UniqueConstraint("organization_id", "correlation_id", "sequence_no", name="uq_cs_corr_hist_org_corr_seq"),
        ForeignKeyConstraint(
            ["organization_id", "correlation_id"],
            ["cross_source_correlations.organization_id", "cross_source_correlations.id"],
            name="fk_cs_corr_hist_org_corr",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "actor_id"],
            ["users.organization_id", "users.id"],
            name="fk_cs_corr_hist_org_actor",
            ondelete="RESTRICT",
        ),
        CheckConstraint(f"previous_state IS NULL OR previous_state IN ({_STATES_SQL})", name="ck_cs_corr_hist_prev_state"),
        CheckConstraint(f"new_state IN ({_STATES_SQL})", name="ck_cs_corr_hist_new_state"),
        CheckConstraint("sequence_no >= 1", name="ck_cs_corr_hist_seq_pos"),
        Index("ix_cs_corr_hist_org_corr", "organization_id", "correlation_id", "sequence_no"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    correlation_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    sequence_no: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_state: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    new_state: Mapped[str] = mapped_column(String(24), nullable=False)
    actor_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    actor_name: Mapped[str] = mapped_column(String(200), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(64), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    audit_reference: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key_snapshot: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class CrossSourceCorrelationAuditORM(Base):
    __tablename__ = "cross_source_correlation_audit"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_cs_corr_audit_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "correlation_id"],
            ["cross_source_correlations.organization_id", "cross_source_correlations.id"],
            name="fk_cs_corr_audit_org_corr",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "actor_id"],
            ["users.organization_id", "users.id"],
            name="fk_cs_corr_audit_org_actor",
            ondelete="RESTRICT",
        ),
        CheckConstraint("outcome IN ('SUCCESS','DENIED','CONFLICT')", name="ck_cs_corr_audit_outcome"),
        Index("ix_cs_corr_audit_org_corr", "organization_id", "correlation_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    correlation_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    actor_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    actor_name: Mapped[str] = mapped_column(String(200), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False, default="SUCCESS")
    details: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
