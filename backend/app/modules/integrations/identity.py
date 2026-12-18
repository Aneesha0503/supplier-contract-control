"""Deterministic Tenant-Scoped Identity Resolution Service (Task 2C.2).

Resolves external vendor, contract, plant, legal-entity, and material/SKU identifiers strictly
within the active organization's RLS scope:
  1. Exact verified mapping -> resolves cleanly.
  2. No mapping -> raises `QuarantineRequiredError("UNMAPPED_SUPPLIER" | ...)` when required.
  3. Multiple plausible mappings -> raises `QuarantineRequiredError("AMBIGUOUS_IDENTITY", ...)`;
     never auto-activates ambiguous mappings.
  4. Never associates cross-tenant entities and never falls back to display-name guessing when
     an external identifier is supplied.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.canonical import ExternalMasterMapping, SourceSystem
from app.models.entities import ExternalEntityMapping


class QuarantineRequiredError(Exception):
    """Typed domain exception signalling that an event must route cleanly to quarantined_records."""

    def __init__(
        self,
        reason_code: str,
        detail: str,
        validation_errors: Optional[list[dict[str, Any]]] = None,
    ) -> None:
        super().__init__(detail)
        self.reason_code = reason_code
        self.detail = detail
        self.validation_errors = validation_errors or [{"code": reason_code, "message": detail}]


@dataclass(frozen=True)
class ResolvedMasterTarget:
    contract_id: Optional[UUID] = None
    plant_id: Optional[UUID] = None
    legal_entity_id: Optional[UUID] = None
    internal_sku_code: Optional[str] = None
    internal_service_code: Optional[str] = None


def _select_verified_active_supplier(
    rows: list[ExternalEntityMapping],
    *,
    vendor_ref: str,
    scope_label: str,
) -> Optional[UUID]:
    """Return supplier_id iff `rows` yield a single distinct verified ACTIVE supplier mapping."""
    if not rows:
        return None

    active_verified = [r for r in rows if r.verified is True and r.mapping_status == "ACTIVE"]
    if active_verified:
        distinct = {r.supplier_id for r in active_verified}
        if len(distinct) == 1:
            return next(iter(distinct))
        raise QuarantineRequiredError(
            "AMBIGUOUS_IDENTITY",
            f"Ambiguous externalVendorId '{vendor_ref}' matches {len(distinct)} suppliers {scope_label}.",
            validation_errors=[
                {
                    "code": "AMBIGUOUS_IDENTITY",
                    "externalVendorId": vendor_ref,
                    "candidateCount": len(distinct),
                    "candidateSupplierIds": sorted(str(sid) for sid in distinct),
                }
            ],
        )

    active_unverified = [r for r in rows if r.mapping_status == "ACTIVE" and r.verified is not True]
    if active_unverified:
        raise QuarantineRequiredError(
            "UNVERIFIED_SUPPLIER_MAPPING",
            (
                f"Supplier mapping for externalVendorId '{vendor_ref}' {scope_label} is not verified; "
                "human verification is required before resolution."
            ),
            validation_errors=[
                {
                    "code": "UNVERIFIED_SUPPLIER_MAPPING",
                    "externalVendorId": vendor_ref,
                    "mappingIds": [str(r.id) for r in active_unverified],
                }
            ],
        )

    raise QuarantineRequiredError(
        "INACTIVE_SUPPLIER_MAPPING",
        (
            f"Supplier mapping for externalVendorId '{vendor_ref}' {scope_label} is inactive "
            f"(statuses: {sorted({r.mapping_status for r in rows})}) and cannot resolve."
        ),
        validation_errors=[
            {
                "code": "INACTIVE_SUPPLIER_MAPPING",
                "externalVendorId": vendor_ref,
                "statuses": sorted({r.mapping_status for r in rows}),
            }
        ],
    )


def resolve_supplier_id(
    db: Session,
    *,
    organization_id: UUID,
    source_system: SourceSystem,
    external_vendor_id: Optional[str],
    required: bool = True,
) -> Optional[UUID]:
    """Resolve internal `suppliers.id` strictly via verified ACTIVE `external_entity_mappings`.

    Unverified and inactive mappings NEVER resolve automatically (Task 2D.4.2 / D-1).
    """
    vendor_ref = (external_vendor_id or "").strip()
    if not vendor_ref:
        if required:
            raise QuarantineRequiredError(
                "UNMAPPED_SUPPLIER",
                "Incoming record is missing required externalVendorId for supplier identity resolution.",
            )
        return None

    # 1. Exact source_system_id match
    exact_rows = list(
        db.execute(
            select(ExternalEntityMapping).where(
                ExternalEntityMapping.organization_id == organization_id,
                ExternalEntityMapping.source_system_id == source_system.id,
                ExternalEntityMapping.external_vendor_id == vendor_ref,
            )
        )
        .scalars()
        .all()
    )
    if exact_rows:
        try:
            resolved = _select_verified_active_supplier(
                exact_rows,
                vendor_ref=vendor_ref,
                scope_label=f"in source '{source_system.system_code}'",
            )
            if resolved is not None:
                return resolved
        except QuarantineRequiredError:
            if required:
                raise
            return None

    # 2. Compatible lookup for Milestone 1 legacy mappings where source_system_id is NULL
    #    (matched strictly within the same organization_id by external_vendor_id,
    #     still requiring verified=True and mapping_status='ACTIVE').
    legacy_rows = list(
        db.execute(
            select(ExternalEntityMapping).where(
                ExternalEntityMapping.organization_id == organization_id,
                ExternalEntityMapping.source_system_id.is_(None),
                ExternalEntityMapping.external_vendor_id == vendor_ref,
            )
        )
        .scalars()
        .all()
    )
    if legacy_rows:
        try:
            resolved = _select_verified_active_supplier(
                legacy_rows,
                vendor_ref=vendor_ref,
                scope_label="in organization",
            )
            if resolved is not None:
                return resolved
        except QuarantineRequiredError:
            if required:
                raise
            return None

    if required:
        raise QuarantineRequiredError(
            "UNMAPPED_SUPPLIER",
            f"No verified supplier mapping exists for externalVendorId '{vendor_ref}' in source '{source_system.system_code}'.",
        )
    return None


def resolve_master_entity(
    db: Session,
    *,
    organization_id: UUID,
    source_system_id: UUID,
    entity_type: str,
    external_entity_id: Optional[str],
    required: bool = False,
) -> Optional[ResolvedMasterTarget]:
    """Resolve non-supplier master entities (`CONTRACT`, `PLANT`, `LEGAL_ENTITY`, `MATERIAL_SKU`, `SERVICE_CODE`).

    Enforces `verified = True` and `mapping_status = 'ACTIVE'` (Task 2D.4.2).
    """
    ext_ref = (external_entity_id or "").strip()
    if not ext_ref:
        if required:
            raise QuarantineRequiredError(
                "UNMAPPED_MASTER_ENTITY",
                f"Missing required external identifier for master entity '{entity_type}'.",
            )
        return None

    rows = list(
        db.execute(
            select(ExternalMasterMapping).where(
                ExternalMasterMapping.organization_id == organization_id,
                ExternalMasterMapping.source_system_id == source_system_id,
                ExternalMasterMapping.entity_type == entity_type,
                ExternalMasterMapping.external_entity_id == ext_ref,
            )
        )
        .scalars()
        .all()
    )

    if len(rows) > 1:
        raise QuarantineRequiredError(
            "AMBIGUOUS_IDENTITY",
            f"Multiple {entity_type} mappings matched externalEntityId '{ext_ref}'.",
        )
    if len(rows) == 1:
        row = rows[0]
        if row.mapping_status != "ACTIVE":
            if required:
                raise QuarantineRequiredError(
                    "INACTIVE_MASTER_MAPPING",
                    f"{entity_type} mapping for '{ext_ref}' is '{row.mapping_status}' and cannot resolve.",
                )
            return None
        if row.verified is not True:
            if required:
                raise QuarantineRequiredError(
                    "UNVERIFIED_MASTER_MAPPING",
                    f"{entity_type} mapping for '{ext_ref}' is not verified and cannot resolve.",
                )
            return None
        return ResolvedMasterTarget(
            contract_id=row.contract_id,
            plant_id=row.plant_id,
            legal_entity_id=row.legal_entity_id,
            internal_sku_code=row.internal_sku_code,
            internal_service_code=row.internal_service_code,
        )

    if required:
        raise QuarantineRequiredError(
            f"UNMAPPED_{entity_type}",
            f"No {entity_type} mapping found for externalEntityId '{ext_ref}'.",
        )
    return None
