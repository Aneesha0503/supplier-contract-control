"""Durable Event Envelope Intake Service (Task 2C.2).

Validates versioned event envelopes, checks payload size and SHA-256 integrity, enforces
tenant-scoped source registration, persists immutable `ingestion_events` BEFORE acknowledging
durable acceptance (`202 Accepted`), handles exact duplicates idempotently (`200 OK`), and
quarantines + audits conflicting event-ID payloads (`409 SOURCE_EVENT_CONFLICT`).
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.core.database import set_rls_org_context
from app.core.schemas import ApiException
from app.core.security import CurrentUser
from app.models.canonical import IngestionEvent, QuarantinedRecord, SourceSystem
from app.modules.integrations.mock_fixture_adapter import compute_canonical_payload_hash
from app.modules.integrations.schemas import (
    MAX_EVENT_PAYLOAD_BYTES,
    SUPPORTED_ENTITY_TYPES,
    SUPPORTED_ENVELOPE_SCHEMA_VERSIONS,
    IngestionEventEnvelopeIn,
)

logger = logging.getLogger("scc.integrations.intake")


@dataclass(frozen=True)
class IntakeResult:
    outcome: str  # "ACCEPTED" | "DUPLICATE"
    http_status: int  # 202 | 200
    event: IngestionEvent


def ingest_event_envelope(
    db: Session,
    *,
    organization_id: UUID,
    envelope: IngestionEventEnvelopeIn,
    actor: Optional[CurrentUser] = None,
    batch_id: Optional[UUID] = None,
    commit: bool = True,
) -> IntakeResult:
    """Validate and durably persist an incoming event envelope under active tenant RLS."""
    # Never trust a client-supplied organization_id that conflicts with the authenticated principal
    if envelope.organization_id is not None and envelope.organization_id != organization_id:
        raise ApiException(
            status_code=403,
            code="TENANT_MISMATCH",
            message="Envelope organizationId does not match authenticated tenant scope.",
        )

    set_rls_org_context(db, organization_id)

    if envelope.envelope_schema_version not in SUPPORTED_ENVELOPE_SCHEMA_VERSIONS:
        raise ApiException(
            status_code=422,
            code="UNSUPPORTED_SCHEMA_VERSION",
            message=(
                f"Unsupported envelopeSchemaVersion '{envelope.envelope_schema_version}'. "
                f"Supported versions: {sorted(SUPPORTED_ENVELOPE_SCHEMA_VERSIONS)}."
            ),
        )

    entity_type = envelope.source_entity_type.strip().upper()
    if entity_type not in SUPPORTED_ENTITY_TYPES:
        raise ApiException(
            status_code=422,
            code="INVALID_ENVELOPE",
            message=(
                f"Unsupported sourceEntityType '{envelope.source_entity_type}'. "
                f"Allowed: {sorted(SUPPORTED_ENTITY_TYPES)}."
            ),
        )

    serialized_bytes = json.dumps(
        envelope.raw_payload, sort_keys=True, separators=(",", ":"), default=str
    ).encode("utf-8")
    if len(serialized_bytes) > MAX_EVENT_PAYLOAD_BYTES:
        raise ApiException(
            status_code=413,
            code="PAYLOAD_TOO_LARGE",
            message=f"Event payload exceeds maximum size of {MAX_EVENT_PAYLOAD_BYTES} bytes.",
        )

    computed_hash = compute_canonical_payload_hash(envelope.raw_payload)
    if envelope.payload_sha256 and envelope.payload_sha256.lower() != computed_hash:
        raise ApiException(
            status_code=422,
            code="INVALID_PAYLOAD_HASH",
            message="Provided payloadSha256 does not match the canonical SHA-256 digest of rawPayload.",
        )

    source_sys = db.execute(
        select(SourceSystem).where(
            SourceSystem.id == envelope.source_system_id,
            SourceSystem.organization_id == organization_id,
        )
    ).scalar_one_or_none()
    if source_sys is None:
        raise ApiException(
            status_code=404,
            code="SOURCE_SYSTEM_NOT_FOUND",
            message=f"Source system '{envelope.source_system_id}' was not found in your organization.",
        )

    source_system_id = source_sys.id
    source_system_code = source_sys.system_code

    trace_id = (envelope.trace_id or "").strip() or f"trc_{uuid4().hex[:12]}"
    ext_event_id = envelope.external_event_id.strip()

    def _resolve_existing(existing_row: IngestionEvent) -> IntakeResult:
        if existing_row.payload_sha256 == computed_hash:
            logger.info(
                "integration.event.duplicate",
                extra={
                    "trace_id": trace_id,
                    "organization_id": str(organization_id),
                    "source_system_id": str(source_system_id),
                    "external_event_id": ext_event_id,
                    "existing_event_id": str(existing_row.id),
                },
            )
            return IntakeResult(outcome="DUPLICATE", http_status=200, event=existing_row)

        # Conflicting event ID with different payload hash -> preserve original immutable event,
        # record quarantine ticket + Flagged audit log, and reject with HTTP 409 Conflict!
        conflict_q = QuarantinedRecord(
            organization_id=organization_id,
            source_system_id=source_system_id,
            ingestion_event_id=existing_row.id,
            source_entity_type=entity_type,
            external_record_id=envelope.external_record_id.strip(),
            quarantine_reason_code="SOURCE_EVENT_CONFLICT",
            reason_detail=(
                f"External event '{ext_event_id}' already exists with payload_sha256 "
                f"{existing_row.payload_sha256[:12]}..., but received conflicting digest "
                f"{computed_hash[:12]}.... Original immutable event preserved."
            ),
            validation_errors=[
                {
                    "code": "SOURCE_EVENT_CONFLICT",
                    "existingEventId": str(existing_row.id),
                    "existingSha256": existing_row.payload_sha256,
                    "conflictingSha256": computed_hash,
                    "traceId": trace_id,
                }
            ],
            raw_payload=envelope.raw_payload,
            resolution_status="OPEN",
        )
        db.add(conflict_q)
        write_audit_log(
            db,
            organization_id=organization_id,
            actor=actor,
            module="Integrations",
            action="SOURCE_EVENT_PAYLOAD_CONFLICT",
            entity_type="IngestionEvent",
            entity_ref=ext_event_id,
            outcome="Flagged",
            details=(
                f"Conflicting payload digest for {source_system_code}:{ext_event_id} "
                f"(trace={trace_id}). Quarantined conflicting payload without mutating original event."
            ),
        )
        if commit:
            db.commit()
        else:
            db.flush()

        logger.warning(
            "integration.event.conflict",
            extra={
                "trace_id": trace_id,
                "organization_id": str(organization_id),
                "source_system_id": str(source_system_id),
                "external_event_id": ext_event_id,
            },
        )
        raise ApiException(
            status_code=409,
            code="SOURCE_EVENT_CONFLICT",
            message=(
                f"Event '{ext_event_id}' was already ingested with a different payload hash. "
                "The original immutable event was preserved and the conflicting payload was quarantined."
            ),
        )

    existing = db.execute(
        select(IngestionEvent).where(
            IngestionEvent.organization_id == organization_id,
            IngestionEvent.source_system_id == source_system_id,
            IngestionEvent.external_event_id == ext_event_id,
        )
    ).scalar_one_or_none()

    if existing is not None:
        return _resolve_existing(existing)

    event = IngestionEvent(
        organization_id=organization_id,
        source_system_id=source_system_id,
        external_event_id=ext_event_id,
        envelope_schema_version=envelope.envelope_schema_version,
        trace_id=trace_id,
        source_entity_type=entity_type,
        external_record_id=envelope.external_record_id.strip(),
        external_version=envelope.external_version.strip() if envelope.external_version else None,
        event_type=envelope.event_type.strip().upper(),
        payload_sha256=computed_hash,
        raw_payload=envelope.raw_payload,
        source_occurred_at=envelope.source_occurred_at,
        batch_id=batch_id,
        processing_status="RECEIVED",
        retry_count=0,
    )
    try:
        with db.begin_nested():
            db.add(event)
            db.flush()
    except IntegrityError:
        set_rls_org_context(db, organization_id)
        raced_existing = db.execute(
            select(IngestionEvent).where(
                IngestionEvent.organization_id == organization_id,
                IngestionEvent.source_system_id == source_system_id,
                IngestionEvent.external_event_id == ext_event_id,
            )
        ).scalar_one_or_none()
        if raced_existing is not None:
            return _resolve_existing(raced_existing)
        raise

    if commit:
        db.commit()
        set_rls_org_context(db, organization_id)
        db.refresh(event)

    logger.info(
        "integration.event.accepted",
        extra={
            "trace_id": trace_id,
            "organization_id": str(organization_id),
            "source_system_id": str(source_system_id),
            "external_event_id": ext_event_id,
            "event_id": str(event.id),
        },
    )
    return IntakeResult(outcome="ACCEPTED", http_status=202, event=event)
