"""SQLAlchemy 2 ORM models for Migration 0010 Contract Knowledge tables.

Unified onto the shared `app.core.database.Base` declarative registry with full
tenant-scoped composite foreign keys, uniqueness constraints, check constraints,
and indexes matching `0010_contract_knowledge_model.py`.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Optional
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


_OBLIGATION_STATES_SQL = (
    "'DETECTED','EXTRACTED','PENDING_REVIEW','APPROVED','ACTIVE','SUSPENDED',"
    "'FULFILLED','BREACHED','EXPIRED','SUPERSEDED','REJECTED','WITHDRAWN'"
)
_AUTHORITY_STATUSES_SQL = (
    "'AUTHORITATIVE','PENDING_EXECUTION','PENDING_EFFECTIVE_DATE','PENDING_REVIEW',"
    "'CONFLICTED','SUPERSEDED','EXPIRED','UNVERIFIED'"
)
_CLAUSE_CATEGORIES_SQL = (
    "'PAYMENT_TERMS','DELIVERY_SCHEDULE','LEAD_TIME','MIN_ORDER_QUANTITY','MAX_ORDER_QUANTITY',"
    "'PRICING_ADJUSTMENT','QUALITY_ACCEPTANCE','REJECTION_THRESHOLD','WARRANTY',"
    "'SERVICE_LEVEL_AGREEMENT','PENALTY_LIQUIDATED_DAMAGES','CERTIFICATION','RENEWAL','TERMINATION'"
)


class ContractClauseORM(Base):
    __tablename__ = "contract_clauses"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_contract_clauses_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_contract_clauses_org_contract",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_version_id"],
            ["contract_versions.organization_id", "contract_versions.id"],
            name="fk_contract_clauses_org_version",
            ondelete="RESTRICT",
        ),
        CheckConstraint(f"clause_category IN ({_CLAUSE_CATEGORIES_SQL})", name="ck_contract_clauses_category"),
        CheckConstraint(f"authority_status IN ({_AUTHORITY_STATUSES_SQL})", name="ck_contract_clauses_authority"),
        Index("ix_contract_clauses_org_ctr", "organization_id", "contract_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    contract_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    contract_version_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    clause_ref: Mapped[str] = mapped_column(String(80), nullable=False)
    clause_category: Mapped[str] = mapped_column(String(64), nullable=False)
    original_clause_text: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_terms_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    is_ambiguous: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ambiguity_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    source_location_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    extraction_run_id: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING_REVIEW")
    authority_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING_REVIEW")
    reviewed_by_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class ObligationStateTransitionORM(Base):
    __tablename__ = "obligation_state_transitions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_obl_transitions_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "obligation_id"],
            ["obligations.organization_id", "obligations.id"],
            name="fk_obl_transitions_org_obl",
            ondelete="RESTRICT",
        ),
        CheckConstraint(f"previous_state IN ({_OBLIGATION_STATES_SQL})", name="ck_obl_trans_prev_state"),
        CheckConstraint(f"new_state IN ({_OBLIGATION_STATES_SQL})", name="ck_obl_trans_new_state"),
        Index("ix_obl_transitions_org_obl", "organization_id", "obligation_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    obligation_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    previous_state: Mapped[str] = mapped_column(String(32), nullable=False)
    new_state: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    actor_role: Mapped[str] = mapped_column(String(80), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    comments: Mapped[str] = mapped_column(Text, nullable=False, default="")
    evidence_references_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class ContractAuthorityResolutionORM(Base):
    __tablename__ = "contract_authority_resolutions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_ctr_auth_res_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_ctr_auth_res_org_ctr",
            ondelete="RESTRICT",
        ),
        CheckConstraint(f"overall_authority_status IN ({_AUTHORITY_STATUSES_SQL})", name="ck_ctr_auth_res_status"),
        Index("ix_ctr_auth_res_org_ctr", "organization_id", "contract_id", "resolved_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    contract_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)
    overall_authority_status: Mapped[str] = mapped_column(String(32), nullable=False)
    authoritative_version_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    applied_amendment_ids_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    effective_terms_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    assessments_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    reasoning_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    evidence_references_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    resolved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class ContractConflictORM(Base):
    __tablename__ = "contract_conflicts"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_ctr_conflicts_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_ctr_conflicts_org_ctr",
            ondelete="RESTRICT",
        ),
        CheckConstraint("status IN ('OPEN','UNDER_REVIEW','RESOLVED','DISMISSED')", name="ck_ctr_conflicts_status"),
        Index("ix_ctr_conflicts_org_ctr", "organization_id", "contract_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    contract_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    conflict_type: Mapped[str] = mapped_column(String(40), nullable=False)
    affected_clause_or_term: Mapped[str] = mapped_column(String(160), nullable=False)
    conflicting_entity_ids_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="OPEN")
    detected_by: Mapped[str] = mapped_column(String(120), nullable=False, default="SYSTEM_AUTHORITY_ENGINE")
    winning_entity_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    resolution_rationale: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    resolved_by_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    evidence_references_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
