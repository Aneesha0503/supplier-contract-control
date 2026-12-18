"""Tenant-Scoped Source System Registry, Master Mappings & Operational Health Service (Task 2C.2).

Keeps connector configuration metadata, non-supplier master mappings (`external_master_mappings`),
batch/checkpoint inspection, and non-secret operational health queries cleanly separated from the
FastAPI router layer. Never stores or returns credentials.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import func, select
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
    SourceSyncCheckpoint,
    SourceSystem,
)
from app.models.entities import Contract, LegalEntity, Plant
from app.modules.integrations.mock_fixture_adapter import MockFixtureSourceAdapter
from app.modules.integrations.schemas import (
    ExternalMasterMappingCreateRequest,
    SourceSystemCreateRequest,
    SourceSystemUpdateRequest,
)


def list_source_systems(db: Session, *, organization_id: UUID) -> list[SourceSystem]:
    set_rls_org_context(db, organization_id)
    return list(
        db.execute(
            select(SourceSystem)
            .where(SourceSystem.organization_id == organization_id)
            .order_by(SourceSystem.system_code.asc())
        )
        .scalars()
        .all()
    )


def create_source_system(
    db: Session,
    *,
    organization_id: UUID,
    payload: SourceSystemCreateRequest,
    actor: CurrentUser,
) -> SourceSystem:
    set_rls_org_context(db, organization_id)
    code = payload.system_code.strip().upper()
    dup = db.execute(
        select(SourceSystem).where(
            SourceSystem.organization_id == organization_id,
            SourceSystem.system_code == code,
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise ApiException(
            status_code=409,
            code="SOURCE_SYSTEM_CODE_EXISTS",
            message=f"Source system code '{code}' already exists in your organization.",
        )

    src = SourceSystem(
        organization_id=organization_id,
        system_code=code,
        name=payload.name.strip(),
        domain_type=payload.domain_type,
        vendor_type=payload.vendor_type.strip(),
        integration_mode=payload.integration_mode,
        external_tenant_ref=payload.external_tenant_ref,
        is_simulated=payload.is_simulated,
        connection_status="CONNECTED",
        sync_schedule=payload.sync_schedule,
        config_metadata=payload.config_metadata,
    )
    db.add(src)
    db.flush()

    write_audit_log(
        db,
        organization_id=organization_id,
        actor=actor,
        module="Integrations",
        action="SOURCE_SYSTEM_REGISTERED",
        entity_type="SourceSystem",
        entity_ref=src.system_code,
        details=f"Registered {src.domain_type} source '{src.name}' (mode={src.integration_mode}, simulated={src.is_simulated}).",
        after_state={"id": str(src.id), "systemCode": src.system_code, "domainType": src.domain_type},
    )
    db.commit()
    set_rls_org_context(db, organization_id)
    db.refresh(src)
    return src


def update_source_system(
    db: Session,
    *,
    organization_id: UUID,
    source_id: UUID,
    payload: SourceSystemUpdateRequest,
    actor: CurrentUser,
) -> SourceSystem:
    set_rls_org_context(db, organization_id)
    src = db.execute(
        select(SourceSystem).where(
            SourceSystem.organization_id == organization_id,
            SourceSystem.id == source_id,
        )
    ).scalar_one_or_none()
    if src is None:
        raise ApiException(
            status_code=404,
            code="SOURCE_SYSTEM_NOT_FOUND",
            message=f"Source system '{source_id}' not found in your organization.",
        )

    before_state = {
        "name": src.name,
        "connectionStatus": src.connection_status,
        "syncSchedule": src.sync_schedule,
        "lastErrorCode": src.last_error_code,
    }
    if payload.name is not None:
        src.name = payload.name.strip()
    if payload.connection_status is not None:
        src.connection_status = payload.connection_status
    if payload.sync_schedule is not None:
        src.sync_schedule = payload.sync_schedule
    if payload.last_error_code is not None:
        src.last_error_code = payload.last_error_code
    if payload.config_metadata is not None:
        src.config_metadata = payload.config_metadata
    src.updated_at = datetime.now(timezone.utc)

    write_audit_log(
        db,
        organization_id=organization_id,
        actor=actor,
        module="Integrations",
        action="SOURCE_SYSTEM_UPDATED",
        entity_type="SourceSystem",
        entity_ref=src.system_code,
        details=f"Updated source system '{src.system_code}' (status={src.connection_status}).",
        before_state=before_state,
        after_state={
            "name": src.name,
            "connectionStatus": src.connection_status,
            "syncSchedule": src.sync_schedule,
            "lastErrorCode": src.last_error_code,
        },
    )
    db.commit()
    set_rls_org_context(db, organization_id)
    db.refresh(src)
    return src


def list_master_mappings(
    db: Session,
    *,
    organization_id: UUID,
    entity_type: Optional[str] = None,
) -> list[ExternalMasterMapping]:
    set_rls_org_context(db, organization_id)
    stmt = (
        select(ExternalMasterMapping)
        .where(ExternalMasterMapping.organization_id == organization_id)
        .order_by(ExternalMasterMapping.entity_type.asc(), ExternalMasterMapping.external_entity_id.asc())
    )
    if entity_type and entity_type != "ALL":
        stmt = stmt.where(ExternalMasterMapping.entity_type == entity_type.upper())
    return list(db.execute(stmt).scalars().all())


def create_master_mapping(
    db: Session,
    *,
    organization_id: UUID,
    payload: ExternalMasterMappingCreateRequest,
    actor: CurrentUser,
) -> ExternalMasterMapping:
    set_rls_org_context(db, organization_id)
    src = db.execute(
        select(SourceSystem).where(
            SourceSystem.organization_id == organization_id,
            SourceSystem.id == payload.source_system_id,
        )
    ).scalar_one_or_none()
    if src is None:
        raise ApiException(
            status_code=404,
            code="SOURCE_SYSTEM_NOT_FOUND",
            message=f"Source system '{payload.source_system_id}' not found.",
        )

    # Validate exclusive target arc before DB constraint fires
    etype = payload.entity_type
    if etype == "CONTRACT":
        if payload.contract_id is None or any(
            x is not None
            for x in (
                payload.plant_id,
                payload.legal_entity_id,
                payload.internal_sku_code,
                payload.internal_service_code,
            )
        ):
            raise ApiException(
                status_code=422,
                code="INVALID_MASTER_MAPPING_TARGET",
                message="CONTRACT mapping requires contractId only.",
            )
        target = db.execute(
            select(Contract).where(
                Contract.organization_id == organization_id, Contract.id == payload.contract_id
            )
        ).scalar_one_or_none()
        if target is None:
            raise ApiException(status_code=404, code="CONTRACT_NOT_FOUND", message="Contract not found.")
    elif etype == "PLANT":
        if payload.plant_id is None or any(
            x is not None
            for x in (
                payload.contract_id,
                payload.legal_entity_id,
                payload.internal_sku_code,
                payload.internal_service_code,
            )
        ):
            raise ApiException(
                status_code=422,
                code="INVALID_MASTER_MAPPING_TARGET",
                message="PLANT mapping requires plantId only.",
            )
        target = db.execute(
            select(Plant).where(Plant.organization_id == organization_id, Plant.id == payload.plant_id)
        ).scalar_one_or_none()
        if target is None:
            raise ApiException(status_code=404, code="PLANT_NOT_FOUND", message="Plant not found.")
    elif etype == "LEGAL_ENTITY":
        if payload.legal_entity_id is None or any(
            x is not None
            for x in (
                payload.contract_id,
                payload.plant_id,
                payload.internal_sku_code,
                payload.internal_service_code,
            )
        ):
            raise ApiException(
                status_code=422,
                code="INVALID_MASTER_MAPPING_TARGET",
                message="LEGAL_ENTITY mapping requires legalEntityId only.",
            )
        target = db.execute(
            select(LegalEntity).where(
                LegalEntity.organization_id == organization_id,
                LegalEntity.id == payload.legal_entity_id,
            )
        ).scalar_one_or_none()
        if target is None:
            raise ApiException(
                status_code=404, code="LEGAL_ENTITY_NOT_FOUND", message="Legal entity not found."
            )
    elif etype == "MATERIAL_SKU":
        if not payload.internal_sku_code or any(
            x is not None
            for x in (
                payload.contract_id,
                payload.plant_id,
                payload.legal_entity_id,
                payload.internal_service_code,
            )
        ):
            raise ApiException(
                status_code=422,
                code="INVALID_MASTER_MAPPING_TARGET",
                message="MATERIAL_SKU mapping requires internalSkuCode only.",
            )
    elif etype == "SERVICE_CODE":
        if not payload.internal_service_code or any(
            x is not None
            for x in (
                payload.contract_id,
                payload.plant_id,
                payload.legal_entity_id,
                payload.internal_sku_code,
            )
        ):
            raise ApiException(
                status_code=422,
                code="INVALID_MASTER_MAPPING_TARGET",
                message="SERVICE_CODE mapping requires internalServiceCode only.",
            )

    ext_id = payload.external_entity_id.strip()
    existing = db.execute(
        select(ExternalMasterMapping).where(
            ExternalMasterMapping.organization_id == organization_id,
            ExternalMasterMapping.source_system_id == src.id,
            ExternalMasterMapping.entity_type == etype,
            ExternalMasterMapping.external_entity_id == ext_id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise ApiException(
            status_code=409,
            code="MASTER_MAPPING_EXISTS",
            message=f"{etype} mapping for '{ext_id}' already exists on source '{src.system_code}'.",
        )

    now = datetime.now(timezone.utc)
    meta = dict(payload.raw_metadata or {})
    meta.setdefault("createdById", str(actor.id))
    rec = ExternalMasterMapping(
        organization_id=organization_id,
        source_system_id=src.id,
        entity_type=etype,
        external_entity_id=ext_id,
        external_version=payload.external_version,
        contract_id=payload.contract_id,
        plant_id=payload.plant_id,
        legal_entity_id=payload.legal_entity_id,
        internal_sku_code=payload.internal_sku_code.strip().upper()
        if payload.internal_sku_code
        else None,
        internal_service_code=payload.internal_service_code.strip().upper()
        if payload.internal_service_code
        else None,
        verified=False,
        verified_by_id=None,
        verified_at=None,
        mapping_status="ACTIVE",
        raw_metadata=meta,
    )
    db.add(rec)
    db.flush()

    write_audit_log(
        db,
        organization_id=organization_id,
        actor=actor,
        module="Integrations",
        action="MASTER_MAPPING_CREATED",
        entity_type="ExternalMasterMapping",
        entity_ref=f"{src.system_code}:{etype}:{ext_id}",
        details=f"Registered {etype} mapping '{ext_id}' on {src.system_code}.",
    )
    db.commit()
    set_rls_org_context(db, organization_id)
    db.refresh(rec)
    return rec


def list_ingestion_events(
    db: Session,
    *,
    organization_id: UUID,
    status_filter: Optional[str] = None,
    source_system_id: Optional[UUID] = None,
    trace_id: Optional[str] = None,
    limit: int = 100,
) -> list[IngestionEvent]:
    set_rls_org_context(db, organization_id)
    stmt = (
        select(IngestionEvent)
        .where(IngestionEvent.organization_id == organization_id)
        .order_by(IngestionEvent.received_at.desc())
        .limit(limit)
    )
    if status_filter and status_filter != "ALL":
        stmt = stmt.where(IngestionEvent.processing_status == status_filter.upper())
    if source_system_id is not None:
        stmt = stmt.where(IngestionEvent.source_system_id == source_system_id)
    if trace_id:
        stmt = stmt.where(IngestionEvent.trace_id == trace_id.strip())
    return list(db.execute(stmt).scalars().all())


def get_ingestion_event(
    db: Session,
    *,
    organization_id: UUID,
    event_id: UUID,
) -> IngestionEvent:
    set_rls_org_context(db, organization_id)
    ev = db.execute(
        select(IngestionEvent).where(
            IngestionEvent.organization_id == organization_id,
            IngestionEvent.id == event_id,
        )
    ).scalar_one_or_none()
    if ev is None:
        raise ApiException(
            status_code=404,
            code="INGESTION_EVENT_NOT_FOUND",
            message=f"Ingestion event '{event_id}' not found in your organization.",
        )
    return ev


def list_ingestion_batches(
    db: Session,
    *,
    organization_id: UUID,
    source_system_id: Optional[UUID] = None,
    limit: int = 50,
) -> list[IngestionBatch]:
    set_rls_org_context(db, organization_id)
    stmt = (
        select(IngestionBatch)
        .where(IngestionBatch.organization_id == organization_id)
        .order_by(IngestionBatch.started_at.desc())
        .limit(limit)
    )
    if source_system_id is not None:
        stmt = stmt.where(IngestionBatch.source_system_id == source_system_id)
    return list(db.execute(stmt).scalars().all())


def get_ingestion_batch(
    db: Session,
    *,
    organization_id: UUID,
    batch_id: UUID,
) -> IngestionBatch:
    set_rls_org_context(db, organization_id)
    batch = db.execute(
        select(IngestionBatch).where(
            IngestionBatch.organization_id == organization_id,
            IngestionBatch.id == batch_id,
        )
    ).scalar_one_or_none()
    if batch is None:
        raise ApiException(
            status_code=404,
            code="INGESTION_BATCH_NOT_FOUND",
            message=f"Ingestion batch '{batch_id}' not found in your organization.",
        )
    return batch


def list_source_checkpoints(
    db: Session,
    *,
    organization_id: UUID,
    source_system_id: UUID,
) -> list[SourceSyncCheckpoint]:
    set_rls_org_context(db, organization_id)
    return list(
        db.execute(
            select(SourceSyncCheckpoint)
            .where(
                SourceSyncCheckpoint.organization_id == organization_id,
                SourceSyncCheckpoint.source_system_id == source_system_id,
            )
            .order_by(SourceSyncCheckpoint.source_entity_type.asc())
        )
        .scalars()
        .all()
    )


def get_integrations_health(db: Session, *, organization_id: UUID) -> dict[str, Any]:
    """Return non-secret operational integration runtime health summary for the active tenant."""
    set_rls_org_context(db, organization_id)
    sources = list_source_systems(db, organization_id=organization_id)

    event_counts_rows = db.execute(
        select(IngestionEvent.processing_status, func.count(IngestionEvent.id))
        .where(IngestionEvent.organization_id == organization_id)
        .group_by(IngestionEvent.processing_status)
    ).all()
    event_counts = {str(status): int(cnt) for status, cnt in event_counts_rows}

    open_quarantine_count = int(
        db.execute(
            select(func.count(QuarantinedRecord.id)).where(
                QuarantinedRecord.organization_id == organization_id,
                QuarantinedRecord.resolution_status.in_(("OPEN", "MAPPED_PENDING_REPLAY")),
            )
        ).scalar_one()
    )

    source_reports: list[dict[str, Any]] = []
    for src in sources:
        adapter_status = None
        if src.is_simulated:
            adapter = MockFixtureSourceAdapter()
            hr = adapter.get_health(source_system_id=src.id, system_code=src.system_code)
            adapter_status = {
                "status": hr.status,
                "isSimulated": hr.is_simulated,
                "checkedAt": hr.checked_at.isoformat(),
                "detail": hr.detail,
            }
        source_reports.append(
            {
                "id": str(src.id),
                "systemCode": src.system_code,
                "name": src.name,
                "domainType": src.domain_type,
                "integrationMode": src.integration_mode,
                "isSimulated": src.is_simulated,
                "connectionStatus": src.connection_status,
                "lastSyncAt": src.last_sync_at.isoformat() if src.last_sync_at else None,
                "lastErrorCode": src.last_error_code,
                "adapterHealth": adapter_status,
            }
        )

    return {
        "organizationId": str(organization_id),
        "runtimeMode": "POSTGRESQL_DURABLE_WORKER",
        "sourceCount": len(sources),
        "eventStatusCounts": event_counts,
        "openQuarantineCount": open_quarantine_count,
        "sources": source_reports,
    }
