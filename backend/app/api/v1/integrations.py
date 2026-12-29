"""Thin FastAPI Router for Task 2C.2 Enterprise Integration & Ingestion Runtime.

All business logic resides in `app.modules.integrations.*` services.
Preserves existing Milestone 1 `GET/POST /api/v1/integrations/mappings` in `suppliers.py`.
"""
from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Response
from sqlalchemy.orm import Session

from app.core.audit import lookup_idempotent_response, store_idempotent_response
from app.core.database import get_db
from app.core.schemas import make_response
from app.core.security import CurrentUser, get_current_user, require_permission
from app.models.canonical import (
    CorrelationLink,
    ExternalMasterMapping,
    IngestionBatch,
    IngestionEvent,
    QuarantinedRecord,
    SourceSyncCheckpoint,
    SourceSystem,
)
from app.modules.integrations.correlation import (
    create_correlation_link,
    dispute_correlation_link,
    list_correlation_links,
    run_orphan_integrity_check,
    verify_correlation_link,
)
from app.modules.integrations.intake import ingest_event_envelope
from app.modules.integrations.mapping_service import (
    list_unified_mappings,
    patch_master_mapping,
    serialize_master_mapping,
)
from app.modules.integrations.quarantine import (
    get_quarantined_record,
    list_quarantined_records,
    replay_quarantined_records,
    resolve_quarantined_record,
)
from app.modules.integrations.registry import (
    create_master_mapping,
    create_source_system,
    get_ingestion_batch,
    get_ingestion_event,
    get_integrations_health,
    list_ingestion_batches,
    list_ingestion_events,
    list_master_mappings,
    list_source_checkpoints,
    list_source_systems,
    update_source_system,
)
from app.modules.integrations.schemas import (
    CorrelationLinkCreateRequest,
    CorrelationLinkDisputeRequest,
    CorrelationLinkVerifyRequest,
    ExternalMasterMappingCreateRequest,
    ExternalMasterMappingPatchRequest,
    IngestionEventEnvelopeIn,
    QuarantineReplayRequest,
    QuarantineResolveRequest,
    SourceSystemCreateRequest,
    SourceSystemUpdateRequest,
    SyncFixtureRequest,
    WorkerProcessRequest,
)
from app.modules.integrations.worker import (
    process_tenant_queue,
    retry_single_event,
    run_fixture_sync,
)
from app.modules.integrations.connection_service import (
    create_connection,
    deactivate_connection,
    get_connection_detail,
    list_connections,
    list_connector_catalog,
    test_draft_connection,
    test_saved_connection,
    update_connection,
)
from app.modules.integrations.schemas import (
    SourceConnectionCreateRequest,
    SourceConnectionDraftTestRequest,
    SourceConnectionUpdateRequest,
)

router = APIRouter(prefix="/integrations", tags=["Enterprise Integrations Runtime"])


# ── Serializers ───────────────────────────────────────────────────────────────


def _sanitize_source_metadata(meta: dict | None) -> dict:
    """Strip any server-side encrypted credential envelopes before serialization."""
    if not isinstance(meta, dict):
        return {}
    clean = dict(meta)
    if isinstance(clean.get("_connection"), dict):
        conn_clean = {k: v for k, v in clean["_connection"].items() if not k.startswith("_")}
        clean["_connection"] = conn_clean
    return clean


def _ser_source(s: SourceSystem) -> dict:
    return {
        "id": str(s.id),
        "organizationId": str(s.organization_id),
        "systemCode": s.system_code,
        "name": s.name,
        "domainType": s.domain_type,
        "vendorType": s.vendor_type,
        "integrationMode": s.integration_mode,
        "externalTenantRef": s.external_tenant_ref,
        "isSimulated": s.is_simulated,
        "connectionStatus": s.connection_status,
        "syncSchedule": s.sync_schedule,
        "lastSyncAt": s.last_sync_at.isoformat() if s.last_sync_at else None,
        "lastErrorCode": s.last_error_code,
        "configMetadata": _sanitize_source_metadata(s.config_metadata),
        "createdAt": s.created_at.isoformat(),
        "updatedAt": s.updated_at.isoformat(),
    }


