"""SQLAlchemy 2 ORM models for Migration 0012 Durable Ingestion Orchestration tables.

Unified onto the shared `app.core.database.Base` declarative registry.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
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


class IngestionJobORM(Base):
    __tablename__ = "ingestion_jobs"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_ingestion_jobs_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_ing_jobs_org_src_sys",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "state IN ('CREATED','QUEUED','RUNNING','RETRIEVING','VALIDATING','NORMALIZING',"
            "'PERSISTING','COMPLETED','COMPLETED_WITH_WARNINGS','FAILED','RETRY_PENDING','CANCELLED')",
            name="ck_ing_jobs_state",
        ),
        CheckConstraint(
            "mode IN ('INCREMENTAL_SYNC','MANUAL_SYNC','BACKFILL','WEBHOOK_EVENT')",
            name="ck_ing_jobs_mode",
        ),
        CheckConstraint("attempt_count >= 0 AND max_retries >= 0", name="ck_ing_jobs_retry_nonneg"),
        Index("ix_ing_jobs_org_state", "organization_id", "state", "created_at"),
        Index(
            "ix_ing_jobs_claimable",
            "state",
            "lease_expires_at",
            "next_retry_at",
            "created_at",
            postgresql_where=text(
                "state IN ('QUEUED','RETRY_PENDING','RUNNING','RETRIEVING','VALIDATING','NORMALIZING','PERSISTING')"
            ),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    source_system_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    connector_code: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    mode: Mapped[str] = mapped_column(String(32), nullable=False, default="MANUAL_SYNC")
    state: Mapped[str] = mapped_column(String(32), nullable=False, default="CREATED")
    pipeline_version: Mapped[str] = mapped_column(String(32), nullable=False, default="1.0.0")
    trace_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    created_by_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    created_by_name: Mapped[str] = mapped_column(String(200), nullable=False, default="System")
    claimed_by_worker_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    lease_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    heartbeat_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    next_retry_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    cancellation_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cancellation_requested_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    cursor_token: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    records_retrieved: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_normalized: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_duplicate: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_out_of_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    documents_processed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    validation_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    quarantined_files: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    correlations_created: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error_code: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    last_error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class IngestionJobAttemptORM(Base):
    __tablename__ = "ingestion_job_attempts"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_ing_attempts_org_id"),
        UniqueConstraint("organization_id", "job_id", "attempt_number", name="uq_ing_attempts_org_job_num"),
        ForeignKeyConstraint(
            ["organization_id", "job_id"],
            ["ingestion_jobs.organization_id", "ingestion_jobs.id"],
            name="fk_ing_attempts_org_job",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "outcome IN ('RUNNING','SUCCEEDED','SUCCEEDED_WITH_WARNINGS','FAILED',"
            "'RETRY_SCHEDULED','CANCELLED','ABANDONED_LEASE_EXPIRED')",
            name="ck_ing_attempts_outcome",
        ),
        CheckConstraint("attempt_number >= 1", name="ck_ing_attempts_num_pos"),
        Index("ix_ing_attempts_org_job", "organization_id", "job_id", "attempt_number"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    job_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    worker_id: Mapped[str] = mapped_column(String(120), nullable=False)
    lease_acquired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    lease_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False, default="RUNNING")
    retry_classification: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    reclaimed_from_worker_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    cursor_before: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    cursor_after: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    error_code: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class IngestionIdempotencyReceiptORM(Base):
    __tablename__ = "ingestion_idempotency_receipts"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_ing_idemp_org_id"),
        UniqueConstraint("organization_id", "idempotency_key", name="uq_ing_idemp_org_key"),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_ing_idemp_org_src_sys",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('APPLIED','SUPERSEDED_VERSION','OUT_OF_ORDER_IGNORED')",
            name="ck_ing_idemp_status",
        ),
        Index(
            "ix_ing_idemp_org_src_rec",
            "organization_id",
            "source_system",
            "entity_type",
            "source_record_id",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    source_system_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    source_system: Mapped[str] = mapped_column(String(64), nullable=False)
    source_event_id: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    source_record_id: Mapped[str] = mapped_column(String(160), nullable=False)
    source_record_version: Mapped[str] = mapped_column(String(64), nullable=False)
    source_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    original_payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    normalizer_version: Mapped[str] = mapped_column(String(32), nullable=False)
    pipeline_version: Mapped[str] = mapped_column(String(32), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)
    canonical_id: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="APPLIED")
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class IngestionDeadLetterORM(Base):
    __tablename__ = "ingestion_dead_letters"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_ing_dlq_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "job_id"],
            ["ingestion_jobs.organization_id", "ingestion_jobs.id"],
            name="fk_ing_dlq_org_job",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "attempt_id"],
            ["ingestion_job_attempts.organization_id", "ingestion_job_attempts.id"],
            name="fk_ing_dlq_org_attempt",
            ondelete="RESTRICT",
        ),
        CheckConstraint("resolution_state IN ('OPEN','REPLAYED','RESOLVED','DISMISSED')", name="ck_ing_dlq_state"),
        CheckConstraint("attempt_count >= 0", name="ck_ing_dlq_attempts_nonneg"),
        Index("ix_ing_dlq_org_job_state", "organization_id", "job_id", "resolution_state"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    job_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    attempt_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    connector_code: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    source_event_id: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    source_record_id: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    failure_classification: Mapped[str] = mapped_column(String(48), nullable=False, default="PERMANENT_FAILURE")
    error_code: Mapped[str] = mapped_column(String(64), nullable=False)
    error_message: Mapped[str] = mapped_column(Text, nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    original_payload_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    retry_eligible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    resolution_state: Mapped[str] = mapped_column(String(24), nullable=False, default="OPEN")
    replay_history_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    replayed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class SourceRetrievalAuditORM(Base):
    __tablename__ = "source_retrieval_audit"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_src_ret_audit_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "job_id"],
            ["ingestion_jobs.organization_id", "ingestion_jobs.id"],
            name="fk_src_ret_audit_org_job",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_src_ret_audit_org_src_sys",
            ondelete="RESTRICT",
        ),
        CheckConstraint("outcome IN ('SUCCESS','WARNING','FAILED','QUARANTINED','CANCELLED')", name="ck_src_ret_audit_outcome"),
        Index("ix_src_ret_audit_org_job", "organization_id", "job_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    source_system_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    job_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    attempt_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    connector_code: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_name: Mapped[str] = mapped_column(String(200), nullable=False, default="System")
    cursor_or_page: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    records_retrieved: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    http_status: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    response_digest_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    outcome: Mapped[str] = mapped_column(String(24), nullable=False)
    details: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
