"""PostgreSQL-Backed Durable Ingestion Orchestration Store (Phase 1, Task 15).

Replaces process-local `InMemoryOrchestrationStore` for production FastAPI routes
and background workers. Enforces:
- Transaction-local PostgreSQL RLS (`set_rls_org_context`) on every operation.
- Multi-worker safe job claiming via `SELECT ... FOR UPDATE SKIP LOCKED`.
- Worker lease heartbeat and expired-lease crash recovery.
- Database-enforced tenant-scoped idempotency (`ON CONFLICT (organization_id, idempotency_key) DO NOTHING`).
- Reuse of existing `source_systems` and `source_sync_checkpoints` tables.
- Atomic batch commit context (`atomic_batch`) so failed batches roll back without advancing checkpoints.
- Secret/credential redaction before persisting errors or audit details.
"""
from __future__ import annotations

import logging
import re
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Iterator, Optional
from uuid import UUID, uuid4

from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.database import set_rls_org_context
from app.models.canonical import SourceSyncCheckpoint, SourceSystem
from app.models.ingestion_orchestration import (
    IngestionDeadLetterORM,
    IngestionIdempotencyReceiptORM,
    IngestionJobAttemptORM,
    IngestionJobORM,
    SourceRetrievalAuditORM,
)
from app.modules.integrations.orchestration.job_fsm import ACTIVE_JOB_STATES, validate_job_transition
from app.modules.integrations.orchestration.schemas import (
    DeadLetterRecordDTO,
    IdempotencyReceiptDTO,
    IngestionCheckpointDTO,
    IngestionJobDTO,
    IngestionJobState,
    JobAttemptDTO,
    SourceRetrievalAuditDTO,
    StaleWorkerLeaseError,
)
from app.modules.integrations.orchestration.store import compute_durable_idempotency_key

logger = logging.getLogger(__name__)

_ACTIVE_STATE_VALUES: tuple[str, ...] = tuple(s.value for s in ACTIVE_JOB_STATES)

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)(authorization\s*[:=]\s*bearer\s+)[A-Za-z0-9._\-+/=]+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-+/=]{8,}"), r"\1[REDACTED]"),
    (re.compile(r"(?i)((?:api[_-]?key|token|secret|password|passwd|pwd)\s*[:=]\s*)[^\s,;\"']+"), r"\1[REDACTED]"),
)


