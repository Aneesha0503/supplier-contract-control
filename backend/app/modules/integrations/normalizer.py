"""Deterministic Normalization & Canonical Persistence Service (Task 2C.2).

Translates raw source event payloads into Task 2B canonical PostgreSQL records:
- Uses Python `Decimal` exclusively (NEVER floating-point math).
- Validates actual ISO-4217 currency membership (`ISO_4217_CURRENCY_SET`):
  * Invalid currency -> quarantines (`INVALID_CURRENCY`).
  * Valid ISO-4217 currency differing from contract currency -> persists faithfully!
- Enforces explicit UOM normalization & conversion without inventing unknown conversion factors
  (`INVALID_UOM` -> quarantine).
- Enforces Task 2B invoice/credit-note/debit-note accounting sign semantics while preserving
  verbatim `source_*` amounts.
- Detects missing parent PO/GRN/Invoice records (`MISSING_PARENT` -> quarantine for replay).
- Does NOT perform payable, hold, recovery, or supplier-breach decisions (belongs to Task 2C.3).
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.models.canonical import (
    ISO_4217_CURRENCY_SET,
    EmailAttachment,
    ExternalMasterMapping,
    GoodsReceipt,
    GoodsReceiptLine,
    IngestionEvent,
    NonConformanceReport,
    PaymentReference,
    PurchaseOrder,
    PurchaseOrderLine,
    QualityInspection,
    SourceSystem,
    SupplierEmailMessage,
    SupplierInvoice,
    SupplierInvoiceLine,
)
from app.models.entities import Contract, Document, ExternalEntityMapping, LegalEntity, Plant, Supplier
from app.models.services import (
    ServiceEntryLine,
    ServiceEntrySheet,
    ServiceMilestone,
    ServiceRateCard,
    ServiceWorkOrder,
)
from app.modules.integrations.identity import (
    QuarantineRequiredError,
    resolve_master_entity,
    resolve_supplier_id,
)
from app.modules.integrations.supplier_foundation import (
    apply_stale_guarded_supplier_update,
    compare_source_freshness,
    extract_supplier_fields_from_payload,
)
from app.modules.integrations.supplier_ingestion import persist_supplier_event
from app.modules.integrations.services_normalizer import (
    persist_service_entry_sheet,
    persist_service_incident,
    persist_service_milestone,
    persist_service_rate_card,
    persist_service_sla_definition,
    persist_service_sla_measurement,
    persist_service_timesheet,
    persist_service_work_order,
)

QTY_QUANT = Decimal("0.0001")
MONEY_QUANT = Decimal("0.0001")
FACTOR_QUANT = Decimal("0.000001")

# Authoritative UN/ECE Rec 20 synonym map (no invented conversion factors)
UOM_SYNONYM_MAP: dict[str, str] = {
    "EA": "EA",
    "EACH": "EA",
    "PC": "EA",
    "PCS": "EA",
    "PCE": "EA",
    "ST": "EA",
    "UNIT": "EA",
    "KG": "KG",
    "KGM": "KG",
    "KILO": "KG",
    "MT": "MT",
    "TNE": "MT",
    "TO": "MT",
    "TONNE": "MT",
    "LB": "LB",
    "LBR": "LB",
    "M": "M",
    "MTR": "M",
    "MM": "MM",
    "MMT": "MM",
    "L": "L",
    "LTR": "L",
    "HR": "HR",
    "HRS": "HR",
    "HUR": "HR",
    "HOUR": "HR",
    "HOURS": "HR",
    "MIN": "MIN",
    "MINUTE": "MIN",
    "MINUTES": "MIN",
    "DAY": "DAY",
    "DAYS": "DAY",
    "WK": "WK",
    "WEEK": "WK",
    "MON": "MON",
    "MO": "MON",
    "MONTH": "MON",
    "VISIT": "VISIT",
    "CALL": "VISIT",
    "DISPATCH": "VISIT",
    "JOB": "JOB",
    "LOT": "JOB",
    "LUMP": "JOB",
    "MILESTONE": "MILESTONE",
    "LOAD": "LOAD",
    "TRIP": "LOAD",
    "SHIPMENT": "LOAD",
    "SQM": "SQM",
    "M2": "SQM",
    "BAR": "BAR",
    "CTR": "CTR",
    "BOX": "BOX",
}

# Exact physical metric/time conversion factors ONLY (never guesses DAY -> HR or BOX -> EA)
EXACT_UOM_CONVERSIONS: dict[tuple[str, str], Decimal] = {
    ("KG", "MT"): Decimal("0.001000"),
    ("MT", "KG"): Decimal("1000.000000"),
    ("MM", "M"): Decimal("0.001000"),
    ("M", "MM"): Decimal("1000.000000"),
    ("HR", "MIN"): Decimal("60.000000"),
}


@dataclass(frozen=True)
class NormalizedPersistenceResult:
    canonical_entity_type: str
    canonical_entity_id: UUID
    action: str  # "INSERTED" | "UPDATED" | "STALE_UPDATE_IGNORED" | "NO_OP"
    unblocks_parent_ref: Optional[str] = None  # e.g., PO number or GRN number that may unblock quarantine
    outcome_detail: Optional[str] = None


def _parse_decimal(value: Any, field_name: str, quant: Decimal = MONEY_QUANT) -> Decimal:
    if value is None or isinstance(value, bool):
        raise QuarantineRequiredError("INVALID_ENVELOPE", f"Missing or invalid decimal field '{field_name}'.")
    try:
        dec = Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise QuarantineRequiredError(
            "INVALID_ENVELOPE", f"Field '{field_name}' is not a valid decimal number."
        ) from exc
    if not dec.is_finite():
        raise QuarantineRequiredError("INVALID_ENVELOPE", f"Field '{field_name}' must be finite.")
    return dec.quantize(quant, rounding=ROUND_HALF_UP)


def _parse_date(value: Any, field_name: str) -> date:
    if not value or not isinstance(value, str):
        raise QuarantineRequiredError("INVALID_ENVELOPE", f"Missing or invalid ISO date field '{field_name}'.")
    try:
        return date.fromisoformat(value.strip()[:10])
    except ValueError as exc:
        raise QuarantineRequiredError("INVALID_ENVELOPE", f"Invalid ISO date for '{field_name}': {value}.") from exc


def _parse_datetime(value: Any, field_name: str) -> datetime:
    if not value or not isinstance(value, str):
        raise QuarantineRequiredError(
            "INVALID_ENVELOPE", f"Missing or invalid ISO timestamp field '{field_name}'."
        )
    try:
        return datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise QuarantineRequiredError(
            "INVALID_ENVELOPE", f"Invalid ISO timestamp for '{field_name}': {value}."
        ) from exc


def normalize_currency(raw_currency: Any) -> tuple[str, str]:
    """Validate actual ISO-4217 currency membership without modifying governance/money policies."""
    if not raw_currency or not isinstance(raw_currency, str):
        raise QuarantineRequiredError("INVALID_CURRENCY", "Missing currency code.")
    source_ccy = raw_currency.strip()
    normalized = source_ccy.upper()
    if normalized not in ISO_4217_CURRENCY_SET:
        raise QuarantineRequiredError(
            "INVALID_CURRENCY",
            f"Currency '{source_ccy}' is not an active ISO-4217 circulating currency code.",
            validation_errors=[{"code": "INVALID_CURRENCY", "field": "currency", "value": source_ccy}],
        )
    return source_ccy, normalized


def normalize_uom(
    raw_uom: Any,
    *,
    target_uom: Optional[str] = None,
    explicit_factor: Any = None,
) -> tuple[str, str, Decimal]:
    """Normalize source UOM to UN/ECE Rec 20 code and validate any cross-UOM conversion."""
    if not raw_uom or not isinstance(raw_uom, str):
        raise QuarantineRequiredError("INVALID_UOM", "Missing required UOM code.")
    source_uom = raw_uom.strip()
    canonical = UOM_SYNONYM_MAP.get(source_uom.upper())
    if canonical is None:
        raise QuarantineRequiredError(
            "INVALID_UOM",
            f"Unrecognized or unconvertible unit of measure '{source_uom}'.",
            validation_errors=[{"code": "INVALID_UOM", "sourceUom": source_uom}],
        )

    factor = Decimal("1.000000")
    if explicit_factor is not None:
        factor = _parse_decimal(explicit_factor, "uomConversionFactor", FACTOR_QUANT)
        if factor <= Decimal("0"):
            raise QuarantineRequiredError("INVALID_UOM", "uomConversionFactor must be positive.")

    if target_uom and canonical != target_uom:
        if explicit_factor is not None:
            return source_uom, target_uom, factor
        exact = EXACT_UOM_CONVERSIONS.get((canonical, target_uom))
        if exact is not None:
            return source_uom, target_uom, exact
        raise QuarantineRequiredError(
            "INVALID_UOM",
            f"Cannot convert UOM '{source_uom}' ({canonical}) to parent UOM '{target_uom}' without an explicit verified conversion factor.",
            validation_errors=[
                {"code": "INVALID_UOM", "sourceUom": source_uom, "normalizedUom": canonical, "targetUom": target_uom}
            ],
        )

    return source_uom, canonical, factor


def normalize_and_persist_event(
    db: Session,
    *,
    event: IngestionEvent,
    source_system: SourceSystem,
) -> NormalizedPersistenceResult:
    """Normalize an immutable `IngestionEvent` payload and idempotently persist canonical entities."""
    etype = event.source_entity_type.upper()
    if etype == "SUPPLIER":
        return persist_supplier_event(
            db,
            event=event,
            source_system=source_system,
            result_cls=NormalizedPersistenceResult,
        )
    if etype == "SUPPLIER_REF":
        return _persist_supplier_ref(db, event, source_system)
    if etype == "MASTER_MAPPING":
        return _persist_master_mapping(db, event, source_system)
    if etype == "PURCHASE_ORDER":
        return _persist_purchase_order(db, event, source_system)
    if etype == "GOODS_RECEIPT":
        return _persist_goods_receipt(db, event, source_system)
    if etype == "QUALITY_INSPECTION":
        return _persist_quality_inspection(db, event, source_system)
    if etype == "NCR":
        return _persist_ncr(db, event, source_system)
    if etype == "SUPPLIER_INVOICE":
        return _persist_supplier_invoice(db, event, source_system)
    if etype == "PAYMENT_REFERENCE":
        return _persist_payment_reference(db, event, source_system)
    if etype == "EMAIL_MESSAGE":
        return _persist_email_message(db, event, source_system)
    if etype == "DOCUMENT":
        return _persist_document(db, event, source_system)
    # Task 2D.2a Services Assurance canonical entity types
    if etype == "SERVICE_RATE_CARD":
        return persist_service_rate_card(
            db,
            event,
            source_system,
            parse_decimal=_parse_decimal,
            parse_date=_parse_date,
            normalize_currency=normalize_currency,
            normalize_uom=normalize_uom,
            result_cls=NormalizedPersistenceResult,
        )
    if etype == "SERVICE_SLA_DEFINITION":
        return persist_service_sla_definition(
            db,
            event,
            source_system,
            parse_decimal=_parse_decimal,
            parse_date=_parse_date,
            normalize_currency=normalize_currency,
            result_cls=NormalizedPersistenceResult,
        )
    if etype == "SERVICE_WORK_ORDER":
        return persist_service_work_order(
            db,
            event,
            source_system,
            parse_decimal=_parse_decimal,
            parse_datetime=_parse_datetime,
            normalize_currency=normalize_currency,
            result_cls=NormalizedPersistenceResult,
        )
    if etype == "SERVICE_MILESTONE":
        return persist_service_milestone(
            db,
            event,
            source_system,
            parse_decimal=_parse_decimal,
            parse_date=_parse_date,
            parse_datetime=_parse_datetime,
            normalize_currency=normalize_currency,
            result_cls=NormalizedPersistenceResult,
        )
    if etype == "SERVICE_ENTRY_SHEET":
        return persist_service_entry_sheet(
            db,
            event,
            source_system,
            parse_decimal=_parse_decimal,
            parse_date=_parse_date,
            parse_datetime=_parse_datetime,
            normalize_currency=normalize_currency,
            normalize_uom=normalize_uom,
            result_cls=NormalizedPersistenceResult,
        )
    if etype == "SERVICE_TIMESHEET":
        return persist_service_timesheet(
            db,
            event,
            source_system,
            parse_decimal=_parse_decimal,
            parse_date=_parse_date,
            parse_datetime=_parse_datetime,
            normalize_uom=normalize_uom,
            result_cls=NormalizedPersistenceResult,
        )
    if etype == "SERVICE_INCIDENT":
        return persist_service_incident(
            db,
            event,
            source_system,
            parse_decimal=_parse_decimal,
            parse_datetime=_parse_datetime,
            result_cls=NormalizedPersistenceResult,
        )
    if etype == "SERVICE_SLA_MEASUREMENT":
        return persist_service_sla_measurement(
            db,
            event,
            source_system,
            parse_decimal=_parse_decimal,
            parse_date=_parse_date,
            result_cls=NormalizedPersistenceResult,
        )
    raise QuarantineRequiredError(
        "INVALID_ENVELOPE", f"Unsupported canonical entity type '{event.source_entity_type}'."
    )


def _persist_supplier_ref(
    db: Session, event: IngestionEvent, source_system: SourceSystem
) -> NormalizedPersistenceResult:
    p = event.raw_payload
    ext_vendor_id = str(p.get("externalVendorId") or event.external_record_id).strip()
    supplier_code = str(p.get("supplierCode") or "").strip().upper()
    if not supplier_code:
        raise QuarantineRequiredError("UNMAPPED_SUPPLIER", "SUPPLIER_REF payload missing supplierCode.")

    supplier = db.execute(
        select(Supplier).where(
            Supplier.organization_id == event.organization_id,
            Supplier.code == supplier_code,
        )
    ).scalar_one_or_none()
    if supplier is None:
        raise QuarantineRequiredError(
            "UNMAPPED_SUPPLIER",
            f"Supplier code '{supplier_code}' not found in organization for externalVendorId '{ext_vendor_id}'.",
        )

    # Scope strictly to this source_system_id first, then compatible legacy rows (source_system_id IS NULL)
    existing = db.execute(
        select(ExternalEntityMapping).where(
            ExternalEntityMapping.organization_id == event.organization_id,
            ExternalEntityMapping.source_system_id == source_system.id,
            ExternalEntityMapping.external_vendor_id == ext_vendor_id,
        )
    ).scalar_one_or_none()
    if existing is None:
        legacy_matches = list(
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
        if len(legacy_matches) == 1:
            existing = legacy_matches[0]
        elif len(legacy_matches) > 1:
            raise QuarantineRequiredError(
                "AMBIGUOUS_IDENTITY",
                f"Multiple legacy mappings found for externalVendorId '{ext_vendor_id}'; manual review required.",
            )

    now = datetime.now(timezone.utc)
    stored_meta = {**p, "_payloadSha256": event.payload_sha256}
    incoming_supplier_fields = extract_supplier_fields_from_payload(p)

    if existing is not None:
        # Never silently reassign an existing vendor mapping to a different canonical supplier (D-1)
        if existing.supplier_id != supplier.id:
            raise QuarantineRequiredError(
                "CONFLICTING_SUPPLIER_MAPPING",
                (
                    f"externalVendorId '{ext_vendor_id}' on source '{source_system.system_code}' is "
                    f"already mapped to a different supplier than '{supplier_code}'."
                ),
            )
        if existing.mapping_status != "ACTIVE":
            raise QuarantineRequiredError(
                "INACTIVE_SUPPLIER_MAPPING",
                (
                    f"Mapping for externalVendorId '{ext_vendor_id}' on source "
                    f"'{source_system.system_code}' is '{existing.mapping_status}'."
                ),
            )

        # D-3: Stale-update check against existing mapping ordering metadata
        existing_hash = (existing.raw_metadata or {}).get("_payloadSha256")
        decision = compare_source_freshness(
            existing_version=existing.external_version,
            existing_updated_at=existing.source_updated_at,
            existing_payload_sha256=existing_hash,
            incoming_version=event.external_version,
            incoming_updated_at=event.source_occurred_at,
            incoming_payload_sha256=event.payload_sha256,
        )
        if decision.outcome == "REVIEW_REQUIRED":
            raise QuarantineRequiredError(
                decision.reason_code,
                decision.detail,
                validation_errors=decision.validation_errors,
            )
        if decision.outcome == "STALE_UPDATE_IGNORED":
            write_audit_log(
                db,
                organization_id=event.organization_id,
                actor=None,
                module="Suppliers",
                action="SUPPLIER_STALE_UPDATE_IGNORED",
                entity_type="ExternalEntityMapping",
                entity_ref=f"{source_system.system_code}:{ext_vendor_id}",
                outcome="Ignored",
                details=decision.detail,
                after_state={
                    "processingOutcome": "STALE_UPDATE_IGNORED",
                    "ingestionEventId": str(event.id),
                    "externalEventId": event.external_event_id,
                    "supplierCode": supplier.code,
                },
            )
            db.flush()
            return NormalizedPersistenceResult(
                "SUPPLIER_REF",
                existing.id,
                "STALE_UPDATE_IGNORED",
                outcome_detail=decision.detail,
            )

        if incoming_supplier_fields and existing.verified:
            sup_res = apply_stale_guarded_supplier_update(
                db,
                supplier=supplier,
                event=event,
                source_system=source_system,
                mapping=existing,
                incoming_fields=incoming_supplier_fields,
            )
            if sup_res.outcome == "STALE_UPDATE_IGNORED":
                db.flush()
                return NormalizedPersistenceResult(
                    "SUPPLIER_REF",
                    existing.id,
                    "STALE_UPDATE_IGNORED",
                    outcome_detail=sup_res.detail,
                )

        existing.source_system_id = source_system.id
        existing.external_version = event.external_version
        existing.source_updated_at = event.source_occurred_at
        existing.last_matched_at = now
        existing.verified = True
        if existing.verified_at is None:
            existing.verified_at = now
        existing.raw_metadata = stored_meta
        existing.updated_at = now
        db.flush()
        return NormalizedPersistenceResult("SUPPLIER_REF", existing.id, "UPDATED")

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
        external_version=event.external_version,
        source_updated_at=event.source_occurred_at,
        raw_metadata=stored_meta,
    )
    db.add(mapping)
    db.flush()

    if incoming_supplier_fields:
        apply_stale_guarded_supplier_update(
            db,
            supplier=supplier,
            event=event,
            source_system=source_system,
            mapping=mapping,
            incoming_fields=incoming_supplier_fields,
        )

    return NormalizedPersistenceResult("SUPPLIER_REF", mapping.id, "INSERTED")


def _persist_master_mapping(
    db: Session, event: IngestionEvent, source_system: SourceSystem
) -> NormalizedPersistenceResult:
    p = event.raw_payload
    entity_type = str(p.get("entityType") or "").strip().upper()
    ext_id = str(p.get("externalEntityId") or event.external_record_id).strip()
    contract_id = plant_id = legal_entity_id = None
    sku_code = None
    service_code = None

    if entity_type == "CONTRACT":
        cnum = str(p.get("contractNumber") or "").strip().upper()
        ctr = db.execute(
            select(Contract).where(
                Contract.organization_id == event.organization_id,
                Contract.contract_number == cnum,
            )
        ).scalar_one_or_none()
        if ctr is None:
            raise QuarantineRequiredError("MISSING_PARENT", f"Contract '{cnum}' not found in organization.")
        contract_id = ctr.id
    elif entity_type == "PLANT":
        pcode = str(p.get("plantCode") or "").strip().upper()
        plant = db.execute(
            select(Plant).where(
                Plant.organization_id == event.organization_id,
                Plant.code == pcode,
            )
        ).scalar_one_or_none()
        if plant is None:
            raise QuarantineRequiredError("MISSING_PARENT", f"Plant '{pcode}' not found in organization.")
        plant_id = plant.id
    elif entity_type == "LEGAL_ENTITY":
        lecode = str(p.get("legalEntityCode") or "").strip().upper()
        le = db.execute(
            select(LegalEntity).where(
                LegalEntity.organization_id == event.organization_id,
                LegalEntity.code == lecode,
            )
        ).scalar_one_or_none()
        if le is None:
            raise QuarantineRequiredError("MISSING_PARENT", f"LegalEntity '{lecode}' not found.")
        legal_entity_id = le.id
    elif entity_type == "MATERIAL_SKU":
        sku_code = str(p.get("internalSkuCode") or "").strip().upper()
        if not sku_code:
            raise QuarantineRequiredError("INVALID_ENVELOPE", "MATERIAL_SKU mapping requires internalSkuCode.")
    elif entity_type == "SERVICE_CODE":
        service_code = str(p.get("internalServiceCode") or "").strip().upper()
        if not service_code:
            raise QuarantineRequiredError("INVALID_ENVELOPE", "SERVICE_CODE mapping requires internalServiceCode.")
    else:
        raise QuarantineRequiredError("INVALID_ENVELOPE", f"Unsupported master entityType '{entity_type}'.")

    existing = db.execute(
        select(ExternalMasterMapping).where(
            ExternalMasterMapping.organization_id == event.organization_id,
            ExternalMasterMapping.source_system_id == source_system.id,
            ExternalMasterMapping.entity_type == entity_type,
            ExternalMasterMapping.external_entity_id == ext_id,
        )
    ).scalar_one_or_none()

    now = datetime.now(timezone.utc)
    if existing is not None:
        existing.contract_id = contract_id
        existing.plant_id = plant_id
        existing.legal_entity_id = legal_entity_id
        existing.internal_sku_code = sku_code
        existing.internal_service_code = service_code
        existing.external_version = event.external_version
        existing.source_updated_at = event.source_occurred_at
        existing.last_matched_at = now
        existing.verified = True
        existing.raw_metadata = p
        db.flush()
        return NormalizedPersistenceResult("MASTER_MAPPING", existing.id, "UPDATED")

    rec = ExternalMasterMapping(
        organization_id=event.organization_id,
        source_system_id=source_system.id,
        entity_type=entity_type,
        external_entity_id=ext_id,
        external_version=event.external_version,
        contract_id=contract_id,
        plant_id=plant_id,
        legal_entity_id=legal_entity_id,
        internal_sku_code=sku_code,
        internal_service_code=service_code,
        verified=True,
        source_updated_at=event.source_occurred_at,
        raw_metadata=p,
    )
    db.add(rec)
    db.flush()
    return NormalizedPersistenceResult("MASTER_MAPPING", rec.id, "INSERTED")


def _persist_purchase_order(
    db: Session, event: IngestionEvent, source_system: SourceSystem
) -> NormalizedPersistenceResult:
    p = event.raw_payload
    supplier_id = resolve_supplier_id(
        db,
        organization_id=event.organization_id,
        source_system=source_system,
        external_vendor_id=p.get("externalVendorId"),
        required=True,
    )
    assert supplier_id is not None

    contract_target = resolve_master_entity(
        db,
        organization_id=event.organization_id,
        source_system_id=source_system.id,
        entity_type="CONTRACT",
        external_entity_id=p.get("externalContractId"),
        required=False,
    )
    plant_target = resolve_master_entity(
        db,
        organization_id=event.organization_id,
        source_system_id=source_system.id,
        entity_type="PLANT",
        external_entity_id=p.get("externalPlantId"),
        required=False,
    )

    po_number = str(p.get("poNumber") or "").strip().upper()
    if not po_number:
        raise QuarantineRequiredError("INVALID_ENVELOPE", "PURCHASE_ORDER payload missing poNumber.")
    src_ccy, norm_ccy = normalize_currency(p.get("currency"))
    source_total = _parse_decimal(p.get("sourceTotalAmount"), "sourceTotalAmount", MONEY_QUANT)
    if source_total < Decimal("0"):
        raise QuarantineRequiredError("INVALID_ENVELOPE", "sourceTotalAmount cannot be negative.")
    order_dt = _parse_date(p.get("orderDate"), "orderDate")
    exp_dt = _parse_date(p["expectedDeliveryDate"], "expectedDeliveryDate") if p.get("expectedDeliveryDate") else None

    # Validate all lines BEFORE writing header so invalid UOM/qty quarantines atomically
    order_category = str(p.get("orderCategory") or "").strip().upper()
    if order_category and order_category not in {"GOODS", "SERVICE", "MIXED"}:
        raise QuarantineRequiredError("INVALID_ENVELOPE", f"Unsupported orderCategory '{order_category}'.")

    normalized_lines: list[dict[str, Any]] = []
    seen_line_types: set[str] = set()
    for raw_line in p.get("lines") or []:
        line_type = str(raw_line.get("lineType") or "GOODS").strip().upper()
        if line_type not in {"GOODS", "SERVICE"}:
            raise QuarantineRequiredError("INVALID_ENVELOPE", f"Unsupported PO lineType '{line_type}'.")
        seen_line_types.add(line_type)
        billing_model = (
            str(raw_line["billingModel"]).strip().upper() if raw_line.get("billingModel") else None
        )
        svc_code = str(raw_line["serviceCode"]).strip().upper() if raw_line.get("serviceCode") else None
        if raw_line.get("externalServiceCode"):
            svc_target = resolve_master_entity(
                db,
                organization_id=event.organization_id,
                source_system_id=source_system.id,
                entity_type="SERVICE_CODE",
                external_entity_id=str(raw_line["externalServiceCode"]),
                required=True,
            )
            assert svc_target is not None and svc_target.internal_service_code is not None
            svc_code = svc_target.internal_service_code
        mat_sku = str(raw_line.get("materialSku") or svc_code or "").strip().upper()
        if not mat_sku:
            raise QuarantineRequiredError(
                "INVALID_ENVELOPE", "PO line requires materialSku (or serviceCode for SERVICE lines)."
            )
        src_uom, norm_uom, uom_factor = normalize_uom(
            raw_line.get("sourceUom") or raw_line.get("uom"),
            explicit_factor=raw_line.get("uomConversionFactor"),
        )
        ordered_qty = _parse_decimal(raw_line.get("orderedQty"), "orderedQty", QTY_QUANT)
        if ordered_qty <= Decimal("0"):
            raise QuarantineRequiredError("INVALID_ENVELOPE", "PO line orderedQty must be positive.")
        unit_price = _parse_decimal(raw_line.get("poUnitPrice"), "poUnitPrice", MONEY_QUANT)
        line_total = _parse_decimal(
            raw_line.get("sourceLineTotal", ordered_qty * unit_price),
            "sourceLineTotal",
            MONEY_QUANT,
        )
        normalized_lines.append(
            {
                "line_number": int(raw_line["lineNumber"]),
                "external_line_id": raw_line.get("externalLineId"),
                "line_type": line_type,
                "billing_model": billing_model,
                "service_code": svc_code,
                "material_sku": mat_sku,
                "material_description": str(raw_line.get("materialDescription") or mat_sku),
                "source_uom": src_uom,
                "uom": norm_uom,
                "uom_conversion_factor": uom_factor,
                "ordered_qty": ordered_qty,
                "po_unit_price": unit_price,
                "source_line_total": line_total,
                "currency": norm_ccy,
                "inspection_required": bool(raw_line.get("inspectionRequired", line_type == "GOODS")),
                "line_status": str(raw_line.get("lineStatus") or "OPEN").upper(),
                "raw_metadata": raw_line,
            }
        )

    if not order_category:
        if seen_line_types == {"SERVICE"}:
            order_category = "SERVICE"
        elif seen_line_types == {"GOODS", "SERVICE"}:
            order_category = "MIXED"
        else:
            order_category = "GOODS"

    existing = db.execute(
        select(PurchaseOrder).where(
            PurchaseOrder.organization_id == event.organization_id,
            PurchaseOrder.source_system_id == source_system.id,
            PurchaseOrder.external_record_id == event.external_record_id,
        )
    ).scalar_one_or_none()

    now = datetime.now(timezone.utc)
    if existing is not None:
        po = existing
        po.supplier_id = supplier_id
        po.contract_id = contract_target.contract_id if contract_target else po.contract_id
        po.plant_id = plant_target.plant_id if plant_target else po.plant_id
        po.po_status = str(p.get("poStatus") or po.po_status).upper()
        po.order_category = order_category
        po.source_currency = src_ccy
        po.currency = norm_ccy
        po.source_total_amount = source_total
        po.expected_delivery_date = exp_dt or po.expected_delivery_date
        po.external_version = event.external_version
        po.source_updated_at = event.source_occurred_at
        po.last_synced_at = now
        po.ingested_event_id = event.id
        po.raw_metadata = p
        action = "UPDATED"
    else:
        po = PurchaseOrder(
            organization_id=event.organization_id,
            supplier_id=supplier_id,
            contract_id=contract_target.contract_id if contract_target else None,
            plant_id=plant_target.plant_id if plant_target else None,
            source_system_id=source_system.id,
            external_record_id=event.external_record_id,
            external_version=event.external_version,
            po_number=po_number,
            po_status=str(p.get("poStatus") or "OPEN").upper(),
            order_category=order_category,
            source_currency=src_ccy,
            currency=norm_ccy,
            source_total_amount=source_total,
            order_date=order_dt,
            expected_delivery_date=exp_dt,
            buyer_name=p.get("buyerName"),
            payment_terms=p.get("paymentTerms"),
            incoterms=p.get("incoterms"),
            source_updated_at=event.source_occurred_at,
            last_synced_at=now,
            ingested_event_id=event.id,
            raw_metadata=p,
        )
        db.add(po)
        action = "INSERTED"
    db.flush()

    for nl in normalized_lines:
        existing_line = db.execute(
            select(PurchaseOrderLine).where(
                PurchaseOrderLine.organization_id == event.organization_id,
                PurchaseOrderLine.purchase_order_id == po.id,
                PurchaseOrderLine.line_number == nl["line_number"],
            )
        ).scalar_one_or_none()
        if existing_line is not None:
            for k, v in nl.items():
                setattr(existing_line, k, v)
        else:
            db.add(PurchaseOrderLine(organization_id=event.organization_id, purchase_order_id=po.id, **nl))
    db.flush()

    return NormalizedPersistenceResult(
        "PURCHASE_ORDER", po.id, action, unblocks_parent_ref=po.po_number
    )


def _persist_goods_receipt(
    db: Session, event: IngestionEvent, source_system: SourceSystem
) -> NormalizedPersistenceResult:
    p = event.raw_payload
    supplier_id = resolve_supplier_id(
        db,
        organization_id=event.organization_id,
        source_system=source_system,
        external_vendor_id=p.get("externalVendorId"),
        required=True,
    )
    assert supplier_id is not None

    po_number = str(p.get("poNumber") or "").strip().upper()
    if not po_number:
        raise QuarantineRequiredError("INVALID_ENVELOPE", "GOODS_RECEIPT payload missing poNumber.")

    po = db.execute(
        select(PurchaseOrder).where(
            PurchaseOrder.organization_id == event.organization_id,
            PurchaseOrder.po_number == po_number,
        )
    ).scalar_one_or_none()
    if po is None:
        # Approved Decision D2: Do not fabricate parent PO; quarantine for replay when PO arrives
        raise QuarantineRequiredError(
            "MISSING_PARENT",
            f"Parent PurchaseOrder '{po_number}' has not been ingested yet; GRN quarantined for replay.",
            validation_errors=[{"code": "MISSING_PARENT", "parentType": "PURCHASE_ORDER", "parentRef": po_number}],
        )

    grn_number = str(p.get("grnNumber") or "").strip().upper()
    if not grn_number:
        raise QuarantineRequiredError("INVALID_ENVELOPE", "GOODS_RECEIPT payload missing grnNumber.")
    receipt_dt = _parse_date(p.get("receiptDate"), "receiptDate")

    plant_target = resolve_master_entity(
        db,
        organization_id=event.organization_id,
        source_system_id=source_system.id,
        entity_type="PLANT",
        external_entity_id=p.get("externalPlantId"),
        required=False,
    )

    po_lines = {
        pl.line_number: pl
        for pl in db.execute(
            select(PurchaseOrderLine).where(
                PurchaseOrderLine.organization_id == event.organization_id,
                PurchaseOrderLine.purchase_order_id == po.id,
            )
        ).scalars().all()
    }

    normalized_lines: list[dict[str, Any]] = []
    for raw_line in p.get("lines") or []:
        po_line_num = int(raw_line.get("poLineNumber", 10))
        po_line = po_lines.get(po_line_num)
        if po_line is None:
            raise QuarantineRequiredError(
                "MISSING_PARENT",
                f"Parent PurchaseOrderLine #{po_line_num} on '{po_number}' not found.",
            )
        src_uom, norm_uom, uom_factor = normalize_uom(
            raw_line.get("sourceUom") or raw_line.get("uom"),
            target_uom=po_line.uom,
            explicit_factor=raw_line.get("uomConversionFactor"),
        )
        raw_qty = _parse_decimal(raw_line.get("receivedQty"), "receivedQty", QTY_QUANT)
        if raw_qty <= Decimal("0"):
            raise QuarantineRequiredError("INVALID_ENVELOPE", "GRN receivedQty must be positive.")
        normalized_qty = (raw_qty * uom_factor).quantize(QTY_QUANT, rounding=ROUND_HALF_UP)
        src_acc = (
            _parse_decimal(raw_line["sourceReportedAcceptedQty"], "sourceReportedAcceptedQty", QTY_QUANT)
            if raw_line.get("sourceReportedAcceptedQty") is not None
            else None
        )
        src_rej = (
            _parse_decimal(raw_line["sourceReportedRejectedQty"], "sourceReportedRejectedQty", QTY_QUANT)
            if raw_line.get("sourceReportedRejectedQty") is not None
            else None
        )
        normalized_lines.append(
            {
                "purchase_order_line_id": po_line.id,
                "line_number": int(raw_line["lineNumber"]),
                "external_line_id": raw_line.get("externalLineId"),
                "material_sku": str(raw_line.get("materialSku") or po_line.material_sku).strip().upper(),
                "source_uom": src_uom,
                "uom": norm_uom,
                "uom_conversion_factor": uom_factor,
                "received_qty": normalized_qty,
                "source_reported_accepted_qty": src_acc,
                "source_reported_rejected_qty": src_rej,
                "lot_batch_number": raw_line.get("lotBatchNumber"),
                "raw_metadata": {**raw_line, "sourceReceivedQty": str(raw_qty)},
            }
        )

    existing = db.execute(
        select(GoodsReceipt).where(
            GoodsReceipt.organization_id == event.organization_id,
            GoodsReceipt.source_system_id == source_system.id,
            GoodsReceipt.external_record_id == event.external_record_id,
        )
    ).scalar_one_or_none()

    now = datetime.now(timezone.utc)
    if existing is not None:
        grn = existing
        grn.receipt_status = str(p.get("receiptStatus") or grn.receipt_status).upper()
        grn.source_inspection_status = str(
            p.get("sourceInspectionStatus") or grn.source_inspection_status
        ).upper()
        grn.external_version = event.external_version
        grn.source_updated_at = event.source_occurred_at
        grn.last_synced_at = now
        grn.ingested_event_id = event.id
        grn.raw_metadata = p
        action = "UPDATED"
    else:
        grn = GoodsReceipt(
            organization_id=event.organization_id,
            supplier_id=supplier_id,
            purchase_order_id=po.id,
            plant_id=plant_target.plant_id if plant_target else po.plant_id,
            source_system_id=source_system.id,
            external_record_id=event.external_record_id,
            external_version=event.external_version,
            grn_number=grn_number,
            po_number_ref=po_number,
            receipt_date=receipt_dt,
            warehouse_dock=p.get("warehouseDock"),
            delivery_note_ref=p.get("deliveryNoteRef"),
            carrier_ref=p.get("carrierRef"),
            receipt_status=str(p.get("receiptStatus") or "POSTED").upper(),
            source_inspection_status=str(p.get("sourceInspectionStatus") or "PENDING_INSPECTION").upper(),
            source_updated_at=event.source_occurred_at,
            last_synced_at=now,
            ingested_event_id=event.id,
            raw_metadata=p,
        )
        db.add(grn)
        action = "INSERTED"
    db.flush()

    for nl in normalized_lines:
        existing_line = db.execute(
            select(GoodsReceiptLine).where(
                GoodsReceiptLine.organization_id == event.organization_id,
                GoodsReceiptLine.goods_receipt_id == grn.id,
                GoodsReceiptLine.line_number == nl["line_number"],
            )
        ).scalar_one_or_none()
        if existing_line is not None:
            for k, v in nl.items():
                setattr(existing_line, k, v)
        else:
            db.add(GoodsReceiptLine(organization_id=event.organization_id, goods_receipt_id=grn.id, **nl))
    db.flush()

    return NormalizedPersistenceResult(
        "GOODS_RECEIPT", grn.id, action, unblocks_parent_ref=grn.grn_number
    )


def _persist_quality_inspection(
    db: Session, event: IngestionEvent, source_system: SourceSystem
) -> NormalizedPersistenceResult:
    p = event.raw_payload
    supplier_id = resolve_supplier_id(
        db,
        organization_id=event.organization_id,
        source_system=source_system,
        external_vendor_id=p.get("externalVendorId"),
        required=True,
    )
    assert supplier_id is not None

    grn_number = str(p.get("grnNumber") or "").strip().upper()
    grn = db.execute(
        select(GoodsReceipt).where(
            GoodsReceipt.organization_id == event.organization_id,
            GoodsReceipt.grn_number == grn_number,
        )
    ).scalar_one_or_none()
    if grn is None:
        raise QuarantineRequiredError(
            "MISSING_PARENT",
            f"Parent GoodsReceipt '{grn_number}' not found for quality inspection.",
            validation_errors=[{"code": "MISSING_PARENT", "parentType": "GOODS_RECEIPT", "parentRef": grn_number}],
        )

    grn_line_id: Optional[UUID] = None
    target_uom: Optional[str] = None
    if p.get("grnLineNumber") is not None:
        grn_line = db.execute(
            select(GoodsReceiptLine).where(
                GoodsReceiptLine.organization_id == event.organization_id,
                GoodsReceiptLine.goods_receipt_id == grn.id,
                GoodsReceiptLine.line_number == int(p["grnLineNumber"]),
            )
        ).scalar_one_or_none()
        if grn_line is None:
            raise QuarantineRequiredError(
                "MISSING_PARENT",
                f"GoodsReceiptLine #{p['grnLineNumber']} on '{grn_number}' not found.",
            )
        grn_line_id = grn_line.id
        target_uom = grn_line.uom

    src_uom, norm_uom, uom_factor = normalize_uom(
        p.get("sourceUom") or p.get("uom") or "EA",
        target_uom=target_uom,
        explicit_factor=p.get("uomConversionFactor"),
    )
    inspected_qty = (_parse_decimal(p.get("inspectedQty"), "inspectedQty", QTY_QUANT) * uom_factor).quantize(
        QTY_QUANT, rounding=ROUND_HALF_UP
    )
    accepted_qty = (_parse_decimal(p.get("acceptedQty", "0"), "acceptedQty", QTY_QUANT) * uom_factor).quantize(
        QTY_QUANT, rounding=ROUND_HALF_UP
    )
    rejected_qty = (_parse_decimal(p.get("rejectedQty", "0"), "rejectedQty", QTY_QUANT) * uom_factor).quantize(
        QTY_QUANT, rounding=ROUND_HALF_UP
    )
    if accepted_qty + rejected_qty > inspected_qty:
        raise QuarantineRequiredError(
            "INVALID_ENVELOPE",
            "Quality inspection acceptedQty + rejectedQty exceeds inspectedQty.",
        )

    supersedes_id: Optional[UUID] = None
    if p.get("supersedesLotNumber"):
        prior = db.execute(
            select(QualityInspection).where(
                QualityInspection.organization_id == event.organization_id,
                QualityInspection.inspection_lot_number == str(p["supersedesLotNumber"]).strip().upper(),
            )
        ).scalar_one_or_none()
        if prior is None:
            raise QuarantineRequiredError(
                "MISSING_PARENT",
                f"Superseded inspection lot '{p['supersedesLotNumber']}' not found.",
            )
        supersedes_id = prior.id
        prior.is_latest = False
        prior.disposition = "SUPERSEDED"

    lot_number = str(p.get("inspectionLotNumber") or "").strip().upper()
    if not lot_number:
        raise QuarantineRequiredError("INVALID_ENVELOPE", "QUALITY_INSPECTION missing inspectionLotNumber.")
    insp_date = _parse_date(p.get("inspectionDate"), "inspectionDate")

    existing = db.execute(
        select(QualityInspection).where(
            QualityInspection.organization_id == event.organization_id,
            QualityInspection.source_system_id == source_system.id,
            QualityInspection.external_record_id == event.external_record_id,
        )
    ).scalar_one_or_none()

    now = datetime.now(timezone.utc)
    if existing is not None:
        existing.inspected_qty = inspected_qty
        existing.accepted_qty = accepted_qty
        existing.rejected_qty = rejected_qty
        existing.disposition = str(p.get("disposition") or existing.disposition).upper()
        existing.last_synced_at = now
        existing.ingested_event_id = event.id
        existing.raw_metadata = p
        db.flush()
        return NormalizedPersistenceResult("QUALITY_INSPECTION", existing.id, "UPDATED")

    rec = QualityInspection(
        organization_id=event.organization_id,
        supplier_id=supplier_id,
        purchase_order_id=grn.purchase_order_id,
        goods_receipt_id=grn.id,
        goods_receipt_line_id=grn_line_id,
        plant_id=grn.plant_id,
        supersedes_inspection_id=supersedes_id,
        source_system_id=source_system.id,
        external_record_id=event.external_record_id,
        external_version=event.external_version,
        inspection_lot_number=lot_number,
        material_sku=str(p.get("materialSku") or "UNKNOWN").strip().upper(),
        source_uom=src_uom,
        uom=norm_uom,
        inspected_qty=inspected_qty,
        accepted_qty=accepted_qty,
        rejected_qty=rejected_qty,
        measured_spec=p.get("measuredSpec"),
        required_spec=p.get("requiredSpec"),
        inspector_name=p.get("inspectorName"),
        inspection_date=insp_date,
        disposition=str(p.get("disposition") or "PENDING_INSPECTION").upper(),
        certificate_ref=p.get("certificateRef"),
        is_latest=True,
        source_updated_at=event.source_occurred_at,
        last_synced_at=now,
        ingested_event_id=event.id,
        raw_metadata=p,
    )
    db.add(rec)
    db.flush()
    return NormalizedPersistenceResult(
        "QUALITY_INSPECTION", rec.id, "INSERTED", unblocks_parent_ref=rec.inspection_lot_number
    )


def _persist_ncr(
    db: Session, event: IngestionEvent, source_system: SourceSystem
) -> NormalizedPersistenceResult:
    p = event.raw_payload
    supplier_id = resolve_supplier_id(
        db,
        organization_id=event.organization_id,
        source_system=source_system,
        external_vendor_id=p.get("externalVendorId"),
        required=True,
    )
    assert supplier_id is not None

    contract_target = resolve_master_entity(
        db,
        organization_id=event.organization_id,
        source_system_id=source_system.id,
        entity_type="CONTRACT",
        external_entity_id=p.get("externalContractId"),
        required=False,
    )
    po_id = grn_id = qms_id = None
    if p.get("poNumber"):
        po = db.execute(
            select(PurchaseOrder).where(
                PurchaseOrder.organization_id == event.organization_id,
                PurchaseOrder.po_number == str(p["poNumber"]).strip().upper(),
            )
        ).scalar_one_or_none()
        po_id = po.id if po else None
    if p.get("grnNumber"):
        grn = db.execute(
            select(GoodsReceipt).where(
                GoodsReceipt.organization_id == event.organization_id,
                GoodsReceipt.grn_number == str(p["grnNumber"]).strip().upper(),
            )
        ).scalar_one_or_none()
        grn_id = grn.id if grn else None
    if p.get("inspectionLotNumber"):
        lot = db.execute(
            select(QualityInspection).where(
                QualityInspection.organization_id == event.organization_id,
                QualityInspection.inspection_lot_number == str(p["inspectionLotNumber"]).strip().upper(),
            )
        ).scalar_one_or_none()
        qms_id = lot.id if lot else None

    src_ccy, norm_ccy = normalize_currency(p.get("currency", "USD"))
    _, norm_uom, _ = normalize_uom(p.get("sourceUom") or p.get("uom") or "EA")
    rejected_qty = _parse_decimal(p.get("rejectedQty"), "rejectedQty", QTY_QUANT)
    scrap_amt = _parse_decimal(p.get("sourceEstimatedScrapAmount", "0"), "sourceEstimatedScrapAmount")
    opened_dt = _parse_date(p.get("openedDate"), "openedDate")
    ncr_num = str(p.get("ncrNumber") or "").strip().upper()
    if not ncr_num:
        raise QuarantineRequiredError("INVALID_ENVELOPE", "NCR payload missing ncrNumber.")

    existing = db.execute(
        select(NonConformanceReport).where(
            NonConformanceReport.organization_id == event.organization_id,
            NonConformanceReport.source_system_id == source_system.id,
            NonConformanceReport.external_record_id == event.external_record_id,
        )
    ).scalar_one_or_none()

    now = datetime.now(timezone.utc)
    if existing is not None:
        existing.ncr_status = str(p.get("ncrStatus") or existing.ncr_status).upper()
        existing.last_synced_at = now
        existing.ingested_event_id = event.id
        existing.raw_metadata = p
        db.flush()
        return NormalizedPersistenceResult("NCR", existing.id, "UPDATED")

    rec = NonConformanceReport(
        organization_id=event.organization_id,
        supplier_id=supplier_id,
        contract_id=contract_target.contract_id if contract_target else None,
        purchase_order_id=po_id,
        goods_receipt_id=grn_id,
        quality_inspection_id=qms_id,
        source_system_id=source_system.id,
        external_record_id=event.external_record_id,
        external_version=event.external_version,
        ncr_number=ncr_num,
        severity=str(p.get("severity") or "HIGH").upper(),
        defect_category=str(p.get("defectCategory") or "Quality Defect"),
        defect_details=str(p.get("defectDetails") or ""),
        uom=norm_uom,
        rejected_qty=rejected_qty,
        source_currency=src_ccy,
        currency=norm_ccy,
        source_estimated_scrap_amount=scrap_amt,
        ncr_status=str(p.get("ncrStatus") or "OPEN").upper(),
        opened_date=opened_dt,
        source_updated_at=event.source_occurred_at,
        last_synced_at=now,
        ingested_event_id=event.id,
        raw_metadata=p,
    )
    db.add(rec)
    db.flush()
    return NormalizedPersistenceResult("NCR", rec.id, "INSERTED")


def _persist_supplier_invoice(
    db: Session, event: IngestionEvent, source_system: SourceSystem
) -> NormalizedPersistenceResult:
    p = event.raw_payload
    supplier_id = resolve_supplier_id(
        db,
        organization_id=event.organization_id,
        source_system=source_system,
        external_vendor_id=p.get("externalVendorId"),
        required=True,
    )
    assert supplier_id is not None

    contract_target = resolve_master_entity(
        db,
        organization_id=event.organization_id,
        source_system_id=source_system.id,
        entity_type="CONTRACT",
        external_entity_id=p.get("externalContractId"),
        required=False,
    )

    doc_type = str(p.get("documentType") or "INVOICE").strip().upper()
    if doc_type not in {"INVOICE", "CREDIT_NOTE", "DEBIT_NOTE"}:
        raise QuarantineRequiredError("INVALID_ENVELOPE", f"Unsupported invoice documentType '{doc_type}'.")

    # Actual ISO-4217 validation: invalid -> quarantine; valid differing from contract -> persist faithfully!
    src_ccy, norm_ccy = normalize_currency(p.get("currency"))

    # Verbatim source amounts (NEVER altered or forced to balance)
    src_subtotal = _parse_decimal(p.get("sourceSubtotalAmount"), "sourceSubtotalAmount")
    src_tax = _parse_decimal(p.get("sourceTaxAmount", "0"), "sourceTaxAmount")
    src_total = _parse_decimal(p.get("sourceTotalAmount"), "sourceTotalAmount")
    rounding_adj = _parse_decimal(p.get("roundingAdjustmentAmount", "0"), "roundingAdjustmentAmount")

    # Normalized Task 2B sign convention: CREDIT_NOTE <= 0; INVOICE / DEBIT_NOTE >= 0
    sign = Decimal("-1") if doc_type == "CREDIT_NOTE" else Decimal("1")
    signed_subtotal = (abs(src_subtotal) * sign).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
    signed_tax = (abs(src_tax) * sign).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
    signed_total = (abs(src_total) * sign).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)

    if signed_total != signed_subtotal + signed_tax + rounding_adj:
        raise QuarantineRequiredError(
            "INVALID_ENVELOPE",
            (
                f"Invoice header balance mismatch: signed_total ({signed_total}) != "
                f"signed_subtotal ({signed_subtotal}) + signed_tax ({signed_tax}) + rounding ({rounding_adj})."
            ),
        )

    po_id: Optional[UUID] = None
    po_lines_by_num: dict[int, PurchaseOrderLine] = {}
    if p.get("poNumber"):
        po_num = str(p["poNumber"]).strip().upper()
        po = db.execute(
            select(PurchaseOrder).where(
                PurchaseOrder.organization_id == event.organization_id,
                PurchaseOrder.po_number == po_num,
            )
        ).scalar_one_or_none()
        if po is None:
            raise QuarantineRequiredError(
                "MISSING_PARENT",
                f"Parent PurchaseOrder '{po_num}' not found for invoice.",
                validation_errors=[{"code": "MISSING_PARENT", "parentType": "PURCHASE_ORDER", "parentRef": po_num}],
            )
        po_id = po.id
        po_lines_by_num = {
            pl.line_number: pl
            for pl in db.execute(
                select(PurchaseOrderLine).where(
                    PurchaseOrderLine.organization_id == event.organization_id,
                    PurchaseOrderLine.purchase_order_id == po.id,
                )
            ).scalars().all()
        }

    related_invoice_id: Optional[UUID] = None
    if p.get("relatedInvoiceExternalId"):
        if doc_type == "INVOICE":
            raise QuarantineRequiredError(
                "INVALID_ENVELOPE", "Standard INVOICE cannot reference relatedInvoiceExternalId."
            )
        rel_ext = str(p["relatedInvoiceExternalId"]).strip()
        rel_inv = db.execute(
            select(SupplierInvoice).where(
                SupplierInvoice.organization_id == event.organization_id,
                SupplierInvoice.source_system_id == source_system.id,
                SupplierInvoice.external_record_id == rel_ext,
            )
        ).scalar_one_or_none()
        if rel_inv is None:
            raise QuarantineRequiredError(
                "MISSING_PARENT",
                f"Referenced parent invoice '{rel_ext}' has not been ingested yet.",
            )
        if rel_inv.document_type != "INVOICE" or rel_inv.supplier_id != supplier_id or rel_inv.currency != norm_ccy:
            raise QuarantineRequiredError(
                "INVALID_ENVELOPE",
                "relatedInvoice must be a standard INVOICE belonging to the same supplier and currency.",
            )
        related_invoice_id = rel_inv.id

    inv_num = str(p.get("invoiceNumber") or "").strip().upper()
    if not inv_num:
        raise QuarantineRequiredError("INVALID_ENVELOPE", "SUPPLIER_INVOICE missing invoiceNumber.")
    inv_date = _parse_date(p.get("invoiceDate"), "invoiceDate")
    due_date = _parse_date(p["dueDate"], "dueDate") if p.get("dueDate") else None
    svc_period_start = _parse_date(p["servicePeriodStart"], "servicePeriodStart") if p.get("servicePeriodStart") else None
    svc_period_end = _parse_date(p["servicePeriodEnd"], "servicePeriodEnd") if p.get("servicePeriodEnd") else None
    if svc_period_start and svc_period_end and svc_period_end < svc_period_start:
        raise QuarantineRequiredError("INVALID_ENVELOPE", "servicePeriodEnd cannot precede servicePeriodStart.")

    work_order_id: Optional[UUID] = None
    if p.get("workOrderNumber"):
        wo_num = str(p["workOrderNumber"]).strip().upper()
        wo = db.execute(
            select(ServiceWorkOrder).where(
                ServiceWorkOrder.organization_id == event.organization_id,
                ServiceWorkOrder.work_order_number == wo_num,
            )
        ).scalar_one_or_none()
        if wo is None:
            raise QuarantineRequiredError(
                "MISSING_PARENT",
                f"Parent ServiceWorkOrder '{wo_num}' not found for invoice.",
                validation_errors=[
                    {"code": "MISSING_PARENT", "parentType": "SERVICE_WORK_ORDER", "parentRef": wo_num}
                ],
            )
        work_order_id = wo.id

    service_entry_sheet_id: Optional[UUID] = None
    ses_lines_by_num: dict[int, ServiceEntryLine] = {}
    if p.get("sesNumber"):
        ses_num = str(p["sesNumber"]).strip().upper()
        ses = db.execute(
            select(ServiceEntrySheet).where(
                ServiceEntrySheet.organization_id == event.organization_id,
                ServiceEntrySheet.ses_number == ses_num,
            )
        ).scalar_one_or_none()
        if ses is None:
            raise QuarantineRequiredError(
                "MISSING_PARENT",
                f"Parent ServiceEntrySheet '{ses_num}' not found for invoice.",
                validation_errors=[
                    {"code": "MISSING_PARENT", "parentType": "SERVICE_ENTRY_SHEET", "parentRef": ses_num}
                ],
            )
        service_entry_sheet_id = ses.id
        ses_lines_by_num = {
            sl.line_number: sl
            for sl in db.execute(
                select(ServiceEntryLine).where(
                    ServiceEntryLine.organization_id == event.organization_id,
                    ServiceEntryLine.service_entry_sheet_id == ses.id,
                )
            ).scalars().all()
        }

    # Validate lines before persisting header
    normalized_lines: list[dict[str, Any]] = []
    for raw_line in p.get("lines") or []:
        po_line_id: Optional[UUID] = None
        target_uom: Optional[str] = None
        if raw_line.get("poLineNumber") is not None and po_lines_by_num:
            pl = po_lines_by_num.get(int(raw_line["poLineNumber"]))
            if pl is None:
                raise QuarantineRequiredError(
                    "MISSING_PARENT", f"Referenced PO line #{raw_line['poLineNumber']} not found."
                )
            po_line_id = pl.id
            target_uom = pl.uom

        grn_line_id: Optional[UUID] = None
        if raw_line.get("grnNumber") and raw_line.get("grnLineNumber") is not None:
            grn = db.execute(
                select(GoodsReceipt).where(
                    GoodsReceipt.organization_id == event.organization_id,
                    GoodsReceipt.grn_number == str(raw_line["grnNumber"]).strip().upper(),
                )
            ).scalar_one_or_none()
            if grn is not None:
                gl = db.execute(
                    select(GoodsReceiptLine).where(
                        GoodsReceiptLine.organization_id == event.organization_id,
                        GoodsReceiptLine.goods_receipt_id == grn.id,
                        GoodsReceiptLine.line_number == int(raw_line["grnLineNumber"]),
                    )
                ).scalar_one_or_none()
                grn_line_id = gl.id if gl else None

        service_entry_line_id: Optional[UUID] = None
        if raw_line.get("sesLineNumber") is not None:
            if raw_line.get("sesNumber"):
                line_ses = db.execute(
                    select(ServiceEntrySheet).where(
                        ServiceEntrySheet.organization_id == event.organization_id,
                        ServiceEntrySheet.ses_number == str(raw_line["sesNumber"]).strip().upper(),
                    )
                ).scalar_one_or_none()
                if line_ses is None:
                    raise QuarantineRequiredError(
                        "MISSING_PARENT", f"Referenced SES '{raw_line['sesNumber']}' not found."
                    )
                sl = db.execute(
                    select(ServiceEntryLine).where(
                        ServiceEntryLine.organization_id == event.organization_id,
                        ServiceEntryLine.service_entry_sheet_id == line_ses.id,
                        ServiceEntryLine.line_number == int(raw_line["sesLineNumber"]),
                    )
                ).scalar_one_or_none()
            else:
                sl = ses_lines_by_num.get(int(raw_line["sesLineNumber"]))
            if sl is None:
                raise QuarantineRequiredError(
                    "MISSING_PARENT", f"Referenced SES line #{raw_line['sesLineNumber']} not found."
                )
            service_entry_line_id = sl.id
            if target_uom is None:
                target_uom = sl.uom

        milestone_id: Optional[UUID] = None
        if raw_line.get("milestoneCode"):
            ms = db.execute(
                select(ServiceMilestone).where(
                    ServiceMilestone.organization_id == event.organization_id,
                    ServiceMilestone.milestone_code == str(raw_line["milestoneCode"]).strip().upper(),
                )
            ).scalars().first()
            if ms is None:
                raise QuarantineRequiredError(
                    "MISSING_PARENT", f"Referenced milestone '{raw_line['milestoneCode']}' not found."
                )
            milestone_id = ms.id

        rate_card_id: Optional[UUID] = None
        if raw_line.get("rateCardCode"):
            rc = db.execute(
                select(ServiceRateCard).where(
                    ServiceRateCard.organization_id == event.organization_id,
                    ServiceRateCard.rate_card_code == str(raw_line["rateCardCode"]).strip().upper(),
                )
            ).scalars().first()
            rate_card_id = rc.id if rc else None

        src_uom = norm_uom = None
        uom_factor = Decimal("1.000000")
        if raw_line.get("sourceUom") or raw_line.get("uom"):
            src_uom, norm_uom, uom_factor = normalize_uom(
                raw_line.get("sourceUom") or raw_line.get("uom"),
                target_uom=target_uom,
                explicit_factor=raw_line.get("uomConversionFactor"),
            )

        raw_qty = _parse_decimal(raw_line.get("billedQty", "0"), "billedQty", QTY_QUANT)
        if raw_qty < Decimal("0"):
            raise QuarantineRequiredError("INVALID_ENVELOPE", "billedQty must be non-negative.")
        norm_qty = (raw_qty * uom_factor).quantize(QTY_QUANT, rounding=ROUND_HALF_UP)
        unit_price = _parse_decimal(raw_line.get("billedUnitPrice", "0"), "billedUnitPrice", MONEY_QUANT)
        src_l_sub = _parse_decimal(raw_line.get("sourceLineSubtotal"), "sourceLineSubtotal")
        src_l_tax = _parse_decimal(raw_line.get("sourceTaxAmount", "0"), "sourceTaxAmount")
        src_l_tot = _parse_decimal(raw_line.get("sourceLineTotal"), "sourceLineTotal")

        s_l_sub = (abs(src_l_sub) * sign).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
        s_l_tax = (abs(src_l_tax) * sign).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
        s_l_tot = (abs(src_l_tot) * sign).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
        if s_l_tot != s_l_sub + s_l_tax:
            raise QuarantineRequiredError("INVALID_ENVELOPE", "Invoice line subtotal + tax != total.")

        tax_rate = (
            _parse_decimal(raw_line["taxRatePct"], "taxRatePct", Decimal("0.0001"))
            if raw_line.get("taxRatePct") is not None
            else None
        )
        normalized_lines.append(
            {
                "purchase_order_line_id": po_line_id,
                "goods_receipt_line_id": grn_line_id,
                "service_entry_line_id": service_entry_line_id,
                "milestone_id": milestone_id,
                "rate_card_id": rate_card_id,
                "line_number": int(raw_line["lineNumber"]),
                "external_line_id": raw_line.get("externalLineId"),
                "charge_type": str(raw_line.get("chargeType") or "GOODS").upper(),
                "material_sku": str(raw_line["materialSku"]).strip().upper()
                if raw_line.get("materialSku")
                else None,
                "description": str(raw_line.get("description") or "Invoice Line"),
                "source_uom": src_uom,
                "uom": norm_uom,
                "uom_conversion_factor": uom_factor,
                "billed_qty": norm_qty,
                "billed_unit_price": unit_price,
                "tax_code": raw_line.get("taxCode"),
                "tax_rate_pct": tax_rate,
                "source_line_subtotal": src_l_sub,
                "source_tax_amount": src_l_tax,
                "source_line_total": src_l_tot,
                "signed_line_subtotal": s_l_sub,
                "signed_tax_amount": s_l_tax,
                "signed_line_total": s_l_tot,
                "raw_metadata": {**raw_line, "sourceBilledQty": str(raw_qty)},
            }
        )

    invoice_domain = str(p.get("invoiceDomain") or "").strip().upper()
    if invoice_domain and invoice_domain not in {"GOODS", "SERVICE", "MIXED"}:
        raise QuarantineRequiredError("INVALID_ENVELOPE", f"Unsupported invoiceDomain '{invoice_domain}'.")
    if not invoice_domain:
        charge_types = {nl["charge_type"] for nl in normalized_lines}
        has_svc = "SERVICE" in charge_types or work_order_id is not None or service_entry_sheet_id is not None
        has_goods = "GOODS" in charge_types
        if has_svc and has_goods:
            invoice_domain = "MIXED"
        elif has_svc:
            invoice_domain = "SERVICE"
        else:
            invoice_domain = "GOODS"

    dup_fp = hashlib.sha256(
        f"{supplier_id}:{inv_num}:{doc_type}:{inv_date.isoformat()}:{norm_ccy}:{signed_total}".encode("utf-8")
    ).hexdigest()

    existing = db.execute(
        select(SupplierInvoice).where(
            SupplierInvoice.organization_id == event.organization_id,
            SupplierInvoice.source_system_id == source_system.id,
            SupplierInvoice.external_record_id == event.external_record_id,
        )
    ).scalar_one_or_none()

    now = datetime.now(timezone.utc)
    if existing is not None:
        inv = existing
        inv.purchase_order_id = po_id or inv.purchase_order_id
        inv.work_order_id = work_order_id or inv.work_order_id
        inv.service_entry_sheet_id = service_entry_sheet_id or inv.service_entry_sheet_id
        inv.invoice_domain = invoice_domain
        inv.service_period_start = svc_period_start or inv.service_period_start
        inv.service_period_end = svc_period_end or inv.service_period_end
        inv.source_subtotal_amount = src_subtotal
        inv.source_tax_amount = src_tax
        inv.source_total_amount = src_total
        inv.signed_subtotal_amount = signed_subtotal
        inv.signed_tax_amount = signed_tax
        inv.rounding_adjustment_amount = rounding_adj
        inv.signed_total_amount = signed_total
        inv.duplicate_fingerprint = dup_fp
        inv.last_synced_at = now
        inv.ingested_event_id = event.id
        inv.raw_metadata = p
        action = "UPDATED"
    else:
        inv = SupplierInvoice(
            organization_id=event.organization_id,
            supplier_id=supplier_id,
            contract_id=contract_target.contract_id if contract_target else None,
            purchase_order_id=po_id,
            work_order_id=work_order_id,
            service_entry_sheet_id=service_entry_sheet_id,
            related_invoice_id=related_invoice_id,
            source_system_id=source_system.id,
            external_record_id=event.external_record_id,
            external_version=event.external_version,
            invoice_number=inv_num,
            document_type=doc_type,
            invoice_domain=invoice_domain,
            po_number_ref=str(p["poNumber"]).strip().upper() if p.get("poNumber") else None,
            grn_number_ref=str(p["grnNumber"]).strip().upper() if p.get("grnNumber") else None,
            service_period_start=svc_period_start,
            service_period_end=svc_period_end,
            invoice_date=inv_date,
            due_date=due_date,
            source_currency=src_ccy,
            source_subtotal_amount=src_subtotal,
            source_tax_amount=src_tax,
            source_total_amount=src_total,
            currency=norm_ccy,
            signed_subtotal_amount=signed_subtotal,
            signed_tax_amount=signed_tax,
            rounding_adjustment_amount=rounding_adj,
            signed_total_amount=signed_total,
            source_invoice_status=str(p.get("sourceInvoiceStatus") or "POSTED").upper(),
            source_payment_status=str(p.get("sourcePaymentStatus") or "UNPAID").upper(),
            duplicate_fingerprint=dup_fp,
            source_updated_at=event.source_occurred_at,
            last_synced_at=now,
            ingested_event_id=event.id,
            raw_metadata=p,
        )
        db.add(inv)
        action = "INSERTED"
    db.flush()

    for nl in normalized_lines:
        existing_line = db.execute(
            select(SupplierInvoiceLine).where(
                SupplierInvoiceLine.organization_id == event.organization_id,
                SupplierInvoiceLine.invoice_id == inv.id,
                SupplierInvoiceLine.line_number == nl["line_number"],
            )
        ).scalar_one_or_none()
        if existing_line is not None:
            for k, v in nl.items():
                setattr(existing_line, k, v)
        else:
            db.add(SupplierInvoiceLine(organization_id=event.organization_id, invoice_id=inv.id, **nl))
    db.flush()

    return NormalizedPersistenceResult(
        "SUPPLIER_INVOICE", inv.id, action, unblocks_parent_ref=event.external_record_id
    )


def _persist_payment_reference(
    db: Session, event: IngestionEvent, source_system: SourceSystem
) -> NormalizedPersistenceResult:
    p = event.raw_payload
    supplier_id = resolve_supplier_id(
        db,
        organization_id=event.organization_id,
        source_system=source_system,
        external_vendor_id=p.get("externalVendorId"),
        required=True,
    )
    assert supplier_id is not None

    src_ccy, norm_ccy = normalize_currency(p.get("currency", "USD"))
    paid_amt = _parse_decimal(p.get("paidAmount"), "paidAmount")
    if paid_amt < Decimal("0"):
        raise QuarantineRequiredError("INVALID_ENVELOPE", "paidAmount cannot be negative.")
    invoice_id: Optional[UUID] = None
    if p.get("invoiceExternalId"):
        inv = db.execute(
            select(SupplierInvoice).where(
                SupplierInvoice.organization_id == event.organization_id,
                SupplierInvoice.source_system_id == source_system.id,
                SupplierInvoice.external_record_id == str(p["invoiceExternalId"]).strip(),
            )
        ).scalar_one_or_none()
        invoice_id = inv.id if inv else None

    existing = db.execute(
        select(PaymentReference).where(
            PaymentReference.organization_id == event.organization_id,
            PaymentReference.source_system_id == source_system.id,
            PaymentReference.external_record_id == event.external_record_id,
        )
    ).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if existing is not None:
        existing.paid_amount = paid_amt
        existing.payment_status = str(p.get("paymentStatus") or existing.payment_status).upper()
        existing.last_synced_at = now
        existing.ingested_event_id = event.id
        existing.raw_metadata = p
        db.flush()
        return NormalizedPersistenceResult("PAYMENT_REFERENCE", existing.id, "UPDATED")

    rec = PaymentReference(
        organization_id=event.organization_id,
        supplier_id=supplier_id,
        invoice_id=invoice_id,
        source_system_id=source_system.id,
        external_record_id=event.external_record_id,
        external_version=event.external_version,
        payment_ref=str(p.get("paymentRef") or event.external_record_id).strip(),
        payment_date=_parse_date(p["paymentDate"], "paymentDate") if p.get("paymentDate") else None,
        source_currency=src_ccy,
        currency=norm_ccy,
        paid_amount=paid_amt,
        payment_method=str(p.get("paymentMethod") or "ACH").upper(),
        payment_status=str(p.get("paymentStatus") or "SCHEDULED").upper(),
        bank_reference=p.get("bankReference"),
        source_updated_at=event.source_occurred_at,
        last_synced_at=now,
        ingested_event_id=event.id,
        raw_metadata=p,
    )
    db.add(rec)
    db.flush()
    return NormalizedPersistenceResult("PAYMENT_REFERENCE", rec.id, "INSERTED")


def _persist_email_message(
    db: Session, event: IngestionEvent, source_system: SourceSystem
) -> NormalizedPersistenceResult:
    p = event.raw_payload
    supplier_id = resolve_supplier_id(
        db,
        organization_id=event.organization_id,
        source_system=source_system,
        external_vendor_id=p.get("externalVendorId"),
        required=False,
    )
    contract_target = resolve_master_entity(
        db,
        organization_id=event.organization_id,
        source_system_id=source_system.id,
        entity_type="CONTRACT",
        external_entity_id=p.get("externalContractId"),
        required=False,
    )
    po_id: Optional[UUID] = None
    if p.get("poNumber"):
        po = db.execute(
            select(PurchaseOrder).where(
                PurchaseOrder.organization_id == event.organization_id,
                PurchaseOrder.po_number == str(p["poNumber"]).strip().upper(),
            )
        ).scalar_one_or_none()
        po_id = po.id if po else None

    sent_at = _parse_datetime(p.get("sentAt"), "sentAt")
    email_code = str(p.get("emailCode") or f"EMAIL-{event.id.hex[:8].upper()}").strip().upper()

    existing = db.execute(
        select(SupplierEmailMessage).where(
            SupplierEmailMessage.organization_id == event.organization_id,
            SupplierEmailMessage.source_system_id == source_system.id,
            SupplierEmailMessage.external_record_id == event.external_record_id,
        )
    ).scalar_one_or_none()

    now = datetime.now(timezone.utc)
    if existing is not None:
        msg = existing
        msg.evidence_relation = str(p.get("evidenceRelation") or msg.evidence_relation).upper()
        msg.last_synced_at = now
        msg.ingested_event_id = event.id
        msg.raw_metadata = p
        action = "UPDATED"
    else:
        msg = SupplierEmailMessage(
            organization_id=event.organization_id,
            supplier_id=supplier_id,
            contract_id=contract_target.contract_id if contract_target else None,
            purchase_order_id=po_id,
            source_system_id=source_system.id,
            external_record_id=event.external_record_id,
            external_version=event.external_version,
            email_code=email_code,
            external_thread_id=str(p.get("externalThreadId") or event.external_record_id),
            in_reply_to_ref=p.get("inReplyToRef"),
            folder=str(p.get("folder") or "INBOX").upper(),
            sender_address=str(p.get("senderAddress") or "unknown@supplier.example"),
            sender_name=p.get("senderName"),
            recipient_addresses=list(p.get("recipientAddresses") or []),
            cc_addresses=list(p.get("ccAddresses") or []),
            subject=str(p.get("subject") or "(No Subject)"),
            body_preview=str(p.get("bodyPreview") or ""),
            body_text=str(p.get("bodyText") or ""),
            sent_at=sent_at,
            is_flagged=bool(p.get("isFlagged", False)),
            evidence_relation=str(p.get("evidenceRelation") or "UNCLASSIFIED").upper(),
            source_updated_at=event.source_occurred_at,
            last_synced_at=now,
            ingested_event_id=event.id,
            raw_metadata=p,
        )
        db.add(msg)
        action = "INSERTED"
    db.flush()

    for att in p.get("attachments") or []:
        ext_att_id = str(att["externalAttachmentId"]).strip()
        existing_att = db.execute(
            select(EmailAttachment).where(
                EmailAttachment.organization_id == event.organization_id,
                EmailAttachment.email_message_id == msg.id,
                EmailAttachment.external_attachment_id == ext_att_id,
            )
        ).scalar_one_or_none()
        if existing_att is None:
            db.add(
                EmailAttachment(
                    organization_id=event.organization_id,
                    email_message_id=msg.id,
                    external_attachment_id=ext_att_id,
                    file_name=str(att["fileName"]),
                    mime_type=str(att.get("mimeType") or "application/pdf"),
                    file_size_kb=int(att.get("fileSizeKb") or 0),
                    sha256_digest=str(att["sha256Digest"]),
                    storage_key=str(att["storageKey"]),
                    ingestion_status="DISCOVERED",
                )
            )
    db.flush()
    return NormalizedPersistenceResult("EMAIL_MESSAGE", msg.id, action)


def _persist_document(
    db: Session, event: IngestionEvent, source_system: SourceSystem
) -> NormalizedPersistenceResult:
    p = event.raw_payload
    supplier_id = resolve_supplier_id(
        db,
        organization_id=event.organization_id,
        source_system=source_system,
        external_vendor_id=p.get("externalVendorId"),
        required=True,
    )
    assert supplier_id is not None

    contract_target = resolve_master_entity(
        db,
        organization_id=event.organization_id,
        source_system_id=source_system.id,
        entity_type="CONTRACT",
        external_entity_id=p.get("externalContractId"),
        required=False,
    )
    po_id: Optional[UUID] = None
    if p.get("poNumber"):
        po = db.execute(
            select(PurchaseOrder).where(
                PurchaseOrder.organization_id == event.organization_id,
                PurchaseOrder.po_number == str(p["poNumber"]).strip().upper(),
            )
        ).scalar_one_or_none()
        po_id = po.id if po else None

    existing = db.execute(
        select(Document).where(
            Document.organization_id == event.organization_id,
            Document.source_system_id == source_system.id,
            Document.external_record_id == event.external_record_id,
        )
    ).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if existing is not None:
        existing.version = str(p.get("version") or existing.version)
        existing.last_synced_at = now
        existing.raw_metadata = p
        db.flush()
        return NormalizedPersistenceResult("DOCUMENT", existing.id, "UPDATED")

    doc_code = str(p.get("documentCode") or f"DOC-{event.id.hex[:8].upper()}").strip().upper()
    file_name = str(p.get("fileName") or f"{doc_code}.pdf")
    digest = str(
        p.get("sha256Digest")
        or hashlib.sha256(f"{event.organization_id}:{doc_code}:{file_name}".encode("utf-8")).hexdigest()
    )
    doc = Document(
        organization_id=event.organization_id,
        supplier_id=supplier_id,
        contract_id=contract_target.contract_id if contract_target else None,
        purchase_order_id=po_id,
        source_system_id=source_system.id,
        external_record_id=event.external_record_id,
        external_version=event.external_version,
        document_code=doc_code,
        file_name=file_name,
        category=str(p.get("category") or "Supporting Document"),
        plant=str(p.get("plant") or "Global"),
        uploaded_by=str(p.get("uploadedBy") or source_system.name),
        file_size_kb=int(p.get("fileSizeKb") or 0),
        version=str(p.get("version") or "v1.0"),
        mime_type=str(p.get("mimeType") or "application/pdf"),
        sha256_digest=digest,
        storage_key=str(p.get("storageKey") or f"org/{event.organization_id}/docs/{doc_code}/{file_name}"),
        source_updated_at=event.source_occurred_at,
        last_synced_at=now,
        raw_metadata=p,
    )
    db.add(doc)
    db.flush()
    return NormalizedPersistenceResult("DOCUMENT", doc.id, "INSERTED")
