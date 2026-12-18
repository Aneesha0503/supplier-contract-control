"""Canonical `SUPPLIER` Entity Ingestion & Lifecycle Pipeline (Task 2D.4.4).

Processes incoming `SUPPLIER` events from the Integration Gateway using strict:
- PostgreSQL `pg_advisory_xact_lock` concurrency serialization per organization.
- Deterministic identity resolution (`external_entity_mappings`, verified ACTIVE only).
- Conservative candidate discovery (`tax_id`, `duns_number`, `code`, `normalized_name`):
  NEVER auto-merges or silently resolves ambiguous suppliers (Decision D-1).
- Authoritative source enforcement (`is_authoritative_supplier_source`):
  non-authoritative systems (QMS/Email/DMS) can NEVER create suppliers or overwrite
  ERP-owned supplier master fields (Decision D-6; zero unrestricted override — D-5).
- Deterministic freshness / stale-update guards returning `STALE_UPDATE_IGNORED` without
  quarantining stale updates while routing equal-timestamp conflicts / uncertain ordering
  to review (Decision D-3).
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.models.canonical import IngestionEvent, QuarantinedRecord, SourceSystem
from app.models.entities import ExternalEntityMapping, LegalEntity, Supplier
from app.modules.integrations.identity import QuarantineRequiredError
from app.modules.integrations.supplier_foundation import (
    acquire_advisory_lock,
    apply_stale_guarded_supplier_update,
    compare_source_freshness,
    extract_supplier_fields_from_payload,
    find_supplier_identity_candidates,
    is_authoritative_supplier_source,
    normalize_supplier_name,
    normalize_supplier_status,
)


def _derive_supplier_code(system_code: str, external_vendor_id: str) -> str:
    """Derive a clean, unique-friendly uppercase supplier code from source system + vendor ID."""
    sys_part = "".join(c if c.isalnum() else "-" for c in system_code.upper()).strip("-")[:12] or "ERP"
    ext_part = "".join(c if c.isalnum() or c == "-" else "-" for c in external_vendor_id.upper()).strip("-")
    raw = f"{sys_part}-{ext_part}" if ext_part else sys_part
    if len(raw) <= 64:
        return raw
    suffix = hashlib.sha256(f"{system_code}:{external_vendor_id}".encode("utf-8")).hexdigest()[:8].upper()
    return f"{raw[:55]}-{suffix}"


def _parse_optional_spend(raw: Any) -> Decimal:
    if raw is None or raw == "":
        return Decimal("0.0000")
    if isinstance(raw, bool):
        raise QuarantineRequiredError(
            "MISSING_REQUIRED_FIELDS",
            "annualContractedSpendUsd must be a valid non-negative decimal.",
        )
    try:
        dec = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError) as exc:
        raise QuarantineRequiredError(
            "MISSING_REQUIRED_FIELDS",
            f"Invalid annualContractedSpendUsd value '{raw}'.",
        ) from exc
    if not dec.is_finite() or dec < Decimal("0"):
        raise QuarantineRequiredError(
            "MISSING_REQUIRED_FIELDS",
            f"annualContractedSpendUsd cannot be negative or non-finite ('{raw}').",
        )
    return dec.quantize(Decimal("0.0001"))


def _resolve_optional_legal_entity(
    db: Session,
    *,
    organization_id: UUID,
    payload: dict[str, Any],
) -> Optional[UUID]:
    le_id_raw = payload.get("legalEntityId")
    le_code_raw = payload.get("legalEntityCode")
    if le_id_raw:
        try:
            le_uuid = UUID(str(le_id_raw))
        except ValueError as exc:
            raise QuarantineRequiredError(
                "MISSING_REQUIRED_FIELDS", f"Invalid legalEntityId UUID '{le_id_raw}'."
            ) from exc
        le = db.execute(
            select(LegalEntity).where(
                LegalEntity.organization_id == organization_id,
                LegalEntity.id == le_uuid,
            )
        ).scalar_one_or_none()
        if le is None:
            raise QuarantineRequiredError(
                "MISSING_PARENT", f"LegalEntity '{le_uuid}' not found in organization."
            )
        return le.id

    if le_code_raw:
        le_code = str(le_code_raw).strip().upper()
        le = db.execute(
            select(LegalEntity).where(
                LegalEntity.organization_id == organization_id,
                LegalEntity.code == le_code,
            )
        ).scalar_one_or_none()
        if le is None:
            raise QuarantineRequiredError(
                "MISSING_PARENT", f"LegalEntity code '{le_code}' not found in organization."
            )
        return le.id
    return None


def _get_authorized_create_new_record(
    db: Session,
    *,
    organization_id: UUID,
    event_id: UUID,
) -> Optional[QuarantinedRecord]:
    """Check if an operator explicitly authorized distinct supplier creation via `CREATE_NEW_AND_REPLAY`."""
    q = (
        db.execute(
            select(QuarantinedRecord).where(
                QuarantinedRecord.organization_id == organization_id,
                QuarantinedRecord.ingestion_event_id == event_id,
                QuarantinedRecord.resolution_status == "MAPPED_PENDING_REPLAY",
            )
        )
        .scalars()
        .first()
    )
    if q is None:
        return None
    for entry in q.validation_errors or []:
        if isinstance(entry, dict) and entry.get("code") == "CREATE_NEW_AUTHORIZED":
            return q
    return None


def persist_supplier_event(
    db: Session,
    *,
    event: IngestionEvent,
    source_system: SourceSystem,
    result_cls: type[Any],
) -> Any:
    """Normalize and persist a `SUPPLIER` ingestion event under strict D-1/D-3/D-5/D-6 safeguards."""
    p = event.raw_payload
    ext_vendor_id = str(p.get("externalVendorId") or event.external_record_id or "").strip()
    if not ext_vendor_id:
        raise QuarantineRequiredError(
            "MISSING_REQUIRED_FIELDS",
            "SUPPLIER event is missing externalVendorId / externalRecordId.",
        )

    # Transaction-scoped concurrency lock prevents concurrent duplicate supplier creation / code races
    acquire_advisory_lock(db, f"{event.organization_id}:SUPPLIER_INGEST")

    # 1. Look up existing mappings strictly in organization + source_system (plus legacy unbound)
    exact_rows = list(
        db.execute(
            select(ExternalEntityMapping).where(
                ExternalEntityMapping.organization_id == event.organization_id,
                ExternalEntityMapping.source_system_id == source_system.id,
                ExternalEntityMapping.external_vendor_id == ext_vendor_id,
            )
        )
        .scalars()
        .all()
    )
    mapping_rows = exact_rows
    if not mapping_rows:
        mapping_rows = list(
            db.execute(
                select(ExternalEntityMapping).where(
                    ExternalEntityMapping.organization_id == event.organization_id,
                    ExternalEntityMapping.source_system_id.is_(None),
                    ExternalEntityMapping.external_vendor_id == ext_vendor_id,
                )
            )
            .scalars()
            .all()
        )

    if mapping_rows:
        distinct_suppliers = {r.supplier_id for r in mapping_rows}
        if len(distinct_suppliers) > 1:
            raise QuarantineRequiredError(
                "AMBIGUOUS_IDENTITY",
                f"Multiple supplier mappings matched externalVendorId '{ext_vendor_id}'.",
                validation_errors=[
                    {"code": "AMBIGUOUS_IDENTITY", "candidateSupplierIds": sorted(str(s) for s in distinct_suppliers)}
                ],
            )
        active_rows = [r for r in mapping_rows if r.mapping_status == "ACTIVE"]
        if not active_rows:
            raise QuarantineRequiredError(
                "INACTIVE_SUPPLIER_MAPPING",
                f"Mapping for externalVendorId '{ext_vendor_id}' on '{source_system.system_code}' is inactive.",
            )
        verified_rows = [r for r in active_rows if r.verified is True]
        if not verified_rows:
            raise QuarantineRequiredError(
                "UNVERIFIED_SUPPLIER_MAPPING",
                f"Supplier mapping for externalVendorId '{ext_vendor_id}' is unverified and cannot resolve.",
            )
        mapping = verified_rows[0]

        supplier = db.execute(
            select(Supplier).where(
                Supplier.organization_id == event.organization_id,
                Supplier.id == mapping.supplier_id,
            )
        ).scalar_one()

        # Prevent silent code-based supplier reassignment
        explicit_code = str(p.get("supplierCode") or p.get("code") or "").strip().upper()
        if explicit_code and explicit_code != supplier.code:
            raise QuarantineRequiredError(
                "CONFLICTING_SUPPLIER_MAPPING",
                (
                    f"externalVendorId '{ext_vendor_id}' is already mapped to supplier '{supplier.code}', "
                    f"cannot silently reassign to '{explicit_code}'."
                ),
            )

        incoming_fields = extract_supplier_fields_from_payload(p)
        evt_upper = event.event_type.upper()
        is_deactivation = evt_upper in ("SUPPLIER_DEACTIVATED", "SUPPLIER_SUSPENDED", "SUPPLIER_BLOCKED")
        if is_deactivation:
            incoming_fields["status"] = "Suspended"

        le_id = _resolve_optional_legal_entity(
            db, organization_id=event.organization_id, payload=p
        )
        if le_id is not None:
            incoming_fields["legal_entity_id"] = le_id

        authoritative = is_authoritative_supplier_source(source_system, mapping)
        if not authoritative:
            # Also enforce D-3 freshness on the non-authoritative mapping watermark itself
            ex_hash = (mapping.raw_metadata or {}).get("_payloadSha256")
            dec = compare_source_freshness(
                existing_version=mapping.external_version,
                existing_updated_at=mapping.source_updated_at,
                existing_payload_sha256=ex_hash,
                incoming_version=event.external_version,
                incoming_updated_at=event.source_occurred_at,
                incoming_payload_sha256=event.payload_sha256,
            )
            if dec.outcome == "REVIEW_REQUIRED":
                raise QuarantineRequiredError(
                    dec.reason_code, dec.detail, validation_errors=dec.validation_errors
                )
            if dec.outcome == "STALE_UPDATE_IGNORED":
                write_audit_log(
                    db,
                    organization_id=event.organization_id,
                    actor=None,
                    module="Suppliers",
                    action="SUPPLIER_STALE_UPDATE_IGNORED",
                    entity_type="Supplier",
                    entity_ref=supplier.code,
                    outcome="Ignored",
                    details=dec.detail,
                    after_state={"processingOutcome": "STALE_UPDATE_IGNORED", "ingestionEventId": str(event.id)},
                )
                return result_cls("SUPPLIER", supplier.id, "STALE_UPDATE_IGNORED", outcome_detail=dec.detail)

        update_res = apply_stale_guarded_supplier_update(
            db,
            supplier=supplier,
            event=event,
            source_system=source_system,
            mapping=mapping,
            incoming_fields=incoming_fields,
        )
        if update_res.outcome == "STALE_UPDATE_IGNORED":
            return result_cls(
                "SUPPLIER",
                supplier.id,
                "STALE_UPDATE_IGNORED",
                outcome_detail=update_res.detail,
            )

        now = datetime.now(timezone.utc)
        if mapping.source_system_id is None:
            mapping.source_system_id = source_system.id
        mapping.external_version = event.external_version or mapping.external_version
        if event.source_occurred_at is not None:
            mapping.source_updated_at = event.source_occurred_at
        mapping.last_matched_at = now
        mapping.raw_metadata = {**p, "_payloadSha256": event.payload_sha256}
        mapping.updated_at = now

        if authoritative and is_deactivation and "status" in update_res.applied_fields:
            meta = dict(supplier.provenance_metadata or {})
            meta["deactivatedFromEventId"] = str(event.id)
            meta["deactivatedAt"] = now.isoformat()
            meta["rawStatus"] = p.get("status") or evt_upper
            supplier.provenance_metadata = meta
            write_audit_log(
                db,
                organization_id=event.organization_id,
                actor=None,
                module="Suppliers",
                action="SUPPLIER_DEACTIVATED_BY_SOURCE",
                entity_type="Supplier",
                entity_ref=supplier.code,
                details=f"Deactivated supplier '{supplier.code}' per authoritative source '{source_system.system_code}'.",
                after_state={"status": supplier.status, "externalEventId": event.external_event_id},
            )

        db.flush()
        return result_cls(
            "SUPPLIER",
            supplier.id,
            update_res.outcome,  # "UPDATED" or "NO_OP"
            unblocks_parent_ref=ext_vendor_id,
        )

    # 2. No existing mapping: non-authoritative sources NEVER create canonical suppliers (D-6)
    legal_name = str(p.get("legalName") or "").strip()
    tax_id = str(p["taxId"]).strip() if p.get("taxId") else None
    duns_number = str(p["dunsNumber"]).strip() if p.get("dunsNumber") else None
    raw_code = str(p.get("supplierCode") or p.get("code") or "").strip().upper() or None

    if not is_authoritative_supplier_source(source_system):
        candidates = find_supplier_identity_candidates(
            db,
            organization_id=event.organization_id,
            legal_name=legal_name or None,
            tax_id=tax_id,
            duns_number=duns_number,
            code=raw_code,
        )
        raise QuarantineRequiredError(
            "UNMAPPED_SUPPLIER_NON_AUTHORITATIVE",
            (
                f"Non-authoritative source '{source_system.system_code}' ({source_system.domain_type}) "
                f"cannot create supplier for externalVendorId '{ext_vendor_id}'."
            ),
            validation_errors=[
                {
                    "code": "UNMAPPED_SUPPLIER_NON_AUTHORITATIVE",
                    "sourceSystemCode": source_system.system_code,
                    "domainType": source_system.domain_type,
                    "candidateCount": len(candidates.candidates),
                    "candidates": candidates.to_validation_errors(),
                }
            ],
        )

    # Authoritative ERP creation requires at least legalName (minimum 2 chars)
    if len(legal_name) < 2:
        raise QuarantineRequiredError(
            "MISSING_REQUIRED_FIELDS",
            "Authoritative SUPPLIER creation requires 'legalName' (at least 2 characters).",
            validation_errors=[{"code": "MISSING_REQUIRED_FIELDS", "missingFields": ["legalName"]}],
        )

    le_id = _resolve_optional_legal_entity(db, organization_id=event.organization_id, payload=p)
    supplier_code = raw_code or _derive_supplier_code(source_system.system_code, ext_vendor_id)
    spend_dec = _parse_optional_spend(p.get("annualContractedSpendUsd"))

    # Check if an operator explicitly authorized distinct supplier creation via CREATE_NEW_AND_REPLAY
    auth_q_rec = _get_authorized_create_new_record(
        db, organization_id=event.organization_id, event_id=event.id
    )

    candidates = find_supplier_identity_candidates(
        db,
        organization_id=event.organization_id,
        legal_name=legal_name,
        tax_id=tax_id,
        duns_number=duns_number,
        code=supplier_code,
    )
    if candidates.has_candidates:
        code_collision = any("CODE" in c.match_reasons for c in candidates.candidates)
        if code_collision:
            raise QuarantineRequiredError(
                "CONFLICTING_SUPPLIER_CODE",
                f"Supplier code '{supplier_code}' already exists in your organization.",
                validation_errors=candidates.to_validation_errors(),
            )
        if auth_q_rec is None:
            id_collision = any("TAX_ID" in c.match_reasons or "DUNS" in c.match_reasons for c in candidates.candidates)
            reason = "CONFLICTING_TAX_ID_OR_DUNS" if id_collision else "AMBIGUOUS_SUPPLIER_MATCH"
            raise QuarantineRequiredError(
                reason,
                (
                    f"Incoming supplier '{legal_name}' ({ext_vendor_id}) matched {len(candidates.candidates)} "
                    "existing candidate(s) and requires human review (no auto-merge)."
                ),
                validation_errors=candidates.to_validation_errors(),
            )

    now = datetime.now(timezone.utc)
    norm_status = normalize_supplier_status(p.get("status")) or "Active"
    if event.event_type.upper() in ("SUPPLIER_DEACTIVATED", "SUPPLIER_SUSPENDED", "SUPPLIER_BLOCKED"):
        norm_status = "Suspended"

    primary_contact = p.get("primaryContact") if isinstance(p.get("primaryContact"), dict) else {}
    plants_served = [str(x) for x in (p.get("plantsServed") or [])] if isinstance(p.get("plantsServed"), list) else []
    iso_certs = (
        [str(x) for x in (p.get("isoCertifications") or [])]
        if isinstance(p.get("isoCertifications"), list)
        else []
    )

    supplier = Supplier(
        organization_id=event.organization_id,
        legal_entity_id=le_id,
        code=supplier_code,
        legal_name=legal_name,
        normalized_name=normalize_supplier_name(legal_name),
        duns_number=duns_number,
        tax_id=tax_id,
        category=str(p["category"]).strip() if p.get("category") else None,
        tier=str(p["tier"]).strip() if p.get("tier") else None,
        status=norm_status,
        risk_level="Low",
        country=str(p["country"]).strip() if p.get("country") else None,
        region=str(p["region"]).strip() if p.get("region") else None,
        headquarters=str(p["headquarters"]).strip() if p.get("headquarters") else None,
        plants_served=plants_served,
        annual_contracted_spend=spend_dec,
        primary_contact=primary_contact,
        account_owner=str(p["accountOwner"]).strip() if p.get("accountOwner") else None,
        iso_certifications=iso_certs,
        notes="",
        monitoring_enabled=True,
        record_origin="INTEGRATED",
        source_system_id=source_system.id,
        external_record_id=ext_vendor_id,
        external_version=event.external_version,
        source_updated_at=event.source_occurred_at,
        last_synced_at=now,
        last_source_payload_sha256=event.payload_sha256,
        sync_status="SYNCED",
        identity_verification_status="VERIFIED",
        candidate_review_status="RESOLVED" if auth_q_rec is not None else "NONE",
        provenance_metadata={
            "createdFromEventId": str(event.id),
            "sourceSystemCode": source_system.system_code,
            "rawStatus": p.get("status"),
            "distinctCreationAuthorizedFromQuarantineId": str(auth_q_rec.id) if auth_q_rec else None,
        },
    )
    db.add(supplier)
    db.flush()

    mapping = ExternalEntityMapping(
        organization_id=event.organization_id,
        supplier_id=supplier.id,
        source_system=source_system.name,
        source_system_id=source_system.id,
        external_vendor_id=ext_vendor_id,
        external_contract_ref=p.get("externalContractRef"),
        business_unit=str(p.get("businessUnit") or "Global"),
        monitoring_enabled=True,
        verified=True,
        verified_at=now,
        mapping_status="ACTIVE",
        is_primary_source=True,
        external_version=event.external_version,
        source_updated_at=event.source_occurred_at,
        raw_metadata={**p, "_payloadSha256": event.payload_sha256},
    )
    db.add(mapping)
    db.flush()

    if auth_q_rec is not None:
        auth_q_rec.resolved_supplier_id = supplier.id

    write_audit_log(
        db,
        organization_id=event.organization_id,
        actor=None,
        module="Suppliers",
        action="SUPPLIER_INGESTED_CREATED",
        entity_type="Supplier",
        entity_ref=supplier.code,
        plant=plants_served[0] if plants_served else "Global",
        details=(
            f"Ingested canonical supplier {supplier.legal_name} ({supplier.code}) from authoritative source "
            f"'{source_system.system_code}' (extVendorId={ext_vendor_id})."
        ),
        after_state={
            "supplierId": str(supplier.id),
            "code": supplier.code,
            "legalName": supplier.legal_name,
            "sourceSystemCode": source_system.system_code,
            "externalVendorId": ext_vendor_id,
            "ingestionEventId": str(event.id),
            "authorizedDistinctFromQuarantine": str(auth_q_rec.id) if auth_q_rec else None,
        },
    )
    db.flush()
    return result_cls("SUPPLIER", supplier.id, "INSERTED", unblocks_parent_ref=ext_vendor_id)
