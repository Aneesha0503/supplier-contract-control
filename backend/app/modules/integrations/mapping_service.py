"""Unified Read Facade & Lifecycle Service for External Mappings (Task 2D.4.4).

Preserves the two underlying PostgreSQL tables (Decision D-2):
- `external_entity_mappings` (supplier-specific, composite FK to `suppliers`)
- `external_master_mappings` (non-supplier entities with exclusive-arc check constraint)

Provides:
- `list_unified_mappings`: unified read projection across both tables with tenant scoping,
  filtering, sorting, and pagination without merging database tables.
- `patch_supplier_mapping`: Verify (with SoD), Deactivate/Deprecate, Set Primary Source,
  or Monitoring config update.
- `patch_master_mapping`: Verify (with SoD), Deactivate/Deprecate, or Set Primary Source,
  preserving exclusive-arc invariants.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.core.database import set_rls_org_context
from app.core.schemas import ApiException
from app.core.security import CurrentUser
from app.models.canonical import ExternalMasterMapping, SourceSystem
from app.models.entities import Contract, ExternalEntityMapping, LegalEntity, Plant, Supplier
from app.modules.integrations.schemas import (
    ExternalEntityMappingPatchRequest,
    ExternalMasterMappingPatchRequest,
)
from app.modules.integrations.supplier_foundation import (
    apply_master_mapping_lifecycle_action,
    deactivate_supplier_mapping,
    set_primary_supplier_mapping,
    verify_supplier_mapping,
)


def serialize_supplier_mapping(
    m: ExternalEntityMapping,
    supplier_name: str,
) -> dict[str, Any]:
    return {
        "id": str(m.id),
        "supplierId": str(m.supplier_id),
        "supplierName": supplier_name,
        "sourceSystem": m.source_system,
        "sourceSystemId": str(m.source_system_id) if m.source_system_id else None,
        "externalVendorId": m.external_vendor_id,
        "externalContractRef": m.external_contract_ref,
        "externalVersion": m.external_version,
        "businessUnit": m.business_unit,
        "monitoringEnabled": m.monitoring_enabled,
        "syncCadence": m.sync_cadence,
        "verified": m.verified,
        "verifiedById": str(m.verified_by_id) if m.verified_by_id else None,
        "verifiedAt": m.verified_at.isoformat() if m.verified_at else None,
        "mappingStatus": m.mapping_status,
        "isPrimarySource": m.is_primary_source,
        "deactivatedAt": m.deactivated_at.isoformat() if m.deactivated_at else None,
        "deactivationReason": m.deactivation_reason,
        "sourceUpdatedAt": m.source_updated_at.isoformat() if m.source_updated_at else None,
        "lastMatchedAt": m.last_matched_at.isoformat(),
    }


def serialize_master_mapping(m: ExternalMasterMapping) -> dict[str, Any]:
    return {
        "id": str(m.id),
        "sourceSystemId": str(m.source_system_id),
        "entityType": m.entity_type,
        "externalEntityId": m.external_entity_id,
        "externalVersion": m.external_version,
        "contractId": str(m.contract_id) if m.contract_id else None,
        "plantId": str(m.plant_id) if m.plant_id else None,
        "legalEntityId": str(m.legal_entity_id) if m.legal_entity_id else None,
        "internalSkuCode": m.internal_sku_code,
        "internalServiceCode": m.internal_service_code,
        "verified": m.verified,
        "verifiedById": str(m.verified_by_id) if m.verified_by_id else None,
        "verifiedAt": m.verified_at.isoformat() if m.verified_at else None,
        "mappingStatus": m.mapping_status,
        "isPrimarySource": m.is_primary_source,
        "deactivatedAt": m.deactivated_at.isoformat() if m.deactivated_at else None,
        "deactivationReason": m.deactivation_reason,
        "sourceUpdatedAt": m.source_updated_at.isoformat() if m.source_updated_at else None,
        "lastMatchedAt": m.last_matched_at.isoformat(),
    }


def patch_supplier_mapping(
    db: Session,
    *,
    organization_id: UUID,
    mapping_id: UUID,
    payload: ExternalEntityMappingPatchRequest,
    actor: CurrentUser,
) -> tuple[ExternalEntityMapping, Supplier]:
    """Execute lifecycle or monitoring update on an `ExternalEntityMapping` within tenant RLS."""
    set_rls_org_context(db, organization_id)
    row = db.execute(
        select(ExternalEntityMapping, Supplier)
        .join(Supplier, ExternalEntityMapping.supplier_id == Supplier.id)
        .where(
            ExternalEntityMapping.organization_id == organization_id,
            ExternalEntityMapping.id == mapping_id,
        )
    ).one_or_none()
    if row is None:
        raise ApiException(
            status_code=404,
            code="MAPPING_NOT_FOUND",
            message=f"Supplier mapping '{mapping_id}' was not found in your organization.",
        )
    mapping, supplier = row

    if payload.action is not None:
        if payload.action == "VERIFY":
            if not actor.has_permission("supplier:verify_mapping"):
                raise ApiException(
                    status_code=403,
                    code="PERMISSION_DENIED",
                    message="Role lacks 'supplier:verify_mapping' permission to verify supplier mappings.",
                )
            verify_supplier_mapping(db, mapping=mapping, actor=actor, note=payload.note or "")
        elif payload.action in ("DEACTIVATE", "DEPRECATE"):
            if not (
                actor.has_permission("supplier:manage_integration_exceptions")
                or actor.has_permission("mapping:edit")
                or actor.has_permission("supplier:verify_mapping")
            ):
                raise ApiException(
                    status_code=403,
                    code="PERMISSION_DENIED",
                    message="Role lacks permission to deactivate or deprecate supplier mappings.",
                )
            target_status = "DEPRECATED" if payload.action == "DEPRECATE" else "INACTIVE"
            deactivate_supplier_mapping(
                db,
                mapping=mapping,
                actor=actor,
                reason=payload.reason or payload.note or "",
                target_status=target_status,
            )
        elif payload.action == "SET_PRIMARY":
            if not (
                actor.has_permission("supplier:verify_mapping")
                or actor.has_permission("mapping:edit")
            ):
                raise ApiException(
                    status_code=403,
                    code="PERMISSION_DENIED",
                    message="Role lacks permission to designate primary supplier source mapping.",
                )
            set_primary_supplier_mapping(db, mapping=mapping, actor=actor, note=payload.note or "")
    else:
        if not actor.has_permission("supplier:configure_monitoring"):
            raise ApiException(
                status_code=403,
                code="PERMISSION_DENIED",
                message="Role lacks 'supplier:configure_monitoring' permission.",
            )
        now = datetime.now(timezone.utc)
        before = {"monitoringEnabled": mapping.monitoring_enabled, "syncCadence": mapping.sync_cadence}
        if payload.monitoring_enabled is not None:
            mapping.monitoring_enabled = payload.monitoring_enabled
        if payload.sync_cadence is not None:
            mapping.sync_cadence = payload.sync_cadence.strip()
        mapping.updated_at = now
        write_audit_log(
            db,
            organization_id=organization_id,
            actor=actor,
            module="Suppliers",
            action="EXTERNAL_ERP_MAPPING_UPDATED",
            entity_type="ExternalEntityMapping",
            entity_ref=f"{mapping.source_system}:{mapping.external_vendor_id}",
            details=f"Updated monitoring preferences for vendor mapping '{mapping.external_vendor_id}'.",
            before_state=before,
            after_state={
                "monitoringEnabled": mapping.monitoring_enabled,
                "syncCadence": mapping.sync_cadence,
            },
        )

    db.commit()
    set_rls_org_context(db, organization_id)
    db.refresh(mapping)
    db.refresh(supplier)
    return mapping, supplier


def patch_master_mapping(
    db: Session,
    *,
    organization_id: UUID,
    mapping_id: UUID,
    payload: ExternalMasterMappingPatchRequest,
    actor: CurrentUser,
) -> ExternalMasterMapping:
    """Execute lifecycle action on an `ExternalMasterMapping` preserving exclusive-arc."""
    set_rls_org_context(db, organization_id)
    rec = db.execute(
        select(ExternalMasterMapping).where(
            ExternalMasterMapping.organization_id == organization_id,
            ExternalMasterMapping.id == mapping_id,
        )
    ).scalar_one_or_none()
    if rec is None:
        raise ApiException(
            status_code=404,
            code="MASTER_MAPPING_NOT_FOUND",
            message=f"Master mapping '{mapping_id}' was not found in your organization.",
        )

    if payload.action == "VERIFY" and not (
        actor.has_permission("mapping:edit") or actor.has_permission("supplier:verify_mapping")
    ):
        raise ApiException(
            status_code=403,
            code="PERMISSION_DENIED",
            message="Role lacks permission to verify master mappings.",
        )

    apply_master_mapping_lifecycle_action(
        db,
        mapping=rec,
        action=payload.action,
        actor=actor,
        reason=payload.reason,
        note=payload.note,
    )
    db.commit()
    set_rls_org_context(db, organization_id)
    db.refresh(rec)
    return rec


def list_unified_mappings(
    db: Session,
    *,
    organization_id: UUID,
    entity_type: Optional[str] = None,
    source_system_id: Optional[UUID] = None,
    mapping_status: Optional[str] = None,
    verified: Optional[bool] = None,
    supplier_id: Optional[UUID] = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    """Unified read facade querying both mapping tables without merging them in PostgreSQL."""
    set_rls_org_context(db, organization_id)

    sources = {
        s.id: s
        for s in db.execute(
            select(SourceSystem).where(SourceSystem.organization_id == organization_id)
        )
        .scalars()
        .all()
    }

    etype_norm = entity_type.strip().upper() if entity_type and entity_type != "ALL" else None
    status_norm = mapping_status.strip().upper() if mapping_status and mapping_status != "ALL" else None

    items: list[dict[str, Any]] = []

    include_supplier = etype_norm in (None, "SUPPLIER")
    include_master = (etype_norm != "SUPPLIER") and (supplier_id is None)

    if include_supplier:
        sup_stmt = (
            select(ExternalEntityMapping, Supplier)
            .join(Supplier, ExternalEntityMapping.supplier_id == Supplier.id)
            .where(ExternalEntityMapping.organization_id == organization_id)
        )
        if source_system_id is not None:
            sup_stmt = sup_stmt.where(ExternalEntityMapping.source_system_id == source_system_id)
        if status_norm is not None:
            sup_stmt = sup_stmt.where(ExternalEntityMapping.mapping_status == status_norm)
        if verified is not None:
            sup_stmt = sup_stmt.where(ExternalEntityMapping.verified.is_(verified))
        if supplier_id is not None:
            sup_stmt = sup_stmt.where(ExternalEntityMapping.supplier_id == supplier_id)

        for m, s in db.execute(sup_stmt).all():
            src = sources.get(m.source_system_id) if m.source_system_id else None
            items.append(
                {
                    "id": str(m.id),
                    "mappingTable": "external_entity_mappings",
                    "entityType": "SUPPLIER",
                    "sourceSystemId": str(m.source_system_id) if m.source_system_id else None,
                    "sourceSystemCode": src.system_code if src else None,
                    "sourceSystemName": src.name if src else m.source_system,
                    "sourceDomainType": src.domain_type if src else None,
                    "externalEntityId": m.external_vendor_id,
                    "externalVersion": m.external_version,
                    "canonicalEntityType": "SUPPLIER",
                    "canonicalEntityId": str(m.supplier_id),
                    "canonicalCode": s.code,
                    "canonicalName": s.legal_name,
                    "mappingStatus": m.mapping_status,
                    "verified": m.verified,
                    "verifiedById": str(m.verified_by_id) if m.verified_by_id else None,
                    "verifiedAt": m.verified_at.isoformat() if m.verified_at else None,
                    "isPrimarySource": m.is_primary_source,
                    "sourceUpdatedAt": m.source_updated_at.isoformat() if m.source_updated_at else None,
                    "lastMatchedAt": m.last_matched_at.isoformat(),
                    "provenance": {
                        "recordOrigin": s.record_origin,
                        "businessUnit": m.business_unit,
                        "monitoringEnabled": m.monitoring_enabled,
                        "syncCadence": m.sync_cadence,
                    },
                }
            )

    if include_master:
        mm_stmt = select(ExternalMasterMapping).where(
            ExternalMasterMapping.organization_id == organization_id
        )
        if etype_norm is not None:
            mm_stmt = mm_stmt.where(ExternalMasterMapping.entity_type == etype_norm)
        if source_system_id is not None:
            mm_stmt = mm_stmt.where(ExternalMasterMapping.source_system_id == source_system_id)
        if status_norm is not None:
            mm_stmt = mm_stmt.where(ExternalMasterMapping.mapping_status == status_norm)
        if verified is not None:
            mm_stmt = mm_stmt.where(ExternalMasterMapping.verified.is_(verified))

        mm_rows = list(db.execute(mm_stmt).scalars().all())
        contract_map = {
            c.id: c
            for c in db.execute(select(Contract).where(Contract.organization_id == organization_id))
            .scalars()
            .all()
        }
        plant_map = {
            p.id: p
            for p in db.execute(select(Plant).where(Plant.organization_id == organization_id))
            .scalars()
            .all()
        }
        le_map = {
            le.id: le
            for le in db.execute(select(LegalEntity).where(LegalEntity.organization_id == organization_id))
            .scalars()
            .all()
        }

        for m in mm_rows:
            src = sources.get(m.source_system_id)
            canonical_id: Optional[str] = None
            canonical_code: Optional[str] = None
            canonical_name: Optional[str] = None
            if m.entity_type == "CONTRACT" and m.contract_id:
                canonical_id = str(m.contract_id)
                ctr = contract_map.get(m.contract_id)
                canonical_code = ctr.contract_number if ctr else None
                canonical_name = ctr.title if ctr else None
            elif m.entity_type == "PLANT" and m.plant_id:
                canonical_id = str(m.plant_id)
                pl = plant_map.get(m.plant_id)
                canonical_code = pl.code if pl else None
                canonical_name = pl.name if pl else None
            elif m.entity_type == "LEGAL_ENTITY" and m.legal_entity_id:
                canonical_id = str(m.legal_entity_id)
                le = le_map.get(m.legal_entity_id)
                canonical_code = le.code if le else None
                canonical_name = le.name if le else None
            elif m.entity_type == "MATERIAL_SKU":
                canonical_code = m.internal_sku_code
                canonical_name = m.internal_sku_code
            elif m.entity_type == "SERVICE_CODE":
                canonical_code = m.internal_service_code
                canonical_name = m.internal_service_code

            items.append(
                {
                    "id": str(m.id),
                    "mappingTable": "external_master_mappings",
                    "entityType": m.entity_type,
                    "sourceSystemId": str(m.source_system_id),
                    "sourceSystemCode": src.system_code if src else None,
                    "sourceSystemName": src.name if src else None,
                    "sourceDomainType": src.domain_type if src else None,
                    "externalEntityId": m.external_entity_id,
                    "externalVersion": m.external_version,
                    "canonicalEntityType": m.entity_type,
                    "canonicalEntityId": canonical_id,
                    "canonicalCode": canonical_code,
                    "canonicalName": canonical_name,
                    "mappingStatus": m.mapping_status,
                    "verified": m.verified,
                    "verifiedById": str(m.verified_by_id) if m.verified_by_id else None,
                    "verifiedAt": m.verified_at.isoformat() if m.verified_at else None,
                    "isPrimarySource": m.is_primary_source,
                    "sourceUpdatedAt": m.source_updated_at.isoformat() if m.source_updated_at else None,
                    "lastMatchedAt": m.last_matched_at.isoformat(),
                    "provenance": {
                        "firstSeenAt": m.first_seen_at.isoformat(),
                    },
                }
            )

    items.sort(key=lambda r: (r["entityType"], r["sourceSystemCode"] or "", r["externalEntityId"]))
    total = len(items)
    paged = items[offset : offset + limit]
    return {
        "items": paged,
        "totalCount": total,
        "limit": limit,
        "offset": offset,
    }
