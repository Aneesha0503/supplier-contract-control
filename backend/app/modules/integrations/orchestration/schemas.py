"""Pydantic v2 Schemas for Durable Ingestion Job Lifecycle & Orchestration (Phase 1, Task 12).

Zero exposure of credentials, encryption keys, or internal storage paths.
"""
from __future__ import annotations

from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class IngestionJobState(str, Enum):
    CREATED = "CREATED"
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    RETRIEVING = "RETRIEVING"
    VALIDATING = "VALIDATING"
    NORMALIZING = "NORMALIZING"
    PERSISTING = "PERSISTING"
    COMPLETED = "COMPLETED"
    COMPLETED_WITH_WARNINGS = "COMPLETED_WITH_WARNINGS"
    FAILED = "FAILED"
    RETRY_PENDING = "RETRY_PENDING"
    CANCELLED = "CANCELLED"


class JobAttemptDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attempt_id: str
    job_id: str
    tenant_id: str
    attempt_number: int
    worker_id: str
    started_at_utc: str
    finished_at_utc: Optional[str] = None
    outcome: Literal["RUNNING", "SUCCEEDED", "SUCCEEDED_WITH_WARNINGS", "FAILED", "RETRY_SCHEDULED", "CANCELLED", "ABANDONED_LEASE_EXPIRED"] = "RUNNING"
    cursor_before: Optional[str] = None
    cursor_after: Optional[str] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None


class IngestionCheckpointDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_id: str
    connector_code: str
    entity_type: str
    last_cursor_token: Optional[str] = None
    last_watermark_utc: Optional[str] = None
    last_job_id: Optional[str] = None
    last_successful_retrieval_utc: Optional[str] = None
    consecutive_failures: int = 0
    updated_at_utc: str


class IdempotencyReceiptDTO(BaseModel):
    """Durable version-aware idempotency receipt."""

    model_config = ConfigDict(extra="forbid")

    receipt_id: str
    tenant_id: str
    source_system: str
    entity_type: str
    source_record_id: str
    source_record_version: str
    source_updated_at_utc: Optional[str] = None
    original_payload_sha256: str
    normalizer_version: str
    pipeline_version: str
    idempotency_key: str
    canonical_id: Optional[str] = None
    status: Literal["APPLIED", "SUPERSEDED_VERSION", "OUT_OF_ORDER_IGNORED"] = "APPLIED"
    recorded_at_utc: str


class DeadLetterRecordDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dead_letter_id: str
    tenant_id: str
    job_id: str
    connector_code: str
    entity_type: str
    source_record_id: Optional[str] = None
    error_code: str
    error_message: str
    attempt_count: int
    original_payload_sha256: Optional[str] = None
    created_at_utc: str


class SourceRetrievalAuditDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    audit_id: str
    tenant_id: str
    job_id: str
    connector_code: str
    entity_type: str
    action: str
    actor_name: str
    outcome: Literal["SUCCESS", "WARNING", "FAILED", "QUARANTINED", "CANCELLED"]
    details: str
    created_at_utc: str


class IngestionJobDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: str
    tenant_id: str
    connector_code: str
    entity_type: str
    mode: Literal["INCREMENTAL_SYNC", "MANUAL_SYNC", "BACKFILL", "WEBHOOK_EVENT"] = "MANUAL_SYNC"
    state: IngestionJobState = IngestionJobState.CREATED
    pipeline_version: str = "1.0.0"
    created_by_id: Optional[str] = None
    created_by_name: str = "System"
    created_at_utc: str
    updated_at_utc: str
    claimed_by_worker_id: Optional[str] = None
    lease_expires_at_utc: Optional[str] = None
    heartbeat_at_utc: Optional[str] = None
    attempt_count: int = 0
    max_retries: int = 3
    next_retry_at_utc: Optional[str] = None
    cancellation_requested: bool = False
    cursor_token: Optional[str] = None
    records_retrieved: int = 0
    records_normalized: int = 0
    records_duplicate: int = 0
    records_out_of_order: int = 0
    documents_processed: int = 0
    validation_failures: int = 0
    quarantined_files: int = 0
    correlations_created: int = 0
    last_error_code: Optional[str] = None
    last_error_message: Optional[str] = None
    completed_at_utc: Optional[str] = None


class CreateIngestionJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    connector_code: str = Field(min_length=2, max_length=64)
    entity_type: str = Field(min_length=2, max_length=64)
    mode: Literal["INCREMENTAL_SYNC", "MANUAL_SYNC", "BACKFILL", "WEBHOOK_EVENT"] = "MANUAL_SYNC"
    max_retries: int = Field(ge=0, le=10, default=3)
    queue_immediately: bool = True


class StaleWorkerLeaseError(RuntimeError):
    """Raised when a worker attempts a fenced mutation with a mismatched worker_id,
    superseded attempt_count, inactive job state, or expired lease (Task 23 / R-01).
    """

    def __init__(
        self,
        message: str,
        *,
        job_id: str,
        expected_worker_id: Optional[str] = None,
        expected_attempt_count: Optional[int] = None,
        actual_worker_id: Optional[str] = None,
        actual_attempt_count: Optional[int] = None,
        actual_state: Optional[str] = None,
        lease_expired: bool = False,
    ) -> None:
        super().__init__(message)
        self.job_id = job_id
        self.expected_worker_id = expected_worker_id
        self.expected_attempt_count = expected_attempt_count
        self.actual_worker_id = actual_worker_id
        self.actual_attempt_count = actual_attempt_count
        self.actual_state = actual_state
        self.lease_expired = lease_expired