def _ser_event(e: IngestionEvent, *, include_payload: bool = False) -> dict:
    out = {
        "id": str(e.id),
        "organizationId": str(e.organization_id),
        "sourceSystemId": str(e.source_system_id),
        "externalEventId": e.external_event_id,
        "envelopeSchemaVersion": e.envelope_schema_version,
        "traceId": e.trace_id,
        "sourceEntityType": e.source_entity_type,
        "externalRecordId": e.external_record_id,
        "externalVersion": e.external_version,
        "eventType": e.event_type,
        "payloadSha256": e.payload_sha256,
        "sourceOccurredAt": e.source_occurred_at.isoformat() if e.source_occurred_at else None,
        "receivedAt": e.received_at.isoformat(),
        "batchId": str(e.batch_id) if e.batch_id else None,
        "processingStatus": e.processing_status,
        "processingOutcome": e.processing_outcome,
        "retryCount": e.retry_count,
        "nextRetryAt": e.next_retry_at.isoformat() if e.next_retry_at else None,
        "errorCode": e.error_code,
        "errorMessage": e.error_message,
        "processedAt": e.processed_at.isoformat() if e.processed_at else None,
    }
    if include_payload:
        out["rawPayload"] = e.raw_payload
    return out


def _ser_batch(b: IngestionBatch) -> dict:
    return {
        "id": str(b.id),
        "sourceSystemId": str(b.source_system_id),
        "batchCode": b.batch_code,
        "ingestionMode": b.ingestion_mode,
        "entityScope": b.entity_scope,
        "status": b.status,
        "recordsReceived": b.records_received,
        "recordsApplied": b.records_applied,
        "recordsSkippedDuplicate": b.records_skipped_duplicate,
        "recordsQuarantined": b.records_quarantined,
        "recordsFailed": b.records_failed,
        "errorSummary": b.error_summary,
        "startedAt": b.started_at.isoformat(),
        "completedAt": b.completed_at.isoformat() if b.completed_at else None,
    }


def _ser_checkpoint(c: SourceSyncCheckpoint) -> dict:
    return {
        "id": str(c.id),
        "sourceSystemId": str(c.source_system_id),
        "sourceEntityType": c.source_entity_type,
        "lastWatermarkTs": c.last_watermark_ts.isoformat() if c.last_watermark_ts else None,
        "lastCursorToken": c.last_cursor_token,
        "lastBatchId": str(c.last_batch_id) if c.last_batch_id else None,
        "lastSuccessfulSyncAt": (
            c.last_successful_sync_at.isoformat() if c.last_successful_sync_at else None
        ),
        "consecutiveFailures": c.consecutive_failures,
        "updatedAt": c.updated_at.isoformat(),
    }


def _ser_quarantine(q: QuarantinedRecord, *, include_payload: bool = False) -> dict:
    out = {
        "id": str(q.id),
        "sourceSystemId": str(q.source_system_id),
        "ingestionEventId": str(q.ingestion_event_id) if q.ingestion_event_id else None,
        "sourceEntityType": q.source_entity_type,
        "externalRecordId": q.external_record_id,
        "quarantineReasonCode": q.quarantine_reason_code,
        "reasonDetail": q.reason_detail,
        "validationErrors": q.validation_errors,
        "resolutionStatus": q.resolution_status,
        "resolvedSupplierId": str(q.resolved_supplier_id) if q.resolved_supplier_id else None,
        "resolvedContractId": str(q.resolved_contract_id) if q.resolved_contract_id else None,
        "resolvedById": str(q.resolved_by_id) if q.resolved_by_id else None,
        "resolvedAt": q.resolved_at.isoformat() if q.resolved_at else None,
        "resolutionNote": q.resolution_note,
        "reprocessedBatchId": str(q.reprocessed_batch_id) if q.reprocessed_batch_id else None,
        "createdAt": q.created_at.isoformat(),
    }
    if include_payload:
        out["rawPayload"] = q.raw_payload
    return out


