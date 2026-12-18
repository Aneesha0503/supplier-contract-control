"""Durable PostgreSQL-Backed Ingestion Worker & Fixture Sync Orchestrator (Task 2C.2).

Key guarantees:
- Safe concurrent claiming via PostgreSQL `SELECT ... FOR UPDATE SKIP LOCKED` scoped to tenant RLS.
- Crash / worker lease recovery via `processing_status = 'PROCESSING'` + lease expiry on `next_retry_at`
  (zero unapproved schema columns).
- Bounded retries (`MAX_RETRIES = 5`) with exponential backoff; dead-letters into `quarantined_records`
  with `MAX_RETRIES_EXCEEDED` once retry budget is exhausted.
- Atomic canonical persistence + `PROCESSED` status + `source_sync_checkpoints` advancement in the same
  transaction. Checkpoints NEVER advance for quarantined or failed events.
- Never mutates immutable `ingestion_events` fields (`raw_payload`, `payload_sha256`, `external_event_id`,
  `envelope_schema_version`, `trace_id`, etc.).
- No Redis, Celery, or external message brokers.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.core.database import set_rls_org_context
from app.core.schemas import ApiException
from app.core.security import CurrentUser
from app.models.canonical import (
    IngestionBatch,
    IngestionEvent,
    QuarantinedRecord,
    SourceSyncCheckpoint,
    SourceSystem,
)
from app.modules.integrations.identity import QuarantineRequiredError
from app.modules.integrations.intake import ingest_event_envelope
from app.modules.integrations.mock_fixture_adapter import MockFixtureSourceAdapter
from app.modules.integrations.normalizer import (
    NormalizedPersistenceResult,
    normalize_and_persist_event,
)

logger = logging.getLogger("scc.integrations.worker")

MAX_RETRIES: int = 5
BASE_BACKOFF_SECONDS: int = 5
MAX_BACKOFF_SECONDS: int = 300
DEFAULT_LEASE_SECONDS: int = 60


@dataclass
class ProcessedEventOutcome:
    event_id: UUID
    external_event_id: str
    status: str  # "PROCESSED" | "QUARANTINED" | "FAILED" | "DEAD_LETTERED"
    canonical_entity_type: Optional[str] = None
    canonical_entity_id: Optional[UUID] = None
    error_code: Optional[str] = None
    quarantined_record_id: Optional[UUID] = None
    processing_outcome: Optional[str] = None


@dataclass
class WorkerRunSummary:
    claimed_count: int = 0
    processed_count: int = 0
    quarantined_count: int = 0
    failed_count: int = 0
    dead_lettered_count: int = 0
    outcomes: list[ProcessedEventOutcome] = field(default_factory=list)


def compute_backoff_seconds(retry_count: int) -> int:
    """Bounded exponential backoff: 5s, 10s, 20s, 40s, ... capped at MAX_BACKOFF_SECONDS."""
    exponent = max(retry_count - 1, 0)
    return min(BASE_BACKOFF_SECONDS * (2**exponent), MAX_BACKOFF_SECONDS)


def _advance_checkpoint_on_success(
    db: Session,
    *,
    organization_id: UUID,
    source_system: SourceSystem,
    event: IngestionEvent,
    now: datetime,
) -> None:
    """Advance `source_sync_checkpoints` ONLY after canonical persistence succeeds."""
    cp = db.execute(
        select(SourceSyncCheckpoint).where(
            SourceSyncCheckpoint.organization_id == organization_id,
            SourceSyncCheckpoint.source_system_id == source_system.id,
            SourceSyncCheckpoint.source_entity_type == event.source_entity_type,
        )
    ).scalar_one_or_none()

    candidate_wm = event.source_occurred_at or now
    if cp is None:
        cp = SourceSyncCheckpoint(
            organization_id=organization_id,
            source_system_id=source_system.id,
            source_entity_type=event.source_entity_type,
            last_watermark_ts=candidate_wm,
            last_cursor_token=event.external_event_id,
            last_batch_id=event.batch_id,
            last_successful_sync_at=now,
            consecutive_failures=0,
            updated_at=now,
        )
        db.add(cp)
    else:
        if cp.last_watermark_ts is None or candidate_wm > cp.last_watermark_ts:
            cp.last_watermark_ts = candidate_wm
        cp.last_cursor_token = event.external_event_id
        if event.batch_id is not None:
            cp.last_batch_id = event.batch_id
        cp.last_successful_sync_at = now
        cp.consecutive_failures = 0
        cp.updated_at = now

    source_system.last_sync_at = now
    source_system.last_error_code = None
    source_system.updated_at = now


def _record_failure_without_advancing_checkpoint(
    db: Session,
    *,
    organization_id: UUID,
    source_system: SourceSystem,
    event: IngestionEvent,
    error_code: str,
    now: datetime,
) -> None:
    """Increment failure counter & source error code without ever moving checkpoint watermarks."""
    cp = db.execute(
        select(SourceSyncCheckpoint).where(
            SourceSyncCheckpoint.organization_id == organization_id,
            SourceSyncCheckpoint.source_system_id == source_system.id,
            SourceSyncCheckpoint.source_entity_type == event.source_entity_type,
        )
    ).scalar_one_or_none()
    if cp is not None:
        cp.consecutive_failures += 1
        cp.updated_at = now

    source_system.last_error_code = error_code[:64]
    source_system.updated_at = now


def _ensure_quarantine_record(
    db: Session,
    *,
    event: IngestionEvent,
    reason_code: str,
    reason_detail: str,
    validation_errors: list[dict],
) -> QuarantinedRecord:
    """Insert an OPEN quarantine record for `event` without creating duplicate identical open tickets."""
    existing = db.execute(
        select(QuarantinedRecord).where(
            QuarantinedRecord.organization_id == event.organization_id,
            QuarantinedRecord.ingestion_event_id == event.id,
            QuarantinedRecord.quarantine_reason_code == reason_code,
            QuarantinedRecord.resolution_status == "OPEN",
        )
    ).scalar_one_or_none()
    if existing is not None:
        existing.reason_detail = reason_detail
        existing.validation_errors = validation_errors
        db.flush()
        return existing

    q = QuarantinedRecord(
        organization_id=event.organization_id,
        source_system_id=event.source_system_id,
        ingestion_event_id=event.id,
        source_entity_type=event.source_entity_type,
        external_record_id=event.external_record_id,
        quarantine_reason_code=reason_code[:64],
        reason_detail=reason_detail,
        validation_errors=validation_errors,
        raw_payload=event.raw_payload,
        resolution_status="OPEN",
    )
    db.add(q)
    db.flush()
    return q


def claim_next_events(
    db: Session,
    *,
    organization_id: UUID,
    max_events: int = 25,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
    commit: bool = True,
) -> list[IngestionEvent]:
    """Claim up to `max_events` eligible events using `FOR UPDATE SKIP LOCKED` under tenant RLS.

    Eligible states:
    1. `RECEIVED` or `FAILED` whose `next_retry_at` is NULL or <= now.
    2. `PROCESSING` whose lease (`next_retry_at`) has expired (`next_retry_at <= now`) — automatic
       crash recovery without adding unapproved schema columns.
    """
    set_rls_org_context(db, organization_id)
    now = datetime.now(timezone.utc)
    lease_until = now + timedelta(seconds=lease_seconds)

    stmt = (
        select(IngestionEvent)
        .where(
            IngestionEvent.organization_id == organization_id,
            or_(
                and_(
                    IngestionEvent.processing_status.in_(("RECEIVED", "FAILED")),
                    or_(
                        IngestionEvent.next_retry_at.is_(None),
                        IngestionEvent.next_retry_at <= now,
                    ),
                ),
                and_(
                    IngestionEvent.processing_status == "PROCESSING",
                    IngestionEvent.next_retry_at.is_not(None),
                    IngestionEvent.next_retry_at <= now,
                ),
            ),
        )
        .order_by(IngestionEvent.received_at.asc(), IngestionEvent.id.asc())
        .limit(max_events)
        .with_for_update(skip_locked=True)
    )

    events = list(db.execute(stmt).scalars().all())
    for ev in events:
        ev.processing_status = "PROCESSING"
        ev.next_retry_at = lease_until

    if commit:
        db.commit()
    else:
        db.flush()
    return events


def process_claimed_event(
    db: Session,
    *,
    organization_id: UUID,
    event_id: UUID,
    inject_transient_error: Optional[str] = None,
) -> ProcessedEventOutcome:
    """Process one claimed `IngestionEvent` atomically with savepoint rollback on failure."""
    set_rls_org_context(db, organization_id)
    event = db.execute(
        select(IngestionEvent).where(
            IngestionEvent.organization_id == organization_id,
            IngestionEvent.id == event_id,
        )
    ).scalar_one_or_none()
    if event is None:
        raise ApiException(
            status_code=404,
            code="INGESTION_EVENT_NOT_FOUND",
            message=f"Ingestion event '{event_id}' not found in organization.",
        )

    source_system = db.execute(
        select(SourceSystem).where(
            SourceSystem.organization_id == organization_id,
            SourceSystem.id == event.source_system_id,
        )
    ).scalar_one()

    now = datetime.now(timezone.utc)

    try:
        with db.begin_nested():
            if inject_transient_error:
                raise RuntimeError(inject_transient_error)
            result: NormalizedPersistenceResult = normalize_and_persist_event(
                db, event=event, source_system=source_system
            )
            event.processing_status = "PROCESSED"
            event.processing_outcome = result.action
            event.processed_at = now
            event.next_retry_at = None
            event.error_code = None
            event.error_message = None
            if result.action != "STALE_UPDATE_IGNORED":
                _advance_checkpoint_on_success(
                    db,
                    organization_id=organization_id,
                    source_system=source_system,
                    event=event,
                    now=now,
                )
        db.commit()
        logger.info(
            "integration.worker.processed",
            extra={
                "trace_id": event.trace_id,
                "organization_id": str(organization_id),
                "event_id": str(event.id),
                "canonical_entity_type": result.canonical_entity_type,
                "canonical_entity_id": str(result.canonical_entity_id),
                "action": result.action,
            },
        )
        return ProcessedEventOutcome(
            event_id=event.id,
            external_event_id=event.external_event_id,
            status="PROCESSED",
            canonical_entity_type=result.canonical_entity_type,
            canonical_entity_id=result.canonical_entity_id,
            processing_outcome=result.action,
        )

    except QuarantineRequiredError as qerr:
        # Nested savepoint was automatically rolled back; persist quarantine & status cleanly
        q_rec = _ensure_quarantine_record(
            db,
            event=event,
            reason_code=qerr.reason_code,
            reason_detail=qerr.detail,
            validation_errors=qerr.validation_errors,
        )
        event.processing_status = "QUARANTINED"
        event.processing_outcome = "QUARANTINED"
        event.error_code = qerr.reason_code[:64]
        event.error_message = qerr.detail[:1000]
        event.next_retry_at = None
        # IMPORTANT: Do NOT advance source_sync_checkpoints for quarantined records!
        db.commit()
        logger.warning(
            "integration.worker.quarantined",
            extra={
                "trace_id": event.trace_id,
                "organization_id": str(organization_id),
                "event_id": str(event.id),
                "reason_code": qerr.reason_code,
                "quarantined_record_id": str(q_rec.id),
            },
        )
        return ProcessedEventOutcome(
            event_id=event.id,
            external_event_id=event.external_event_id,
            status="QUARANTINED",
            error_code=qerr.reason_code,
            quarantined_record_id=q_rec.id,
        )

    except Exception as exc:
        # Transient or unexpected error -> bounded retry with exponential backoff or dead-letter
        event.retry_count += 1
        err_msg = str(exc)[:1000]

        if event.retry_count >= MAX_RETRIES:
            err_code = "MAX_RETRIES_EXCEEDED"
            q_rec = _ensure_quarantine_record(
                db,
                event=event,
                reason_code=err_code,
                reason_detail=(
                    f"Event exceeded maximum retry budget ({MAX_RETRIES}). Last error: {err_msg}"
                ),
                validation_errors=[
                    {"code": err_code, "retryCount": event.retry_count, "lastError": err_msg}
                ],
            )
            event.processing_status = "QUARANTINED"
            event.next_retry_at = None
            event.error_code = err_code
            event.error_message = err_msg
            _record_failure_without_advancing_checkpoint(
                db,
                organization_id=organization_id,
                source_system=source_system,
                event=event,
                error_code=err_code,
                now=now,
            )
            db.commit()
            logger.error(
                "integration.worker.dead_lettered",
                extra={
                    "trace_id": event.trace_id,
                    "organization_id": str(organization_id),
                    "event_id": str(event.id),
                    "retry_count": event.retry_count,
                },
            )
            return ProcessedEventOutcome(
                event_id=event.id,
                external_event_id=event.external_event_id,
                status="DEAD_LETTERED",
                error_code=err_code,
                quarantined_record_id=q_rec.id,
            )

        err_code = "TRANSIENT_PROCESSING_ERROR"
        backoff_sec = compute_backoff_seconds(event.retry_count)
        event.processing_status = "FAILED"
        event.next_retry_at = now + timedelta(seconds=backoff_sec)
        event.error_code = err_code
        event.error_message = err_msg
        _record_failure_without_advancing_checkpoint(
            db,
            organization_id=organization_id,
            source_system=source_system,
            event=event,
            error_code=err_code,
            now=now,
        )
        db.commit()
        logger.warning(
            "integration.worker.retry_scheduled",
            extra={
                "trace_id": event.trace_id,
                "organization_id": str(organization_id),
                "event_id": str(event.id),
                "retry_count": event.retry_count,
                "backoff_seconds": backoff_sec,
            },
        )
        return ProcessedEventOutcome(
            event_id=event.id,
            external_event_id=event.external_event_id,
            status="FAILED",
            error_code=err_code,
        )


def process_tenant_queue(
    db: Session,
    *,
    organization_id: UUID,
    max_events: int = 25,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
) -> WorkerRunSummary:
    """Claim and process a bounded batch of pending/retryable events for a single tenant."""
    claimed = claim_next_events(
        db,
        organization_id=organization_id,
        max_events=max_events,
        lease_seconds=lease_seconds,
        commit=True,
    )
    summary = WorkerRunSummary(claimed_count=len(claimed))
    for ev in claimed:
        outcome = process_claimed_event(db, organization_id=organization_id, event_id=ev.id)
        summary.outcomes.append(outcome)
        if outcome.status == "PROCESSED":
            summary.processed_count += 1
        elif outcome.status == "QUARANTINED":
            summary.quarantined_count += 1
        elif outcome.status == "DEAD_LETTERED":
            summary.dead_lettered_count += 1
            summary.quarantined_count += 1
        else:
            summary.failed_count += 1
    return summary


def retry_single_event(
    db: Session,
    *,
    organization_id: UUID,
    event_id: UUID,
) -> ProcessedEventOutcome:
    """Explicitly re-run a FAILED or RECEIVED event immediately without mutating immutable columns."""
    set_rls_org_context(db, organization_id)
    event = db.execute(
        select(IngestionEvent).where(
            IngestionEvent.organization_id == organization_id,
            IngestionEvent.id == event_id,
        )
    ).scalar_one_or_none()
    if event is None:
        raise ApiException(
            status_code=404,
            code="INGESTION_EVENT_NOT_FOUND",
            message=f"Ingestion event '{event_id}' not found.",
        )
    if event.processing_status == "PROCESSED":
        raise ApiException(
            status_code=409,
            code="EVENT_ALREADY_PROCESSED",
            message=f"Ingestion event '{event.external_event_id}' is already PROCESSED.",
        )

    now = datetime.now(timezone.utc)
    event.processing_status = "PROCESSING"
    event.next_retry_at = now + timedelta(seconds=DEFAULT_LEASE_SECONDS)
    db.commit()
    return process_claimed_event(db, organization_id=organization_id, event_id=event_id)


def run_fixture_sync(
    db: Session,
    *,
    organization_id: UUID,
    source_system_id: UUID,
    scenario: str = "full_happy_path",
    actor: Optional[CurrentUser] = None,
    process_immediately: bool = True,
    max_events: int = 50,
) -> dict:
    """Pull deterministic fixture envelopes via `MockFixtureSourceAdapter` through the intake & worker pipeline."""
    set_rls_org_context(db, organization_id)
    source_sys = db.execute(
        select(SourceSystem).where(
            SourceSystem.organization_id == organization_id,
            SourceSystem.id == source_system_id,
        )
    ).scalar_one_or_none()
    if source_sys is None:
        raise ApiException(
            status_code=404,
            code="SOURCE_SYSTEM_NOT_FOUND",
            message=f"Source system '{source_system_id}' was not found in your organization.",
        )

    adapter = MockFixtureSourceAdapter()
    fetch_result = adapter.fetch_events(
        organization_id=organization_id,
        source_system_id=source_sys.id,
        scenario_or_entity=scenario,
        limit=max_events,
    )

    now = datetime.now(timezone.utc)
    batch = IngestionBatch(
        organization_id=organization_id,
        source_system_id=source_sys.id,
        batch_code=f"BATCH-{source_sys.system_code[:12]}-{uuid4().hex[:8].upper()}",
        ingestion_mode="SCHEDULED_POLL",
        entity_scope=scenario[:64],
        status="RUNNING",
        started_at=now,
        initiated_by_id=actor.id if actor and not actor.is_cross_tenant_admin else None,
    )
    db.add(batch)
    db.flush()
    batch_id = batch.id
    batch_code = batch.batch_code
    db.commit()
    set_rls_org_context(db, organization_id)

    accepted_ids: list[UUID] = []
    received = 0
    duplicates = 0
    conflicts = 0

    for env in fetch_result.events:
        try:
            intake_res = ingest_event_envelope(
                db,
                organization_id=organization_id,
                envelope=env,
                actor=actor,
                batch_id=batch_id,
                commit=True,
            )
            set_rls_org_context(db, organization_id)
            received += 1
            if intake_res.outcome == "DUPLICATE":
                duplicates += 1
            else:
                accepted_ids.append(intake_res.event.id)
        except ApiException as exc:
            set_rls_org_context(db, organization_id)
            if exc.code == "SOURCE_EVENT_CONFLICT":
                received += 1
                conflicts += 1
            else:
                raise

    applied = 0
    quarantined = conflicts
    failed = 0
    outcomes: list[dict] = []

    if process_immediately and accepted_ids:
        for ev_id in accepted_ids:
            # Mark lease before processing each event accepted in this batch
            set_rls_org_context(db, organization_id)
            ev = db.execute(
                select(IngestionEvent).where(
                    IngestionEvent.organization_id == organization_id,
                    IngestionEvent.id == ev_id,
                )
            ).scalar_one()
            ev.processing_status = "PROCESSING"
            ev.next_retry_at = datetime.now(timezone.utc) + timedelta(seconds=DEFAULT_LEASE_SECONDS)
            db.commit()

            outcome = process_claimed_event(db, organization_id=organization_id, event_id=ev_id)
            outcomes.append(
                {
                    "eventId": str(outcome.event_id),
                    "externalEventId": outcome.external_event_id,
                    "status": outcome.status,
                    "canonicalEntityType": outcome.canonical_entity_type,
                    "canonicalEntityId": str(outcome.canonical_entity_id)
                    if outcome.canonical_entity_id
                    else None,
                    "errorCode": outcome.error_code,
                    "quarantinedRecordId": str(outcome.quarantined_record_id)
                    if outcome.quarantined_record_id
                    else None,
                }
            )
            if outcome.status == "PROCESSED":
                applied += 1
            elif outcome.status in ("QUARANTINED", "DEAD_LETTERED"):
                quarantined += 1
            else:
                failed += 1

    set_rls_org_context(db, organization_id)
    batch = db.execute(
        select(IngestionBatch).where(
            IngestionBatch.organization_id == organization_id,
            IngestionBatch.id == batch_id,
        )
    ).scalar_one()
    batch.records_received = received
    batch.records_applied = applied
    batch.records_skipped_duplicate = duplicates
    batch.records_quarantined = quarantined
    batch.records_failed = failed
    batch.completed_at = datetime.now(timezone.utc)
    if failed > 0 and applied == 0 and duplicates == 0:
        final_status = "FAILED"
    elif quarantined > 0 or failed > 0:
        final_status = "PARTIAL_SUCCESS"
    else:
        final_status = "SUCCEEDED"
    batch.status = final_status
    db.commit()

    return {
        "batchId": str(batch_id),
        "batchCode": batch_code,
        "scenario": scenario,
        "status": final_status,
        "recordsReceived": received,
        "recordsApplied": applied,
        "recordsSkippedDuplicate": duplicates,
        "recordsQuarantined": quarantined,
        "recordsFailed": failed,
        "acceptedEventCount": len(accepted_ids),
        "outcomes": outcomes,
    }
