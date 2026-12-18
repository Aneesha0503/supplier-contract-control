"""Tenant-Scoped Quarantine Management & Bounded Replay Service (Task 2C.2).

Guarantees:
- Lists, inspects, resolves (`MAPPED_PENDING_REPLAY` / `SUPPRESSED`), and replays quarantined
  records strictly under active tenant RLS.
- Supports out-of-order recovery (e.g., GRN arrives before PO -> `MISSING_PARENT` quarantine ->
  PO arrives -> bounded replay persists GRN once without duplicating rows).
- NEVER mutates `ingestion_events` immutable payload/identity columns and NEVER deletes
  historical ingestion events.
- Records resolving actor, timestamp, `resolution_note`, and append-only `audit_logs`.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.core.database import set_rls_org_context
from app.core.schemas import ApiException
from app.core.security import CurrentUser
from app.models.canonical import (
    ExternalMasterMapping,
    IngestionBatch,
    IngestionEvent,
    QuarantinedRecord,
    SourceSystem,
)
from app.models.entities import Contract, ExternalEntityMapping, Supplier
from app.modules.integrations.identity import QuarantineRequiredError
from app.modules.integrations.normalizer import normalize_and_persist_event
from app.modules.integrations.schemas import QuarantineResolveRequest
from app.modules.integrations.supplier_foundation import (
    apply_master_mapping_lifecycle_action,
    is_authoritative_supplier_source,
    verify_supplier_mapping,
)
from app.modules.integrations.worker import _advance_checkpoint_on_success

logger = logging.getLogger("scc.integrations.quarantine")


def list_quarantined_records(
    db: Session,
    *,
    organization_id: UUID,
    status_filter: Optional[str] = None,
    reason_code: Optional[str] = None,
    limit: int = 100,
) -> list[QuarantinedRecord]:
    set_rls_org_context(db, organization_id)
    stmt = (
        select(QuarantinedRecord)
        .where(QuarantinedRecord.organization_id == organization_id)
        .order_by(QuarantinedRecord.created_at.desc())
        .limit(limit)
    )
    if status_filter and status_filter != "ALL":
        stmt = stmt.where(QuarantinedRecord.resolution_status == status_filter)
    if reason_code and reason_code != "ALL":
        stmt = stmt.where(QuarantinedRecord.quarantine_reason_code == reason_code)
    return list(db.execute(stmt).scalars().all())


def get_quarantined_record(
    db: Session,
    *,
    organization_id: UUID,
    record_id: UUID,
) -> QuarantinedRecord:
    set_rls_org_context(db, organization_id)
    rec = db.execute(
        select(QuarantinedRecord).where(
            QuarantinedRecord.organization_id == organization_id,
            QuarantinedRecord.id == record_id,
        )
    ).scalar_one_or_none()
    if rec is None:
        raise ApiException(
            status_code=404,
            code="QUARANTINE_RECORD_NOT_FOUND",
            message=f"Quarantined record '{record_id}' was not found in your organization.",
        )
    return rec


def resolve_quarantined_record(
    db: Session,
    *,
    organization_id: UUID,
    record_id: UUID,
    payload: QuarantineResolveRequest,
    actor: CurrentUser,
) -> QuarantinedRecord:
    """Resolve an OPEN quarantine record (`MAP_PENDING_REPLAY`, `CREATE_NEW_AND_REPLAY`,
    `VERIFY_MAPPING_AND_REPLAY`, or `SUPPRESS`) with RBAC, SoD, and audit trail."""
    rec = get_quarantined_record(db, organization_id=organization_id, record_id=record_id)
    if rec.resolution_status == "REPROCESSED":
        raise ApiException(
            status_code=409,
            code="QUARANTINE_ALREADY_REPROCESSED",
            message="Quarantined record has already been reprocessed and cannot be re-resolved.",
        )

    before_state = {
        "resolutionStatus": rec.resolution_status,
        "resolvedSupplierId": str(rec.resolved_supplier_id) if rec.resolved_supplier_id else None,
        "resolvedContractId": str(rec.resolved_contract_id) if rec.resolved_contract_id else None,
    }

    source_sys = db.execute(
        select(SourceSystem).where(
            SourceSystem.organization_id == organization_id,
            SourceSystem.id == rec.source_system_id,
        )
    ).scalar_one()

    now = datetime.now(timezone.utc)
    audit_action = "QUARANTINE_RESOLVED"

    if payload.action == "SUPPRESS":
        rec.resolution_status = "SUPPRESSED"
        audit_action = "QUARANTINE_SUPPRESSED"

    elif payload.action == "CREATE_NEW_AND_REPLAY":
        if not (
            actor.has_permission("supplier:create")
            and actor.has_permission("supplier:review_identity_candidates")
        ):
            raise ApiException(
                status_code=403,
                code="PERMISSION_DENIED",
                message=(
                    "Role requires 'supplier:create' and 'supplier:review_identity_candidates' "
                    "to authorize creating a distinct supplier from quarantine."
                ),
            )
        if rec.source_entity_type.upper() != "SUPPLIER":
            raise ApiException(
                status_code=422,
                code="INVALID_QUARANTINE_ACTION",
                message="CREATE_NEW_AND_REPLAY applies only to quarantined SUPPLIER events.",
            )
        if payload.resolved_supplier_id is not None:
            raise ApiException(
                status_code=422,
                code="INVALID_QUARANTINE_ACTION",
                message="resolvedSupplierId must be omitted for CREATE_NEW_AND_REPLAY (use MAP_PENDING_REPLAY to link existing).",
            )
        if not is_authoritative_supplier_source(source_sys):
            raise ApiException(
                status_code=409,
                code="NON_AUTHORITATIVE_SOURCE",
                message=(
                    f"Source '{source_sys.system_code}' ({source_sys.domain_type}) is not authoritative for "
                    "SUPPLIER master records and cannot create new suppliers."
                ),
            )
        if rec.quarantine_reason_code == "CONFLICTING_SUPPLIER_CODE":
            raise ApiException(
                status_code=409,
                code="CONFLICTING_SUPPLIER_CODE",
                message=(
                    "Cannot create duplicate supplier code; update supplierCode in authoritative ERP "
                    "or map to existing supplier."
                ),
            )

        errs = list(rec.validation_errors or [])
        if not any(isinstance(e, dict) and e.get("code") == "CREATE_NEW_AUTHORIZED" for e in errs):
            errs.append(
                {
                    "code": "CREATE_NEW_AUTHORIZED",
                    "authorizedById": str(actor.id),
                    "authorizedAt": now.isoformat(),
                    "note": payload.resolution_note.strip(),
                }
            )
        rec.validation_errors = errs
        rec.resolution_status = "MAPPED_PENDING_REPLAY"
        audit_action = "QUARANTINE_CREATE_NEW_AUTHORIZED"

    elif payload.action == "VERIFY_MAPPING_AND_REPLAY":
        is_master_quarantine = rec.source_entity_type.upper() == "MASTER_MAPPING" or rec.quarantine_reason_code in (
            "UNVERIFIED_MASTER_MAPPING",
            "INACTIVE_MASTER_MAPPING",
        )
        if is_master_quarantine:
            if not (
                actor.has_permission("mapping:edit")
                or actor.has_permission("supplier:verify_mapping")
            ):
                raise ApiException(
                    status_code=403,
                    code="PERMISSION_DENIED",
                    message="Role lacks permission to verify master mappings from quarantine.",
                )
            master_map: Optional[ExternalMasterMapping] = None
            if payload.mapping_id is not None:
                master_map = db.execute(
                    select(ExternalMasterMapping).where(
                        ExternalMasterMapping.organization_id == organization_id,
                        ExternalMasterMapping.id == payload.mapping_id,
                    )
                ).scalar_one_or_none()
            else:
                ext_id = str(rec.raw_payload.get("externalEntityId") or rec.external_record_id or "").strip()
                m_stmt = select(ExternalMasterMapping).where(
                    ExternalMasterMapping.organization_id == organization_id,
                    ExternalMasterMapping.source_system_id == rec.source_system_id,
                    ExternalMasterMapping.external_entity_id == ext_id,
                )
                if rec.raw_payload.get("entityType"):
                    m_stmt = m_stmt.where(
                        ExternalMasterMapping.entity_type == str(rec.raw_payload["entityType"]).strip().upper()
                    )
                master_map = db.execute(m_stmt).scalars().first()
            if master_map is None:
                raise ApiException(
                    status_code=404,
                    code="MAPPING_NOT_FOUND",
                    message="No matching unverified master mapping found for this quarantine ticket.",
                )
            apply_master_mapping_lifecycle_action(
                db,
                mapping=master_map,
                action="VERIFY",
                actor=actor,
                note=payload.resolution_note.strip(),
            )
            if master_map.contract_id is not None:
                rec.resolved_contract_id = master_map.contract_id
        else:
            if not actor.has_permission("supplier:verify_mapping"):
                raise ApiException(
                    status_code=403,
                    code="PERMISSION_DENIED",
                    message="Role requires 'supplier:verify_mapping' permission to verify supplier mappings.",
                )
            sup_map: Optional[ExternalEntityMapping] = None
            if payload.mapping_id is not None:
                sup_map = db.execute(
                    select(ExternalEntityMapping).where(
                        ExternalEntityMapping.organization_id == organization_id,
                        ExternalEntityMapping.id == payload.mapping_id,
                    )
                ).scalar_one_or_none()
            else:
                ext_vendor_id = str(
                    rec.raw_payload.get("externalVendorId")
                    or (rec.external_record_id if rec.source_entity_type.upper() == "SUPPLIER" else "")
                ).strip()
                if ext_vendor_id:
                    sup_map = db.execute(
                        select(ExternalEntityMapping).where(
                            ExternalEntityMapping.organization_id == organization_id,
                            ExternalEntityMapping.source_system_id == rec.source_system_id,
                            ExternalEntityMapping.external_vendor_id == ext_vendor_id,
                        )
                    ).scalar_one_or_none()
                    if sup_map is None:
                        legacy_candidates = (
                            db.execute(
                                select(ExternalEntityMapping).where(
                                    ExternalEntityMapping.organization_id == organization_id,
                                    ExternalEntityMapping.source_system_id.is_(None),
                                    ExternalEntityMapping.external_vendor_id == ext_vendor_id,
                                )
                            )
                            .scalars()
                            .all()
                        )
                        if len(legacy_candidates) == 1:
                            sup_map = legacy_candidates[0]
            if sup_map is None:
                raise ApiException(
                    status_code=404,
                    code="MAPPING_NOT_FOUND",
                    message="No matching unverified supplier mapping found for this quarantine ticket.",
                )
            if payload.resolved_supplier_id is not None and payload.resolved_supplier_id != sup_map.supplier_id:
                raise ApiException(
                    status_code=409,
                    code="CONFLICTING_SUPPLIER_MAPPING",
                    message="Cannot silently reassign an existing supplier mapping during verification.",
                )
            verify_supplier_mapping(
                db,
                mapping=sup_map,
                actor=actor,
                note=payload.resolution_note.strip(),
            )
            rec.resolved_supplier_id = sup_map.supplier_id

        rec.resolution_status = "MAPPED_PENDING_REPLAY"
        audit_action = "QUARANTINE_VERIFIED_FOR_REPLAY"

    else:
        # MAP_PENDING_REPLAY
        if payload.resolved_supplier_id is not None:
            supplier = db.execute(
                select(Supplier).where(
                    Supplier.organization_id == organization_id,
                    Supplier.id == payload.resolved_supplier_id,
                )
            ).scalar_one_or_none()
            if supplier is None:
                raise ApiException(
                    status_code=404,
                    code="SUPPLIER_NOT_FOUND",
                    message=f"Supplier '{payload.resolved_supplier_id}' was not found in your organization.",
                )
            rec.resolved_supplier_id = supplier.id

            ext_vendor_id = str(
                rec.raw_payload.get("externalVendorId")
                or (rec.external_record_id if rec.source_entity_type.upper() == "SUPPLIER" else "")
            ).strip()
            if ext_vendor_id:
                existing_map = db.execute(
                    select(ExternalEntityMapping).where(
                        ExternalEntityMapping.organization_id == organization_id,
                        ExternalEntityMapping.source_system_id == source_sys.id,
                        ExternalEntityMapping.external_vendor_id == ext_vendor_id,
                    )
                ).scalar_one_or_none()
                if existing_map is not None:
                    if existing_map.supplier_id != supplier.id:
                        raise ApiException(
                            status_code=409,
                            code="CONFLICTING_SUPPLIER_MAPPING",
                            message=(
                                f"externalVendorId '{ext_vendor_id}' on source '{source_sys.system_code}' is "
                                "already mapped to a different supplier and cannot be silently reassigned."
                            ),
                        )
                    if existing_map.mapping_status != "ACTIVE":
                        raise ApiException(
                            status_code=409,
                            code="INACTIVE_SUPPLIER_MAPPING",
                            message=f"Existing mapping '{existing_map.id}' is '{existing_map.mapping_status}'.",
                        )
                else:
                    db.add(
                        ExternalEntityMapping(
                            organization_id=organization_id,
                            supplier_id=supplier.id,
                            source_system=source_sys.name,
                            source_system_id=source_sys.id,
                            external_vendor_id=ext_vendor_id,
                            business_unit="Global",
                            monitoring_enabled=True,
                            verified=True,
                            verified_by_id=(actor.id if not actor.is_cross_tenant_admin else None),
                            verified_at=now,
                            mapping_status="ACTIVE",
                            raw_metadata={
                                "resolvedFromQuarantineId": str(rec.id),
                                "createdById": str(actor.id),
                            },
                        )
                    )

        if payload.resolved_contract_id is not None:
            contract = db.execute(
                select(Contract).where(
                    Contract.organization_id == organization_id,
                    Contract.id == payload.resolved_contract_id,
                )
            ).scalar_one_or_none()
            if contract is None:
                raise ApiException(
                    status_code=404,
                    code="CONTRACT_NOT_FOUND",
                    message=f"Contract '{payload.resolved_contract_id}' was not found in your organization.",
                )
            rec.resolved_contract_id = contract.id

            ext_contract_id = str(rec.raw_payload.get("externalContractId") or "").strip()
            if ext_contract_id:
                existing_mm = db.execute(
                    select(ExternalMasterMapping).where(
                        ExternalMasterMapping.organization_id == organization_id,
                        ExternalMasterMapping.source_system_id == source_sys.id,
                        ExternalMasterMapping.entity_type == "CONTRACT",
                        ExternalMasterMapping.external_entity_id == ext_contract_id,
                    )
                ).scalar_one_or_none()
                if existing_mm is not None:
                    if existing_mm.contract_id != contract.id:
                        raise ApiException(
                            status_code=409,
                            code="CONFLICTING_MASTER_MAPPING",
                            message=(
                                f"externalContractId '{ext_contract_id}' on source '{source_sys.system_code}' "
                                "is already mapped to a different contract."
                            ),
                        )
                    if existing_mm.mapping_status != "ACTIVE":
                        raise ApiException(
                            status_code=409,
                            code="INACTIVE_MASTER_MAPPING",
                            message=f"Existing contract mapping '{existing_mm.id}' is '{existing_mm.mapping_status}'.",
                        )
                else:
                    db.add(
                        ExternalMasterMapping(
                            organization_id=organization_id,
                            source_system_id=source_sys.id,
                            entity_type="CONTRACT",
                            external_entity_id=ext_contract_id,
                            contract_id=contract.id,
                            verified=True,
                            verified_by_id=(actor.id if not actor.is_cross_tenant_admin else None),
                            verified_at=now,
                            mapping_status="ACTIVE",
                            raw_metadata={
                                "resolvedFromQuarantineId": str(rec.id),
                                "createdById": str(actor.id),
                            },
                        )
                    )

        rec.resolution_status = "MAPPED_PENDING_REPLAY"

    rec.resolution_note = payload.resolution_note.strip()
    rec.resolved_by_id = actor.id if not actor.is_cross_tenant_admin else None
    rec.resolved_at = now

    write_audit_log(
        db,
        organization_id=organization_id,
        actor=actor,
        module="Integrations",
        action=audit_action,
        entity_type="QuarantinedRecord",
        entity_ref=f"{rec.source_entity_type}:{rec.external_record_id}",
        outcome="Success",
        details=f"Quarantine ticket {rec.id} transitioned to {rec.resolution_status}: {rec.resolution_note}",
        before_state=before_state,
        after_state={
            "resolutionStatus": rec.resolution_status,
            "resolvedSupplierId": str(rec.resolved_supplier_id) if rec.resolved_supplier_id else None,
            "resolvedContractId": str(rec.resolved_contract_id) if rec.resolved_contract_id else None,
            "resolutionNote": rec.resolution_note,
        },
    )
    db.commit()
    set_rls_org_context(db, organization_id)
    db.refresh(rec)
    return rec


def replay_quarantined_records(
    db: Session,
    *,
    organization_id: UUID,
    actor: CurrentUser,
    record_ids: Optional[list[UUID]] = None,
    max_records: int = 25,
) -> dict:
    """Bounded replay of eligible quarantined records against their immutable `ingestion_events`."""
    set_rls_org_context(db, organization_id)

    stmt = (
        select(QuarantinedRecord)
        .where(
            QuarantinedRecord.organization_id == organization_id,
            or_(
                QuarantinedRecord.resolution_status == "MAPPED_PENDING_REPLAY",
                and_(
                    QuarantinedRecord.resolution_status == "OPEN",
                    QuarantinedRecord.quarantine_reason_code.in_(
                        ("MISSING_PARENT", "MAX_RETRIES_EXCEEDED")
                    ),
                ),
            ),
        )
        .order_by(QuarantinedRecord.created_at.asc())
        .limit(max_records)
    )
    if record_ids:
        stmt = stmt.where(QuarantinedRecord.id.in_(record_ids))

    candidates = list(db.execute(stmt).scalars().all())
    if not candidates:
        return {
            "replayedCount": 0,
            "stillQuarantinedCount": 0,
            "skippedCount": 0,
            "batchIds": [],
            "results": [],
        }

    # Create one QUARANTINE_REPLAY batch per involved source system
    batches_by_source: dict[UUID, IngestionBatch] = {}
    now = datetime.now(timezone.utc)
    for rec in candidates:
        if rec.source_system_id not in batches_by_source:
            batch = IngestionBatch(
                organization_id=organization_id,
                source_system_id=rec.source_system_id,
                batch_code=f"REPLAY-{uuid4().hex[:10].upper()}",
                ingestion_mode="QUARANTINE_REPLAY",
                entity_scope="QUARANTINE_REPLAY",
                status="RUNNING",
                started_at=now,
                initiated_by_id=actor.id if not actor.is_cross_tenant_admin else None,
            )
            db.add(batch)
            db.flush()
            batches_by_source[rec.source_system_id] = batch
    db.commit()

    replayed = 0
    still_quarantined = 0
    skipped = 0
    results: list[dict] = []

    for rec in candidates:
        batch = batches_by_source[rec.source_system_id]
        batch.records_received += 1

        if rec.ingestion_event_id is None:
            skipped += 1
            results.append(
                {
                    "quarantinedRecordId": str(rec.id),
                    "status": "SKIPPED_NO_EVENT",
                    "reason": "Quarantined record has no linked ingestion_event_id.",
                }
            )
            continue

        event = db.execute(
            select(IngestionEvent).where(
                IngestionEvent.organization_id == organization_id,
                IngestionEvent.id == rec.ingestion_event_id,
            )
        ).scalar_one_or_none()
        if event is None:
            skipped += 1
            continue

        source_sys = db.execute(
            select(SourceSystem).where(
                SourceSystem.organization_id == organization_id,
                SourceSystem.id == rec.source_system_id,
            )
        ).scalar_one()

        step_now = datetime.now(timezone.utc)
        try:
            with db.begin_nested():
                norm_res = normalize_and_persist_event(db, event=event, source_system=source_sys)
                rec.resolution_status = "REPROCESSED"
                rec.reprocessed_batch_id = batch.id
                rec.resolved_by_id = rec.resolved_by_id or (
                    actor.id if not actor.is_cross_tenant_admin else None
                )
                rec.resolved_at = rec.resolved_at or step_now
                if not rec.resolution_note:
                    rec.resolution_note = f"Replayed in batch {batch.batch_code}."

                # Update ONLY mutable lifecycle columns on ingestion_events
                event.processing_status = "PROCESSED"
                event.processing_outcome = norm_res.action
                event.processed_at = step_now
                event.next_retry_at = None
                event.error_code = None
                event.error_message = None

                if norm_res.action != "STALE_UPDATE_IGNORED":
                    _advance_checkpoint_on_success(
                        db,
                        organization_id=organization_id,
                        source_system=source_sys,
                        event=event,
                        now=step_now,
                    )

                write_audit_log(
                    db,
                    organization_id=organization_id,
                    actor=actor,
                    module="Integrations",
                    action="QUARANTINE_REPLAYED",
                    entity_type="QuarantinedRecord",
                    entity_ref=f"{rec.source_entity_type}:{rec.external_record_id}",
                    outcome="Success",
                    details=(
                        f"Replayed quarantine record {rec.id} -> {norm_res.canonical_entity_type}:"
                        f"{norm_res.canonical_entity_id} ({norm_res.action}) in batch {batch.batch_code}."
                    ),
                )
            db.commit()
            batch.records_applied += 1
            replayed += 1
            results.append(
                {
                    "quarantinedRecordId": str(rec.id),
                    "ingestionEventId": str(event.id),
                    "status": "REPROCESSED",
                    "canonicalEntityType": norm_res.canonical_entity_type,
                    "canonicalEntityId": str(norm_res.canonical_entity_id),
                    "action": norm_res.action,
                }
            )
        except QuarantineRequiredError as qerr:
            rec.reason_detail = qerr.detail
            rec.validation_errors = qerr.validation_errors
            event.error_code = qerr.reason_code[:64]
            event.error_message = qerr.detail[:1000]
            db.commit()
            batch.records_quarantined += 1
            still_quarantined += 1
            results.append(
                {
                    "quarantinedRecordId": str(rec.id),
                    "ingestionEventId": str(event.id),
                    "status": "STILL_QUARANTINED",
                    "reasonCode": qerr.reason_code,
                    "detail": qerr.detail,
                }
            )

    end_now = datetime.now(timezone.utc)
    batch_ids: list[str] = []
    for batch in batches_by_source.values():
        batch_ids.append(str(batch.id))
        batch.completed_at = end_now
        if batch.records_quarantined > 0 and batch.records_applied > 0:
            batch.status = "PARTIAL_SUCCESS"
        elif batch.records_quarantined > 0 and batch.records_applied == 0:
            batch.status = "FAILED"
        else:
            batch.status = "SUCCEEDED"
    db.commit()

    return {
        "replayedCount": replayed,
        "stillQuarantinedCount": still_quarantined,
        "skippedCount": skipped,
        "batchIds": batch_ids,
        "results": results,
    }