def redact_sensitive_text(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    out = value
    for pat, repl in _SECRET_PATTERNS:
        out = pat.sub(repl, out)
    return out


def _now_dt() -> datetime:
    return datetime.now(timezone.utc)


def _to_iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _parse_iso(val: Optional[str]) -> Optional[datetime]:
    if not val:
        return None
    dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _to_uuid(val: Optional[str]) -> Optional[UUID]:
    if not val:
        return None
    return UUID(str(val))


def _job_orm_to_dto(row: IngestionJobORM) -> IngestionJobDTO:
    return IngestionJobDTO(
        job_id=str(row.id),
        tenant_id=str(row.organization_id),
        connector_code=row.connector_code,
        entity_type=row.entity_type,
        mode=row.mode,  # type: ignore[arg-type]
        state=IngestionJobState(row.state),
        pipeline_version=row.pipeline_version,
        created_by_id=str(row.created_by_id) if row.created_by_id else None,
        created_by_name=row.created_by_name,
        created_at_utc=_to_iso(row.created_at) or "",
        updated_at_utc=_to_iso(row.updated_at) or "",
        claimed_by_worker_id=row.claimed_by_worker_id,
        lease_expires_at_utc=_to_iso(row.lease_expires_at),
        heartbeat_at_utc=_to_iso(row.heartbeat_at),
        attempt_count=row.attempt_count,
        max_retries=row.max_retries,
        next_retry_at_utc=_to_iso(row.next_retry_at),
        cancellation_requested=row.cancellation_requested,
        cursor_token=row.cursor_token,
        records_retrieved=row.records_retrieved,
        records_normalized=row.records_normalized,
        records_duplicate=row.records_duplicate,
        records_out_of_order=row.records_out_of_order,
        documents_processed=row.documents_processed,
        validation_failures=row.validation_failures,
        quarantined_files=row.quarantined_files,
        correlations_created=row.correlations_created,
        last_error_code=row.last_error_code,
        last_error_message=row.last_error_message,
        completed_at_utc=_to_iso(row.completed_at),
    )


def _attempt_orm_to_dto(row: IngestionJobAttemptORM) -> JobAttemptDTO:
    return JobAttemptDTO(
        attempt_id=str(row.id),
        job_id=str(row.job_id),
        tenant_id=str(row.organization_id),
        attempt_number=row.attempt_number,
        worker_id=row.worker_id,
        started_at_utc=_to_iso(row.started_at) or "",
        finished_at_utc=_to_iso(row.finished_at),
        outcome=row.outcome,  # type: ignore[arg-type]
        cursor_before=row.cursor_before,
        cursor_after=row.cursor_after,
        error_code=row.error_code,
        error_message=row.error_message,
    )


def _receipt_orm_to_dto(row: IngestionIdempotencyReceiptORM) -> IdempotencyReceiptDTO:
    return IdempotencyReceiptDTO(
        receipt_id=str(row.id),
        tenant_id=str(row.organization_id),
        source_system=row.source_system,
        entity_type=row.entity_type,
        source_record_id=row.source_record_id,
        source_record_version=row.source_record_version,
        source_updated_at_utc=_to_iso(row.source_updated_at),
        original_payload_sha256=row.original_payload_sha256,
        normalizer_version=row.normalizer_version,
        pipeline_version=row.pipeline_version,
        idempotency_key=row.idempotency_key,
        canonical_id=row.canonical_id,
        status=row.status,  # type: ignore[arg-type]
        recorded_at_utc=_to_iso(row.first_seen_at) or "",
    )


def _dlq_orm_to_dto(row: IngestionDeadLetterORM) -> DeadLetterRecordDTO:
    return DeadLetterRecordDTO(
        dead_letter_id=str(row.id),
        tenant_id=str(row.organization_id),
        job_id=str(row.job_id),
        connector_code=row.connector_code,
        entity_type=row.entity_type,
        source_record_id=row.source_record_id,
        error_code=row.error_code,
        error_message=row.error_message,
        attempt_count=row.attempt_count,
        original_payload_sha256=row.original_payload_sha256,
        created_at_utc=_to_iso(row.created_at) or "",
    )


def _audit_orm_to_dto(row: SourceRetrievalAuditORM) -> SourceRetrievalAuditDTO:
    return SourceRetrievalAuditDTO(
        audit_id=str(row.id),
        tenant_id=str(row.organization_id),
        job_id=str(row.job_id),
        connector_code=row.connector_code,
        entity_type=row.entity_type,
        action=row.action,
        actor_name=row.actor_name,
        outcome=row.outcome,  # type: ignore[arg-type]
        details=row.details,
        created_at_utc=_to_iso(row.created_at) or "",
    )


class PostgresOrchestrationStore:
    """Durable, tenant-isolated PostgreSQL orchestration store for production & workers."""

    def __init__(
        self,
        db: Session,
        *,
        tenant_id: Optional[str] = None,
        max_concurrent_per_tenant: int = 4,
        max_concurrent_per_connector: int = 2,
        auto_commit: bool = True,
    ) -> None:
        self.db = db
        self.default_tenant_id = tenant_id
        self.max_concurrent_per_tenant = max_concurrent_per_tenant
        self.max_concurrent_per_connector = max_concurrent_per_connector
        self._auto_commit = auto_commit
        self._in_atomic_batch = False

    def _bind_rls(self, tenant_id: Optional[str]) -> UUID:
        effective = tenant_id or self.default_tenant_id
        if not effective:
            current = self.db.execute(text("SELECT current_setting('app.current_tenant_id', true)")).scalar()
            if current:
                return UUID(str(current))
            raise ValueError("tenant_id is required when no transaction-local RLS org context is active.")
        org_uuid = UUID(str(effective))
        set_rls_org_context(self.db, org_uuid)
        return org_uuid

    def _maybe_commit(self) -> None:
        if self._auto_commit and not self._in_atomic_batch:
            self.db.commit()
        else:
            self.db.flush()

    @contextmanager
    def atomic_batch(self, *, tenant_id: str) -> Iterator[None]:
        """Execute a multi-step batch (idempotency + job state + checkpoint) in one ACID transaction.

        If any error occurs inside the block, all writes including idempotency receipts
        and checkpoint updates are rolled back atomically.
        """
        if self._in_atomic_batch:
            self._bind_rls(tenant_id)
            yield
            return
        self._in_atomic_batch = True
        try:
            self._bind_rls(tenant_id)
            yield
            if self._auto_commit:
                self.db.commit()
            else:
                self.db.flush()
        except Exception:
            self.db.rollback()
            raise
        finally:
            self._in_atomic_batch = False

    def _resolve_source_system_id(self, org_uuid: UUID, connector_code: str) -> Optional[UUID]:
        stmt = select(SourceSystem.id).where(
            SourceSystem.organization_id == org_uuid,
            func.upper(SourceSystem.system_code) == connector_code.strip().upper(),
        )
        return self.db.execute(stmt).scalar_one_or_none()

    # ── Jobs ─────────────────────────────────────────────────────────────────

    def create_job(self, job: IngestionJobDTO) -> IngestionJobDTO:
        org_uuid = self._bind_rls(job.tenant_id)
        src_sys_id = self._resolve_source_system_id(org_uuid, job.connector_code)
        now = _now_dt()
        row = IngestionJobORM(
            id=UUID(job.job_id),
            organization_id=org_uuid,
            source_system_id=src_sys_id,
            connector_code=job.connector_code.strip().upper(),
            entity_type=job.entity_type.strip().upper(),
            mode=job.mode,
            state=job.state.value,
            pipeline_version=job.pipeline_version,
            created_by_id=_to_uuid(job.created_by_id),
            created_by_name=job.created_by_name,
            claimed_by_worker_id=job.claimed_by_worker_id,
            lease_expires_at=_parse_iso(job.lease_expires_at_utc),
            heartbeat_at=_parse_iso(job.heartbeat_at_utc),
            attempt_count=job.attempt_count,
            max_retries=job.max_retries,
            next_retry_at=_parse_iso(job.next_retry_at_utc),
            cancellation_requested=job.cancellation_requested,
            cursor_token=job.cursor_token,
            records_retrieved=job.records_retrieved,
            records_normalized=job.records_normalized,
            records_duplicate=job.records_duplicate,
            records_out_of_order=job.records_out_of_order,
            documents_processed=job.documents_processed,
            validation_failures=job.validation_failures,
            quarantined_files=job.quarantined_files,
            correlations_created=job.correlations_created,
            last_error_code=job.last_error_code,
            last_error_message=redact_sensitive_text(job.last_error_message),
            completed_at=_parse_iso(job.completed_at_utc),
            created_at=_parse_iso(job.created_at_utc) or now,
            updated_at=_parse_iso(job.updated_at_utc) or now,
        )
        self.db.add(row)
        self.db.flush()
        dto = _job_orm_to_dto(row)
        self._maybe_commit()
        return dto

    def get_job(self, *, tenant_id: str, job_id: str) -> Optional[IngestionJobDTO]:
        org_uuid = self._bind_rls(tenant_id)
        try:
            jid = UUID(job_id)
        except ValueError:
            return None
        row = self.db.execute(
            select(IngestionJobORM).where(
                IngestionJobORM.organization_id == org_uuid,
                IngestionJobORM.id == jid,
            )
        ).scalar_one_or_none()
        return _job_orm_to_dto(row) if row is not None else None

    def list_jobs(
        self,
        *,
        tenant_id: str,
        connector_code: Optional[str] = None,
        state: Optional[IngestionJobState] = None,
    ) -> list[IngestionJobDTO]:
        org_uuid = self._bind_rls(tenant_id)
        stmt = select(IngestionJobORM).where(IngestionJobORM.organization_id == org_uuid)
        if connector_code:
            stmt = stmt.where(IngestionJobORM.connector_code == connector_code.strip().upper())
        if state is not None:
            stmt = stmt.where(IngestionJobORM.state == state.value)
        stmt = stmt.order_by(IngestionJobORM.created_at.desc())
        rows = self.db.execute(stmt).scalars().all()
        return [_job_orm_to_dto(r) for r in rows]

    def update_job(self, job: IngestionJobDTO) -> IngestionJobDTO:
        org_uuid = self._bind_rls(job.tenant_id)
        row = self.db.execute(
            select(IngestionJobORM)
            .where(IngestionJobORM.organization_id == org_uuid, IngestionJobORM.id == UUID(job.job_id))
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise KeyError(f"Job '{job.job_id}' not found for tenant '{job.tenant_id}'.")
        row.state = job.state.value
        row.claimed_by_worker_id = job.claimed_by_worker_id
        row.lease_expires_at = _parse_iso(job.lease_expires_at_utc)
        row.heartbeat_at = _parse_iso(job.heartbeat_at_utc)
        row.attempt_count = job.attempt_count
        row.max_retries = job.max_retries
        row.next_retry_at = _parse_iso(job.next_retry_at_utc)
        row.cancellation_requested = job.cancellation_requested
        row.cursor_token = job.cursor_token
        row.records_retrieved = job.records_retrieved
        row.records_normalized = job.records_normalized
        row.records_duplicate = job.records_duplicate
        row.records_out_of_order = job.records_out_of_order
        row.documents_processed = job.documents_processed
        row.validation_failures = job.validation_failures
        row.quarantined_files = job.quarantined_files
        row.correlations_created = job.correlations_created
        row.last_error_code = job.last_error_code
        row.last_error_message = redact_sensitive_text(job.last_error_message)
        row.completed_at = _parse_iso(job.completed_at_utc)
        row.updated_at = _now_dt()
        self.db.flush()
        dto = _job_orm_to_dto(row)
        self._maybe_commit()
        return dto

    def _db_now(self, now: Optional[datetime] = None) -> datetime:
        """Return database-consistent UTC timestamp (or explicit test override)."""
        if now is not None:
            return now if now.tzinfo is not None else now.replace(tzinfo=timezone.utc)
        db_ts = self.db.execute(text("SELECT clock_timestamp()")).scalar_one()
        if db_ts.tzinfo is None:
            return db_ts.replace(tzinfo=timezone.utc)
        return db_ts.astimezone(timezone.utc)

    def _validate_worker_lease(
        self,
        row: IngestionJobORM,
        *,
        expected_worker_id: Optional[str],
        expected_attempt_count: Optional[int],
        require_active_lease: bool,
        ts: datetime,
    ) -> None:
        """Enforce atomic worker ownership, attempt-count fencing, active state, and lease expiry."""
        lease_exp = row.lease_expires_at
        if lease_exp is not None and lease_exp.tzinfo is None:
            lease_exp = lease_exp.replace(tzinfo=timezone.utc)
        is_expired = lease_exp is None or lease_exp <= ts
        wrong_worker = expected_worker_id is not None and row.claimed_by_worker_id != expected_worker_id
        stale_attempt = expected_attempt_count is not None and row.attempt_count != expected_attempt_count
        inactive_state = require_active_lease and row.state not in _ACTIVE_STATE_VALUES
        check_expiry = require_active_lease or expected_worker_id is not None

        if wrong_worker or stale_attempt or inactive_state or (check_expiry and is_expired):
            reasons: list[str] = []
            if wrong_worker:
                reasons.append(
                    f"worker mismatch (expected={expected_worker_id!r}, actual={row.claimed_by_worker_id!r})"
                )
            if stale_attempt:
                reasons.append(
                    f"attempt_count mismatch (expected={expected_attempt_count}, actual={row.attempt_count})"
                )
            if inactive_state:
                reasons.append(f"job state '{row.state}' is not active")
            if check_expiry and is_expired:
                reasons.append("worker lease expired")
            msg = f"Stale worker lease rejected for job '{row.id}': {'; '.join(reasons)}."
            logger.warning(
                "ingestion_stale_worker_lease_rejected",
                extra={
                    "job_id": str(row.id),
                    "expected_worker_id": expected_worker_id,
                    "expected_attempt_count": expected_attempt_count,
                    "actual_worker_id": row.claimed_by_worker_id,
                    "actual_attempt_count": row.attempt_count,
                    "actual_state": row.state,
                    "lease_expired": is_expired,
                },
            )
            raise StaleWorkerLeaseError(
                msg,
                job_id=str(row.id),
                expected_worker_id=expected_worker_id,
                expected_attempt_count=expected_attempt_count,
                actual_worker_id=row.claimed_by_worker_id,
                actual_attempt_count=row.attempt_count,
                actual_state=row.state,
                lease_expired=is_expired,
            )

    def transition_job(
        self,
        *,
        tenant_id: str,
        job_id: str,
        target_state: IngestionJobState,
        expected_worker_id: Optional[str] = None,
        expected_attempt_count: Optional[int] = None,
        require_active_lease: bool = False,
        now: Optional[datetime] = None,
        **updates,
    ) -> IngestionJobDTO:
        org_uuid = self._bind_rls(tenant_id)
        row = self.db.execute(
            select(IngestionJobORM)
            .where(IngestionJobORM.organization_id == org_uuid, IngestionJobORM.id == UUID(job_id))
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise KeyError(f"Job '{job_id}' not found for tenant '{tenant_id}'.")
        ts = self._db_now(now)
        if expected_worker_id is not None or expected_attempt_count is not None or require_active_lease:
            self._validate_worker_lease(
                row,
                expected_worker_id=expected_worker_id,
                expected_attempt_count=expected_attempt_count,
                require_active_lease=require_active_lease,
                ts=ts,
            )
        validate_job_transition(IngestionJobState(row.state), target_state)
        row.state = target_state.value
        row.updated_at = ts

        field_map = {
            "claimed_by_worker_id": ("claimed_by_worker_id", None),
            "lease_expires_at_utc": ("lease_expires_at", _parse_iso),
            "heartbeat_at_utc": ("heartbeat_at", _parse_iso),
            "next_retry_at_utc": ("next_retry_at", _parse_iso),
            "completed_at_utc": ("completed_at", _parse_iso),
            "cancellation_requested": ("cancellation_requested", None),
            "cursor_token": ("cursor_token", None),
            "records_retrieved": ("records_retrieved", None),
            "records_normalized": ("records_normalized", None),
            "records_duplicate": ("records_duplicate", None),
            "records_out_of_order": ("records_out_of_order", None),
            "documents_processed": ("documents_processed", None),
            "validation_failures": ("validation_failures", None),
            "quarantined_files": ("quarantined_files", None),
            "correlations_created": ("correlations_created", None),
            "last_error_code": ("last_error_code", None),
            "last_error_message": ("last_error_message", redact_sensitive_text),
            "attempt_count": ("attempt_count", None),
        }
        for key, val in updates.items():
            if key in field_map:
                col_name, converter = field_map[key]
                setattr(row, col_name, converter(val) if converter else val)
        if updates.get("cancellation_requested") and row.cancellation_requested_at is None:
            row.cancellation_requested_at = ts

        self.db.flush()
        dto = _job_orm_to_dto(row)
        self._maybe_commit()
        return dto

    # ── Multi-Worker Safe Claim, Heartbeat & Abandoned Lease Recovery ────────

    def claim_next_job(
        self,
        *,
        worker_id: str,
        lease_seconds: int = 30,
        now: Optional[datetime] = None,
        tenant_id: Optional[str] = None,
    ) -> Optional[IngestionJobDTO]:
        """Claim the next eligible job using PostgreSQL `SELECT ... FOR UPDATE SKIP LOCKED`."""
        org_uuid = self._bind_rls(tenant_id)
        ts = now or _now_dt()

        # Check per-tenant and per-connector active concurrency quotas
        active_rows = self.db.execute(
            select(IngestionJobORM.connector_code, func.count(IngestionJobORM.id))
            .where(
                IngestionJobORM.organization_id == org_uuid,
                IngestionJobORM.state.in_(_ACTIVE_STATE_VALUES),
            )
            .group_by(IngestionJobORM.connector_code)
        ).all()
        active_by_connector: dict[str, int] = {str(cc): int(cnt) for cc, cnt in active_rows}
        total_active = sum(active_by_connector.values())
        if total_active >= self.max_concurrent_per_tenant:
            return None

        exhausted_connectors = [
            cc for cc, cnt in active_by_connector.items() if cnt >= self.max_concurrent_per_connector
        ]

        # Candidate selection with real PostgreSQL FOR UPDATE SKIP LOCKED LIMIT 1
        # (locks strictly 1 row so concurrent workers immediately claim other queued jobs)
        filters = [
            IngestionJobORM.organization_id == org_uuid,
            IngestionJobORM.cancellation_requested.is_(False),
            or_(
                IngestionJobORM.state == IngestionJobState.QUEUED.value,
                and_(
                    IngestionJobORM.state == IngestionJobState.RETRY_PENDING.value,
                    or_(
                        IngestionJobORM.next_retry_at.is_(None),
                        IngestionJobORM.next_retry_at <= ts,
                    ),
                ),
            ),
        ]
        if exhausted_connectors:
            filters.append(IngestionJobORM.connector_code.notin_(exhausted_connectors))

        stmt = (
            select(IngestionJobORM)
            .where(*filters)
            .order_by(IngestionJobORM.created_at.asc(), IngestionJobORM.id.asc())
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        row = self.db.execute(stmt).scalar_one_or_none()
        if row is None:
            return None

        row.state = IngestionJobState.RUNNING.value
        row.claimed_by_worker_id = worker_id
        row.lease_expires_at = ts + timedelta(seconds=lease_seconds)
        row.heartbeat_at = ts
        row.attempt_count = row.attempt_count + 1
        if row.started_at is None:
            row.started_at = ts
        row.updated_at = ts
        self.db.flush()
        dto = _job_orm_to_dto(row)
        self._maybe_commit()
        return dto

    def heartbeat(
        self,
        *,
        tenant_id: str,
        job_id: str,
        worker_id: str,
        lease_seconds: int = 30,
        now: Optional[datetime] = None,
        expected_attempt_count: Optional[int] = None,
        raise_on_stale: bool = False,
    ) -> Optional[IngestionJobDTO]:
        org_uuid = self._bind_rls(tenant_id)
        ts = self._db_now(now)
        row = self.db.execute(
            select(IngestionJobORM)
            .where(
                IngestionJobORM.organization_id == org_uuid,
                IngestionJobORM.id == UUID(job_id),
            )
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            return None
        try:
            self._validate_worker_lease(
                row,
                expected_worker_id=worker_id,
                expected_attempt_count=expected_attempt_count,
                require_active_lease=True,
                ts=ts,
            )
        except StaleWorkerLeaseError:
            if raise_on_stale or expected_attempt_count is not None:
                raise
            return None
        row.heartbeat_at = ts
        row.lease_expires_at = ts + timedelta(seconds=lease_seconds)
        row.updated_at = ts
        self.db.flush()
        dto = _job_orm_to_dto(row)
        self._maybe_commit()
        return dto

    def recover_abandoned_jobs(
        self,
        *,
        now: Optional[datetime] = None,
        tenant_id: Optional[str] = None,
    ) -> list[IngestionJobDTO]:
        """Reclaim jobs whose worker lease has expired using `FOR UPDATE SKIP LOCKED`."""
        org_uuid = self._bind_rls(tenant_id)
        ts = now or _now_dt()
        stmt = (
            select(IngestionJobORM)
            .where(
                IngestionJobORM.organization_id == org_uuid,
                IngestionJobORM.state.in_(_ACTIVE_STATE_VALUES),
                IngestionJobORM.lease_expires_at.is_not(None),
                IngestionJobORM.lease_expires_at <= ts,
            )
            .with_for_update(skip_locked=True)
        )
        expired_rows = self.db.execute(stmt).scalars().all()
        recovered: list[IngestionJobDTO] = []
        for row in expired_rows:
            prev_worker = row.claimed_by_worker_id
            # Mark any open RUNNING attempt as ABANDONED_LEASE_EXPIRED
            open_attempts = self.db.execute(
                select(IngestionJobAttemptORM).where(
                    IngestionJobAttemptORM.organization_id == org_uuid,
                    IngestionJobAttemptORM.job_id == row.id,
                    IngestionJobAttemptORM.outcome == "RUNNING",
                )
            ).scalars().all()
            for att in open_attempts:
                att.outcome = "ABANDONED_LEASE_EXPIRED"
                att.finished_at = ts
                att.error_code = "WORKER_LEASE_EXPIRED"
                att.error_message = f"Worker '{prev_worker}' lease expired before completion."

            if row.attempt_count <= row.max_retries:
                row.state = IngestionJobState.RETRY_PENDING.value
                row.next_retry_at = ts
            else:
                row.state = IngestionJobState.FAILED.value
                row.completed_at = ts
                self.db.add(
                    IngestionDeadLetterORM(
                        id=uuid4(),
                        organization_id=org_uuid,
                        job_id=row.id,
                        connector_code=row.connector_code,
                        entity_type=row.entity_type,
                        failure_classification="MAX_RETRIES_EXCEEDED",
                        error_code="WORKER_LEASE_EXPIRED",
                        error_message=f"Worker '{prev_worker}' lease expired and max retries exhausted.",
                        attempt_count=row.attempt_count,
                        retry_eligible=True,
                        resolution_state="OPEN",
                        replay_history_json=[],
                        created_at=ts,
                        updated_at=ts,
                    )
                )

            row.claimed_by_worker_id = None
            row.lease_expires_at = None
            row.last_error_code = "WORKER_LEASE_EXPIRED"
            row.last_error_message = f"Worker '{prev_worker}' lease expired; recovered."
            row.updated_at = ts
            recovered.append(_job_orm_to_dto(row))

        if recovered:
            self.db.flush()
            self._maybe_commit()
        return recovered

    def _assert_fenced_job_lock(
        self,
        *,
        org_uuid: UUID,
        job_id: str,
        expected_worker_id: Optional[str],
        expected_attempt_count: Optional[int],
        require_active_lease: bool,
        now: Optional[datetime] = None,
    ) -> None:
        """Acquire FOR UPDATE on parent ingestion_jobs row and validate worker lease fencing."""
        if expected_worker_id is None and expected_attempt_count is None and not require_active_lease:
            return
        row = self.db.execute(
            select(IngestionJobORM)
            .where(IngestionJobORM.organization_id == org_uuid, IngestionJobORM.id == UUID(job_id))
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise KeyError(f"Job '{job_id}' not found for organization '{org_uuid}'.")
        ts = self._db_now(now)
        self._validate_worker_lease(
            row,
            expected_worker_id=expected_worker_id,
            expected_attempt_count=expected_attempt_count,
            require_active_lease=require_active_lease,
            ts=ts,
        )

    def assert_active_lease(
        self,
        *,
        tenant_id: str,
        job_id: str,
        expected_worker_id: str,
        expected_attempt_count: int,
        now: Optional[datetime] = None,
    ) -> None:
        """Public fenced lease guard: locks parent ingestion_jobs row FOR UPDATE and validates
        active worker ownership, attempt_count, active state, and DB-time lease expiry (Task 23B).
        """
        org_uuid = self._bind_rls(tenant_id)
        self._assert_fenced_job_lock(
            org_uuid=org_uuid,
            job_id=job_id,
            expected_worker_id=expected_worker_id,
            expected_attempt_count=expected_attempt_count,
            require_active_lease=True,
            now=now,
        )

    # ── Attempts ─────────────────────────────────────────────────────────────

    def save_attempt(
        self,
        attempt: JobAttemptDTO,
        *,
        expected_worker_id: Optional[str] = None,
        expected_attempt_count: Optional[int] = None,
        require_active_lease: bool = False,
        now: Optional[datetime] = None,
    ) -> None:
        org_uuid = self._bind_rls(attempt.tenant_id)
        self._assert_fenced_job_lock(
            org_uuid=org_uuid,
            job_id=attempt.job_id,
            expected_worker_id=expected_worker_id,
            expected_attempt_count=expected_attempt_count,
            require_active_lease=require_active_lease,
            now=now,
        )
        att_uuid = UUID(attempt.attempt_id)
        existing = self.db.execute(
            select(IngestionJobAttemptORM).where(
                IngestionJobAttemptORM.organization_id == org_uuid,
                IngestionJobAttemptORM.id == att_uuid,
            )
        ).scalar_one_or_none()
        if existing is None:
            row = IngestionJobAttemptORM(
                id=att_uuid,
                organization_id=org_uuid,
                job_id=UUID(attempt.job_id),
                attempt_number=attempt.attempt_number,
                worker_id=attempt.worker_id,
                lease_acquired_at=_parse_iso(attempt.started_at_utc) or _now_dt(),
                started_at=_parse_iso(attempt.started_at_utc) or _now_dt(),
                finished_at=_parse_iso(attempt.finished_at_utc),
                outcome=attempt.outcome,
                cursor_before=attempt.cursor_before,
                cursor_after=attempt.cursor_after,
                error_code=attempt.error_code,
                error_message=redact_sensitive_text(attempt.error_message),
            )
            self.db.add(row)
        else:
            existing.finished_at = _parse_iso(attempt.finished_at_utc)
            existing.outcome = attempt.outcome
            existing.cursor_before = attempt.cursor_before
            existing.cursor_after = attempt.cursor_after
            existing.error_code = attempt.error_code
            existing.error_message = redact_sensitive_text(attempt.error_message)
        self.db.flush()
        self._maybe_commit()

    def list_attempts(self, *, tenant_id: str, job_id: str) -> list[JobAttemptDTO]:
        org_uuid = self._bind_rls(tenant_id)
        rows = self.db.execute(
            select(IngestionJobAttemptORM)
            .where(
                IngestionJobAttemptORM.organization_id == org_uuid,
                IngestionJobAttemptORM.job_id == UUID(job_id),
            )
            .order_by(IngestionJobAttemptORM.attempt_number.asc())
        ).scalars().all()
        return [_attempt_orm_to_dto(r) for r in rows]

    # ── Checkpoints (reuses existing `source_sync_checkpoints` & `source_systems`) ──

    def get_checkpoint(
        self, *, tenant_id: str, connector_code: str, entity_type: str
    ) -> Optional[IngestionCheckpointDTO]:
        org_uuid = self._bind_rls(tenant_id)
        src_sys_id = self._resolve_source_system_id(org_uuid, connector_code)
        if src_sys_id is None:
            return None
        row = self.db.execute(
            select(SourceSyncCheckpoint).where(
                SourceSyncCheckpoint.organization_id == org_uuid,
                SourceSyncCheckpoint.source_system_id == src_sys_id,
                SourceSyncCheckpoint.source_entity_type == entity_type.strip().upper(),
            )
        ).scalar_one_or_none()
        if row is None:
            return None
        return IngestionCheckpointDTO(
            tenant_id=str(row.organization_id),
            connector_code=connector_code.strip().upper(),
            entity_type=row.source_entity_type,
            last_cursor_token=row.last_cursor_token,
            last_watermark_utc=_to_iso(row.last_watermark_ts),
            last_job_id=str(row.last_batch_id) if row.last_batch_id else None,
            last_successful_retrieval_utc=_to_iso(row.last_successful_sync_at),
            consecutive_failures=row.consecutive_failures,
            updated_at_utc=_to_iso(row.updated_at) or "",
        )

    def upsert_checkpoint(self, cp: IngestionCheckpointDTO) -> None:
        org_uuid = self._bind_rls(cp.tenant_id)
        src_sys_id = self._resolve_source_system_id(org_uuid, cp.connector_code)
        if src_sys_id is None:
            raise ValueError(
                f"Cannot persist checkpoint: no registered source_systems row for "
                f"(organization_id={org_uuid}, system_code={cp.connector_code.strip().upper()})."
            )
        now = _parse_iso(cp.updated_at_utc) or _now_dt()
        stmt = (
            pg_insert(SourceSyncCheckpoint)
            .values(
                id=uuid4(),
                organization_id=org_uuid,
                source_system_id=src_sys_id,
                source_entity_type=cp.entity_type.strip().upper(),
                last_watermark_ts=_parse_iso(cp.last_watermark_utc),
                last_cursor_token=cp.last_cursor_token,
                last_successful_sync_at=_parse_iso(cp.last_successful_retrieval_utc),
                consecutive_failures=cp.consecutive_failures,
                updated_at=now,
            )
            .on_conflict_do_update(
                constraint="uq_sync_checkpoints_org_src_entity",
                set_={
                    "last_watermark_ts": _parse_iso(cp.last_watermark_utc),
                    "last_cursor_token": cp.last_cursor_token,
                    "last_successful_sync_at": _parse_iso(cp.last_successful_retrieval_utc),
                    "consecutive_failures": cp.consecutive_failures,
                    "updated_at": now,
                },
            )
        )
        self.db.execute(stmt)
        self.db.flush()
        self._maybe_commit()

    def list_checkpoints(self, *, tenant_id: str) -> list[IngestionCheckpointDTO]:
        org_uuid = self._bind_rls(tenant_id)
        rows = self.db.execute(
            select(SourceSyncCheckpoint, SourceSystem.system_code)
            .join(
                SourceSystem,
                and_(
                    SourceSyncCheckpoint.organization_id == SourceSystem.organization_id,
                    SourceSyncCheckpoint.source_system_id == SourceSystem.id,
                ),
            )
            .where(SourceSyncCheckpoint.organization_id == org_uuid)
            .order_by(SourceSyncCheckpoint.updated_at.desc())
        ).all()
        return [
            IngestionCheckpointDTO(
                tenant_id=str(cp.organization_id),
                connector_code=str(sys_code).upper(),
                entity_type=cp.source_entity_type,
                last_cursor_token=cp.last_cursor_token,
                last_watermark_utc=_to_iso(cp.last_watermark_ts),
                last_job_id=str(cp.last_batch_id) if cp.last_batch_id else None,
                last_successful_retrieval_utc=_to_iso(cp.last_successful_sync_at),
                consecutive_failures=cp.consecutive_failures,
                updated_at_utc=_to_iso(cp.updated_at) or "",
            )
            for cp, sys_code in rows
        ]

    # ── Durable Idempotency Receipts ─────────────────────────────────────────

    def check_and_record_idempotency(
        self,
        *,
        tenant_id: str,
        source_system: str,
        entity_type: str,
        source_record_id: str,
        source_record_version: str,
        source_updated_at_utc: Optional[str],
        original_payload_sha256: str,
        normalizer_version: str,
        pipeline_version: str,
        canonical_id: Optional[str],
        source_event_id: Optional[str] = None,
    ) -> tuple[str, IdempotencyReceiptDTO]:
        """Database-enforced idempotency check with version & out-of-order detection."""
        org_uuid = self._bind_rls(tenant_id)
        now = _now_dt()
        idem_key = compute_durable_idempotency_key(
            tenant_id=tenant_id,
            source_system=source_system,
            entity_type=entity_type,
            source_record_id=source_record_id,
            source_record_version=source_record_version,
            original_payload_sha256=original_payload_sha256,
            normalizer_version=normalizer_version,
            pipeline_version=pipeline_version,
        )

        # Fast path: exact duplicate check
        existing = self.db.execute(
            select(IngestionIdempotencyReceiptORM).where(
                IngestionIdempotencyReceiptORM.organization_id == org_uuid,
                IngestionIdempotencyReceiptORM.idempotency_key == idem_key,
            )
        ).scalar_one_or_none()
        if existing is not None:
            existing.last_seen_at = now
            self.db.flush()
            dto = _receipt_orm_to_dto(existing)
            self._maybe_commit()
            return "DUPLICATE", dto

        # Prior applied versions for same source record
        prior_rows = self.db.execute(
            select(IngestionIdempotencyReceiptORM).where(
                IngestionIdempotencyReceiptORM.organization_id == org_uuid,
                IngestionIdempotencyReceiptORM.source_system == source_system,
                IngestionIdempotencyReceiptORM.entity_type == entity_type,
                IngestionIdempotencyReceiptORM.source_record_id == source_record_id,
                IngestionIdempotencyReceiptORM.status == "APPLIED",
            )
        ).scalars().all()

        incoming_ts = _parse_iso(source_updated_at_utc)
        classification = "VERSION_UPDATED" if prior_rows else "NEW"
        status = "APPLIED"
        if incoming_ts is not None and prior_rows:
            prior_timestamps = [p.source_updated_at for p in prior_rows if p.source_updated_at is not None]
            if prior_timestamps and incoming_ts < max(prior_timestamps):
                classification = "OUT_OF_ORDER"
                status = "OUT_OF_ORDER_IGNORED"

        src_sys_id = self._resolve_source_system_id(org_uuid, source_system)
        receipt_id = uuid4()
        ins = (
            pg_insert(IngestionIdempotencyReceiptORM)
            .values(
                id=receipt_id,
                organization_id=org_uuid,
                source_system_id=src_sys_id,
                source_system=source_system,
                source_event_id=source_event_id,
                entity_type=entity_type,
                source_record_id=source_record_id,
                source_record_version=source_record_version,
                source_updated_at=incoming_ts,
                original_payload_sha256=original_payload_sha256,
                normalizer_version=normalizer_version,
                pipeline_version=pipeline_version,
                idempotency_key=idem_key,
                canonical_id=canonical_id,
                status=status,
                first_seen_at=now,
                last_seen_at=now,
            )
            .on_conflict_do_nothing(constraint="uq_ing_idemp_org_key")
            .returning(IngestionIdempotencyReceiptORM.id)
        )
        inserted_id = self.db.execute(ins).scalar_one_or_none()
        if inserted_id is None:
            # Concurrent worker won the race for the exact same (organization_id, idempotency_key)
            winner = self.db.execute(
                select(IngestionIdempotencyReceiptORM).where(
                    IngestionIdempotencyReceiptORM.organization_id == org_uuid,
                    IngestionIdempotencyReceiptORM.idempotency_key == idem_key,
                )
            ).scalar_one()
            dto = _receipt_orm_to_dto(winner)
            self._maybe_commit()
            return "DUPLICATE", dto

        saved = self.db.execute(
            select(IngestionIdempotencyReceiptORM).where(
                IngestionIdempotencyReceiptORM.organization_id == org_uuid,
                IngestionIdempotencyReceiptORM.id == inserted_id,
            )
        ).scalar_one()
        dto = _receipt_orm_to_dto(saved)
        self._maybe_commit()
        return classification, dto

    # ── Dead Letters & Auditable Replay ──────────────────────────────────────

    def append_dead_letter(
        self,
        rec: DeadLetterRecordDTO,
        *,
        expected_worker_id: Optional[str] = None,
        expected_attempt_count: Optional[int] = None,
        require_active_lease: bool = False,
        now: Optional[datetime] = None,
    ) -> None:
        org_uuid = self._bind_rls(rec.tenant_id)
        self._assert_fenced_job_lock(
            org_uuid=org_uuid,
            job_id=rec.job_id,
            expected_worker_id=expected_worker_id,
            expected_attempt_count=expected_attempt_count,
            require_active_lease=require_active_lease,
            now=now,
        )
        ts_now = _parse_iso(rec.created_at_utc) or _now_dt()
        row = IngestionDeadLetterORM(
            id=UUID(rec.dead_letter_id),
            organization_id=org_uuid,
            job_id=UUID(rec.job_id),
            connector_code=rec.connector_code.strip().upper(),
            entity_type=rec.entity_type.strip().upper(),
            source_record_id=rec.source_record_id,
            failure_classification="PERMANENT_FAILURE",
            error_code=rec.error_code,
            error_message=redact_sensitive_text(rec.error_message) or "",
            attempt_count=rec.attempt_count,
            original_payload_sha256=rec.original_payload_sha256,
            retry_eligible=True,
            resolution_state="OPEN",
            replay_history_json=[],
            created_at=ts_now,
            updated_at=ts_now,
        )
        self.db.add(row)
        self.db.flush()
        self._maybe_commit()

    def list_dead_letters(
        self, *, tenant_id: str, job_id: Optional[str] = None
    ) -> list[DeadLetterRecordDTO]:
        org_uuid = self._bind_rls(tenant_id)
        stmt = select(IngestionDeadLetterORM).where(IngestionDeadLetterORM.organization_id == org_uuid)
        if job_id:
            stmt = stmt.where(IngestionDeadLetterORM.job_id == UUID(job_id))
        stmt = stmt.order_by(IngestionDeadLetterORM.created_at.desc())
        rows = self.db.execute(stmt).scalars().all()
        return [_dlq_orm_to_dto(r) for r in rows]

    def replay_dead_letter(
        self,
        *,
        tenant_id: str,
        dead_letter_id: str,
        actor_name: str,
        reason: str = "Authorized operator replay",
    ) -> DeadLetterRecordDTO:
        """Mark dead-letter as REPLAYED with append-only audit trail and replay history."""
        org_uuid = self._bind_rls(tenant_id)
        now = _now_dt()
        row = self.db.execute(
            select(IngestionDeadLetterORM)
            .where(
                IngestionDeadLetterORM.organization_id == org_uuid,
                IngestionDeadLetterORM.id == UUID(dead_letter_id),
            )
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise KeyError(f"Dead-letter '{dead_letter_id}' not found for tenant '{tenant_id}'.")

        history = list(row.replay_history_json or [])
        history.append(
            {
                "replayed_at_utc": _to_iso(now),
                "actor_name": actor_name,
                "reason": redact_sensitive_text(reason) or "",
                "previous_state": row.resolution_state,
            }
        )
        row.resolution_state = "REPLAYED"
        row.replayed_at = now
        row.replay_history_json = history
        row.updated_at = now

        # Append immutable audit log
        self.db.add(
            SourceRetrievalAuditORM(
                id=uuid4(),
                organization_id=org_uuid,
                job_id=row.job_id,
                connector_code=row.connector_code,
                entity_type=row.entity_type,
                action="DEAD_LETTER_REPLAYED",
                actor_name=actor_name,
                outcome="SUCCESS",
                details=redact_sensitive_text(
                    f"Replayed dead-letter {dead_letter_id} (source_record_id={row.source_record_id}): {reason}"
                )
                or "",
                created_at=now,
            )
        )
        self.db.flush()
        dto = _dlq_orm_to_dto(row)
        self._maybe_commit()
        return dto

    # ── Append-Only Source Retrieval Audit ───────────────────────────────────

    def append_audit(
        self,
        event: SourceRetrievalAuditDTO,
        *,
        expected_worker_id: Optional[str] = None,
        expected_attempt_count: Optional[int] = None,
        require_active_lease: bool = False,
        now: Optional[datetime] = None,
    ) -> None:
        org_uuid = self._bind_rls(event.tenant_id)
        self._assert_fenced_job_lock(
            org_uuid=org_uuid,
            job_id=event.job_id,
            expected_worker_id=expected_worker_id,
            expected_attempt_count=expected_attempt_count,
            require_active_lease=require_active_lease,
            now=now,
        )
        src_sys_id = self._resolve_source_system_id(org_uuid, event.connector_code)
        try:
            audit_uuid = UUID(event.audit_id)
        except ValueError:
            audit_uuid = uuid4()
        row = SourceRetrievalAuditORM(
            id=audit_uuid,
            organization_id=org_uuid,
            source_system_id=src_sys_id,
            job_id=UUID(event.job_id),
            connector_code=event.connector_code.strip().upper(),
            entity_type=event.entity_type.strip().upper(),
            action=event.action,
            actor_name=event.actor_name,
            outcome=event.outcome,
            details=redact_sensitive_text(event.details) or "",
            created_at=_parse_iso(event.created_at_utc) or _now_dt(),
        )
        self.db.add(row)
        self.db.flush()
        self._maybe_commit()

    def list_audits(
        self, *, tenant_id: str, job_id: Optional[str] = None
    ) -> list[SourceRetrievalAuditDTO]:
        org_uuid = self._bind_rls(tenant_id)
        stmt = select(SourceRetrievalAuditORM).where(SourceRetrievalAuditORM.organization_id == org_uuid)
        if job_id:
            stmt = stmt.where(SourceRetrievalAuditORM.job_id == UUID(job_id))
        stmt = stmt.order_by(SourceRetrievalAuditORM.created_at.desc())
        rows = self.db.execute(stmt).scalars().all()
        return [_audit_orm_to_dto(r) for r in rows]