def _ser_corr_link(link: CorrelationLink) -> dict:
    return {
        "id": str(link.id),
        "anchorPoId": str(link.anchor_po_id) if link.anchor_po_id else None,
        "anchorContractId": str(link.anchor_contract_id) if link.anchor_contract_id else None,
        "anchorWorkOrderId": str(link.anchor_work_order_id) if link.anchor_work_order_id else None,
        "assuranceCaseId": str(link.assurance_case_id) if link.assurance_case_id else None,
        "fromEntityType": link.from_entity_type,
        "fromEntityId": str(link.from_entity_id),
        "toEntityType": link.to_entity_type,
        "toEntityId": str(link.to_entity_id),
        "relationshipType": link.relationship_type,
        "matchMethod": link.match_method,
        "confidenceScore": str(link.confidence_score),
        "verificationStatus": link.verification_status,
        "verifiedById": str(link.verified_by_id) if link.verified_by_id else None,
        "verifiedAt": link.verified_at.isoformat() if link.verified_at else None,
        "evidenceNote": link.evidence_note,
        "createdAt": link.created_at.isoformat(),
    }


# ── Source Systems & Health ───────────────────────────────────────────────────


@router.get("/sources")
def api_list_sources(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = list_source_systems(db, organization_id=current_user.organization_id)
    return make_response([_ser_source(r) for r in rows])


@router.post("/sources", status_code=201)
def api_create_source(
    payload: SourceSystemCreateRequest,
    current_user: CurrentUser = Depends(require_permission("integrations:configure")),
    db: Session = Depends(get_db),
):
    src = create_source_system(
        db,
        organization_id=current_user.organization_id,
        payload=payload,
        actor=current_user,
    )
    return make_response(_ser_source(src))


@router.patch("/sources/{source_id}")
def api_update_source(
    source_id: UUID,
    payload: SourceSystemUpdateRequest,
    current_user: CurrentUser = Depends(require_permission("integrations:configure")),
    db: Session = Depends(get_db),
):
    src = update_source_system(
        db,
        organization_id=current_user.organization_id,
        source_id=source_id,
        payload=payload,
        actor=current_user,
    )
    return make_response(_ser_source(src))


@router.get("/health")
def api_integrations_health(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return make_response(get_integrations_health(db, organization_id=current_user.organization_id))


# ── Event Intake, Fixture Sync & Durable Worker ───────────────────────────────


@router.post("/events", status_code=202)
def api_ingest_event(
    payload: IngestionEventEnvelopeIn,
    response: Response,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    current_user: CurrentUser = Depends(require_permission("integrations:sync")),
    db: Session = Depends(get_db),
):
    payload_dict = payload.model_dump(mode="json")
    cached = lookup_idempotent_response(
        db,
        organization_id=current_user.organization_id,
        idempotency_key=idempotency_key,
        endpoint="POST /api/v1/integrations/events",
        request_payload=payload_dict,
    )
    if cached is not None:
        response.status_code = 200
        return cached

    result = ingest_event_envelope(
        db,
        organization_id=current_user.organization_id,
        envelope=payload,
        actor=current_user,
        commit=True,
    )
    response.status_code = result.http_status
    body = make_response(
        {
            "outcome": result.outcome,
            "event": _ser_event(result.event),
        }
    )
    if idempotency_key:
        store_idempotent_response(
            db,
            organization_id=current_user.organization_id,
            idempotency_key=idempotency_key,
            endpoint="POST /api/v1/integrations/events",
            request_payload=payload_dict,
            status_code=result.http_status,
            response_body=body,
        )
        db.commit()
    return body


@router.get("/events")
def api_list_events(
    status: Optional[str] = Query(default=None),
    source_system_id: Optional[UUID] = Query(default=None),
    trace_id: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = list_ingestion_events(
        db,
        organization_id=current_user.organization_id,
        status_filter=status,
        source_system_id=source_system_id,
        trace_id=trace_id,
        limit=limit,
    )
    return make_response([_ser_event(r) for r in rows])


@router.get("/events/{event_id}")
def api_get_event(
    event_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ev = get_ingestion_event(db, organization_id=current_user.organization_id, event_id=event_id)
    return make_response(_ser_event(ev, include_payload=True))


@router.post("/events/{event_id}/retry")
def api_retry_event(
    event_id: UUID,
    current_user: CurrentUser = Depends(require_permission("integrations:sync")),
    db: Session = Depends(get_db),
):
    outcome = retry_single_event(
        db, organization_id=current_user.organization_id, event_id=event_id
    )
    return make_response(
        {
            "eventId": str(outcome.event_id),
            "externalEventId": outcome.external_event_id,
            "status": outcome.status,
            "canonicalEntityType": outcome.canonical_entity_type,
            "canonicalEntityId": (
                str(outcome.canonical_entity_id) if outcome.canonical_entity_id else None
            ),
            "errorCode": outcome.error_code,
            "quarantinedRecordId": (
                str(outcome.quarantined_record_id) if outcome.quarantined_record_id else None
            ),
        }
    )


@router.post("/sources/{source_id}/sync-fixtures")
def api_sync_fixtures(
    source_id: UUID,
    payload: SyncFixtureRequest,
    current_user: CurrentUser = Depends(require_permission("integrations:sync")),
    db: Session = Depends(get_db),
):
    summary = run_fixture_sync(
        db,
        organization_id=current_user.organization_id,
        source_system_id=source_id,
        scenario=payload.scenario,
        actor=current_user,
        process_immediately=payload.process_immediately,
        max_events=payload.max_events,
    )
    return make_response(summary)


@router.post("/worker/process")
def api_process_worker_queue(
    payload: WorkerProcessRequest,
    current_user: CurrentUser = Depends(require_permission("integrations:sync")),
    db: Session = Depends(get_db),
):
    summary = process_tenant_queue(
        db,
        organization_id=current_user.organization_id,
        max_events=payload.max_events,
        lease_seconds=payload.lease_seconds,
    )
    return make_response(
        {
            "claimedCount": summary.claimed_count,
            "processedCount": summary.processed_count,
            "quarantinedCount": summary.quarantined_count,
            "failedCount": summary.failed_count,
            "deadLetteredCount": summary.dead_lettered_count,
            "outcomes": [
                {
                    "eventId": str(o.event_id),
                    "externalEventId": o.external_event_id,
                    "status": o.status,
                    "canonicalEntityType": o.canonical_entity_type,
                    "canonicalEntityId": str(o.canonical_entity_id)
                    if o.canonical_entity_id
                    else None,
                    "errorCode": o.error_code,
                    "quarantinedRecordId": str(o.quarantined_record_id)
                    if o.quarantined_record_id
                    else None,
                }
                for o in summary.outcomes
            ],
        }
    )


# ── Batches & Checkpoints ─────────────────────────────────────────────────────


@router.get("/batches")
def api_list_batches(
    source_system_id: Optional[UUID] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = list_ingestion_batches(
        db,
        organization_id=current_user.organization_id,
        source_system_id=source_system_id,
        limit=limit,
    )
    return make_response([_ser_batch(r) for r in rows])


@router.get("/batches/{batch_id}")
def api_get_batch(
    batch_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    batch = get_ingestion_batch(db, organization_id=current_user.organization_id, batch_id=batch_id)
    return make_response(_ser_batch(batch))


@router.get("/sources/{source_id}/checkpoints")
def api_list_checkpoints(
    source_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = list_source_checkpoints(
        db, organization_id=current_user.organization_id, source_system_id=source_id
    )
    return make_response([_ser_checkpoint(r) for r in rows])


# ── Master Mappings (non-supplier; preserves /integrations/mappings in suppliers.py) ─


@router.get("/master-mappings")
def api_list_master_mappings(
    entity_type: Optional[str] = Query(default=None),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = list_master_mappings(
        db, organization_id=current_user.organization_id, entity_type=entity_type
    )
    return make_response([serialize_master_mapping(r) for r in rows])


@router.post("/master-mappings", status_code=201)
def api_create_master_mapping(
    payload: ExternalMasterMappingCreateRequest,
    current_user: CurrentUser = Depends(require_permission("mapping:edit")),
    db: Session = Depends(get_db),
):
    rec = create_master_mapping(
        db,
        organization_id=current_user.organization_id,
        payload=payload,
        actor=current_user,
    )
    return make_response(serialize_master_mapping(rec))


@router.patch("/master-mappings/{mapping_id}")
def api_patch_master_mapping(
    mapping_id: UUID,
    payload: ExternalMasterMappingPatchRequest,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rec = patch_master_mapping(
        db,
        organization_id=current_user.organization_id,
        mapping_id=mapping_id,
        payload=payload,
        actor=current_user,
    )
    return make_response(serialize_master_mapping(rec))


@router.get("/mappings/unified")
def api_list_unified_mappings(
    entity_type: Optional[str] = Query(default=None),
    source_system_id: Optional[UUID] = Query(default=None),
    mapping_status: Optional[str] = Query(default=None),
    verified: Optional[bool] = Query(default=None),
    supplier_id: Optional[UUID] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    data = list_unified_mappings(
        db,
        organization_id=current_user.organization_id,
        entity_type=entity_type,
        source_system_id=source_system_id,
        mapping_status=mapping_status,
        verified=verified,
        supplier_id=supplier_id,
        limit=limit,
        offset=offset,
    )
    return make_response(data)


# ── Quarantine & Replay ───────────────────────────────────────────────────────


@router.get("/quarantine")
def api_list_quarantine(
    status: Optional[str] = Query(default=None),
    reason_code: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = list_quarantined_records(
        db,
        organization_id=current_user.organization_id,
        status_filter=status,
        reason_code=reason_code,
        limit=limit,
    )
    return make_response([_ser_quarantine(r) for r in rows])


@router.get("/quarantine/{record_id}")
def api_get_quarantine(
    record_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rec = get_quarantined_record(
        db, organization_id=current_user.organization_id, record_id=record_id
    )
    return make_response(_ser_quarantine(rec, include_payload=True))


@router.post("/quarantine/{record_id}/resolve")
def api_resolve_quarantine(
    record_id: UUID,
    payload: QuarantineResolveRequest,
    current_user: CurrentUser = Depends(require_permission("mapping:resolve_quarantine")),
    db: Session = Depends(get_db),
):
    rec = resolve_quarantined_record(
        db,
        organization_id=current_user.organization_id,
        record_id=record_id,
        payload=payload,
        actor=current_user,
    )
    return make_response(_ser_quarantine(rec))


@router.post("/quarantine/replay")
def api_replay_quarantine(
    payload: QuarantineReplayRequest,
    current_user: CurrentUser = Depends(require_permission("integrations:sync")),
    db: Session = Depends(get_db),
):
    result = replay_quarantined_records(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        record_ids=payload.record_ids,
        max_records=payload.max_records,
    )
    return make_response(result)


# ── 6-Point Validated Correlation Links & Orphan Check ────────────────────────


@router.get("/correlation-links")
def api_list_correlation_links(
    anchor_po_id: Optional[UUID] = Query(default=None),
    anchor_contract_id: Optional[UUID] = Query(default=None),
    verification_status: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = list_correlation_links(
        db,
        organization_id=current_user.organization_id,
        anchor_po_id=anchor_po_id,
        anchor_contract_id=anchor_contract_id,
        verification_status=verification_status,
        limit=limit,
    )
    return make_response([_ser_corr_link(r) for r in rows])


@router.get("/correlation-links/integrity-check")
def api_correlation_integrity_check(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return make_response(
        run_orphan_integrity_check(db, organization_id=current_user.organization_id)
    )


@router.post("/correlation-links", status_code=201)
def api_create_correlation_link(
    payload: CorrelationLinkCreateRequest,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    link = create_correlation_link(
        db,
        organization_id=current_user.organization_id,
        payload=payload,
        actor=current_user,
    )
    return make_response(_ser_corr_link(link))


@router.post("/correlation-links/{link_id}/verify")
def api_verify_correlation_link(
    link_id: UUID,
    payload: CorrelationLinkVerifyRequest,
    current_user: CurrentUser = Depends(require_permission("case:verify_evidence")),
    db: Session = Depends(get_db),
):
    link = verify_correlation_link(
        db,
        organization_id=current_user.organization_id,
        link_id=link_id,
        payload=payload,
        actor=current_user,
    )
    return make_response(_ser_corr_link(link))


@router.post("/correlation-links/{link_id}/dispute")
def api_dispute_correlation_link(
    link_id: UUID,
    payload: CorrelationLinkDisputeRequest,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    link = dispute_correlation_link(
        db,
        organization_id=current_user.organization_id,
        link_id=link_id,
        payload=payload,
        actor=current_user,
    )
    return make_response(_ser_corr_link(link))


# ── Customer-Facing Connection Management (Phase 1, Task 3 — Connection Only) ─


@router.get("/connections/catalog")
def api_list_connector_catalog(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return make_response(
        list_connector_catalog(db, organization_id=current_user.organization_id)
    )


@router.get("/connections")
def api_list_connections(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return make_response(
        list_connections(db, organization_id=current_user.organization_id)
    )


@router.post("/connections", status_code=201)
def api_create_connection(
    payload: SourceConnectionCreateRequest,
    current_user: CurrentUser = Depends(require_permission("integrations:configure")),
    db: Session = Depends(get_db),
):
    conn = create_connection(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        source_system_code=payload.source_system_code,
        connection_name=payload.connection_name,
        description=payload.description,
        api_base_url=payload.api_base_url,
        api_key=payload.api_key,
        external_tenant_ref=payload.external_tenant_ref,
    )
    return make_response(conn)


@router.post("/connections/test-draft")
def api_test_draft_connection(
    payload: SourceConnectionDraftTestRequest,
    current_user: CurrentUser = Depends(require_permission("integrations:configure")),
    db: Session = Depends(get_db),
):
    result = test_draft_connection(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        source_system_code=payload.source_system_code,
        api_base_url=payload.api_base_url,
        api_key=payload.api_key,
        external_tenant_ref=payload.external_tenant_ref,
    )
    return make_response(result)


@router.get("/connections/{connection_id}")
def api_get_connection(
    connection_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return make_response(
        get_connection_detail(
            db,
            organization_id=current_user.organization_id,
            connection_id=connection_id,
        )
    )


@router.patch("/connections/{connection_id}")
def api_update_connection(
    connection_id: UUID,
    payload: SourceConnectionUpdateRequest,
    current_user: CurrentUser = Depends(require_permission("integrations:configure")),
    db: Session = Depends(get_db),
):
    conn = update_connection(
        db,
        organization_id=current_user.organization_id,
        connection_id=connection_id,
        actor=current_user,
        connection_name=payload.connection_name,
        description=payload.description,
        api_base_url=payload.api_base_url,
        api_key=payload.api_key,
        external_tenant_ref=payload.external_tenant_ref,
    )
    return make_response(conn)


@router.post("/connections/{connection_id}/deactivate")
def api_deactivate_connection(
    connection_id: UUID,
    current_user: CurrentUser = Depends(require_permission("integrations:configure")),
    db: Session = Depends(get_db),
):
    conn = deactivate_connection(
        db,
        organization_id=current_user.organization_id,
        connection_id=connection_id,
        actor=current_user,
    )
    return make_response(conn)


@router.post("/connections/{connection_id}/test")
def api_test_connection(
    connection_id: UUID,
    current_user: CurrentUser = Depends(require_permission("integrations:configure")),
    db: Session = Depends(get_db),
):
    result = test_saved_connection(
        db,
        organization_id=current_user.organization_id,
        connection_id=connection_id,
        actor=current_user,
    )
    return make_response(result)


@router.get("/normalization/readiness")
def api_normalization_readiness(
    current_user: CurrentUser = Depends(get_current_user),
):
    from app.modules.normalization.registry import build_default_normalization_registry

    registry = build_default_normalization_registry()
    entities = registry.supported_entities()
    return make_response(
        {
            "live_ingestion_enabled": False,
            "normalizer_count": len(entities),
            "entities": entities,
        }
    )
