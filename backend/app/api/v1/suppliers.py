from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query
from pydantic import Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.audit import (
    lookup_idempotent_response,
    store_idempotent_response,
    write_audit_log,
)
from app.core.database import get_db
from app.core.schemas import ApiException, ApiModel, make_response
from app.core.security import CurrentUser, get_current_user, require_permission
from app.models.canonical import SourceSystem
from app.models.entities import (
    AssuranceCase,
    Contract,
    ExternalEntityMapping,
    RecoveryClaim,
    Supplier,
)
from app.modules.cases.fsm import lifecycle_to_ui_status
from app.modules.integrations.mapping_service import (
    patch_supplier_mapping,
    serialize_supplier_mapping,
)
from app.modules.integrations.schemas import ExternalEntityMappingPatchRequest
from app.modules.integrations.supplier_foundation import (
    AUTHORITATIVE_SUPPLIER_FIELDS,
    SCC_GOVERNANCE_SUPPLIER_FIELDS,
    normalize_supplier_name,
)

router = APIRouter(tags=["Suppliers & External Mappings"])


class SupplierContactInput(ApiModel):
    name: str
    role: str
    email: str
    phone: str


class SupplierPatchRequest(ApiModel):
    # Permitted SCC governance annotations
    risk_level: Optional[str] = Field(default=None, max_length=32)
    tier: Optional[str] = Field(default=None, max_length=64)
    category: Optional[str] = Field(default=None, max_length=120)
    account_owner: Optional[str] = Field(default=None, max_length=200)
    notes: Optional[str] = None
    monitoring_enabled: Optional[bool] = None
    plants_served: Optional[list[str]] = None
    iso_certifications: Optional[list[str]] = None
    # Authoritative ERP-owned fields accepted solely to detect & block unauthorized mutations (409)
    legal_name: Optional[str] = None
    code: Optional[str] = None
    duns_number: Optional[str] = None
    tax_id: Optional[str] = None
    country: Optional[str] = None
    region: Optional[str] = None
    headquarters: Optional[str] = None
    status: Optional[str] = None
    primary_contact: Optional[dict] = None
    legal_entity_id: Optional[UUID] = None


class CreateSupplierRequest(ApiModel):
    legal_name: str = Field(min_length=2, max_length=255)
    code: str = Field(min_length=2, max_length=64)
    duns_number: str = Field(min_length=3, max_length=64)
    tax_id: str = Field(min_length=3, max_length=100)
    category: str = Field(min_length=2, max_length=120)
    tier: str = Field(min_length=2, max_length=64)
    country: str = Field(min_length=2, max_length=100)
    region: str = Field(min_length=2, max_length=100)
    headquarters: str = Field(min_length=2, max_length=255)
    plants_served: list[str] = Field(default_factory=list)
    annual_contracted_spend_usd: Decimal = Field(ge=Decimal("0"))
    account_owner: str = Field(min_length=2, max_length=200)
    primary_contact: SupplierContactInput
    iso_certifications: list[str] = Field(default_factory=list)
    notes: str = ""


class CreateExternalMappingRequest(ApiModel):
    supplier_id: UUID
    source_system: str = Field(min_length=2, max_length=100)
    source_system_id: Optional[UUID] = None
    external_vendor_id: str = Field(min_length=2, max_length=120)
    external_contract_ref: Optional[str] = None
    business_unit: str = Field(min_length=2, max_length=120)
    monitoring_enabled: bool = True
    sync_cadence: str = "Every 4 Hours"
    is_primary_source: bool = False


def _serialize_supplier(db: Session, supplier: Supplier) -> dict:
    active_contracts = db.execute(
        select(func.count(Contract.id)).where(
            Contract.organization_id == supplier.organization_id,
            Contract.supplier_id == supplier.id,
        )
    ).scalar_one()

    open_cases = db.execute(
        select(AssuranceCase).where(
            AssuranceCase.organization_id == supplier.organization_id,
            AssuranceCase.supplier_id == supplier.id,
            AssuranceCase.lifecycle_state.notin_(["CLOSED", "DISMISSED"]),
        )
    ).scalars().all()

    identified_exposure = sum((c.claim_amount for c in open_cases), Decimal("0.00"))
    recovered_ytd = db.execute(
        select(func.coalesce(func.sum(RecoveryClaim.recovered_amount), 0))
        .join(AssuranceCase, RecoveryClaim.case_id == AssuranceCase.id)
        .where(
            RecoveryClaim.organization_id == supplier.organization_id,
            AssuranceCase.supplier_id == supplier.id,
        )
    ).scalar_one()

    return {
        "id": str(supplier.id),
        "code": supplier.code,
        "legalName": supplier.legal_name,
        "dunsNumber": supplier.duns_number,
        "taxId": supplier.tax_id,
        "category": supplier.category,
        "tier": supplier.tier,
        "status": supplier.status,
        "riskLevel": supplier.risk_level,
        "country": supplier.country,
        "region": supplier.region,
        "headquarters": supplier.headquarters,
        "plantsServed": supplier.plants_served,
        "annualContractedSpendUsd": float(supplier.annual_contracted_spend),
        "activeContractCount": int(active_contracts),
        "openExceptionCount": len(open_cases),
        "identifiedExposureUsd": float(identified_exposure),
        "recoveredYtdUsd": float(Decimal(str(recovered_ytd))),
        "complianceScorePct": float(supplier.compliance_score_pct),
        "onTimeDeliveryPct": float(supplier.on_time_delivery_pct),
        "qualityAcceptancePct": float(supplier.quality_acceptance_pct),
        "lastAuditDate": supplier.last_audit_date.isoformat(),
        "primaryContact": supplier.primary_contact,
        "accountOwner": supplier.account_owner,
        "isoCertifications": supplier.iso_certifications,
        "notes": supplier.notes,
        "monitoringEnabled": supplier.monitoring_enabled,
        "legalEntityId": str(supplier.legal_entity_id) if supplier.legal_entity_id else None,
        "normalizedName": supplier.normalized_name,
        "recordOrigin": supplier.record_origin,
        "sourceSystemId": str(supplier.source_system_id) if supplier.source_system_id else None,
        "externalRecordId": supplier.external_record_id,
        "externalVersion": supplier.external_version,
        "sourceUpdatedAt": supplier.source_updated_at.isoformat() if supplier.source_updated_at else None,
        "lastSyncedAt": supplier.last_synced_at.isoformat() if supplier.last_synced_at else None,
        "syncStatus": supplier.sync_status,
        "identityVerificationStatus": supplier.identity_verification_status,
        "candidateReviewStatus": supplier.candidate_review_status,
    }


@router.get("/suppliers")
def list_suppliers(
    search: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    tier: Optional[str] = Query(default=None),
    risk_level: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = (
        select(Supplier)
        .where(Supplier.organization_id == current_user.organization_id)
        .order_by(Supplier.legal_name)
    )
    if status and status != "ALL":
        stmt = stmt.where(Supplier.status == status)
    if tier and tier != "ALL":
        stmt = stmt.where(Supplier.tier == tier)
    if risk_level and risk_level != "ALL":
        stmt = stmt.where(Supplier.risk_level == risk_level)
    if category and category != "ALL":
        stmt = stmt.where(Supplier.category == category)

    suppliers = db.execute(stmt).scalars().all()
    if search:
        needle = search.strip().lower()
        suppliers = [
            s
            for s in suppliers
            if needle
            in f"{s.legal_name} {s.code} {s.country or ''} {s.category or ''} {s.account_owner or ''}".lower()
        ]

    return make_response([_serialize_supplier(db, s) for s in suppliers])


@router.post("/suppliers", status_code=201)
def create_supplier(
    payload: CreateSupplierRequest,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    current_user: CurrentUser = Depends(require_permission("supplier:create")),
    db: Session = Depends(get_db),
):
    payload_dict = payload.model_dump(mode="json")
    cached = lookup_idempotent_response(
        db,
        organization_id=current_user.organization_id,
        idempotency_key=idempotency_key,
        endpoint="POST /api/v1/suppliers",
        request_payload=payload_dict,
    )
    if cached is not None:
        return cached

    duplicate = db.execute(
        select(Supplier).where(
            Supplier.organization_id == current_user.organization_id,
            Supplier.code == payload.code.strip().upper(),
        )
    ).scalar_one_or_none()
    if duplicate is not None:
        raise ApiException(
            status_code=409,
            code="SUPPLIER_CODE_EXISTS",
            message=f"Supplier code '{payload.code}' already exists in your organization.",
        )

    supplier = Supplier(
        organization_id=current_user.organization_id,
        code=payload.code.strip().upper(),
        legal_name=payload.legal_name.strip(),
        normalized_name=normalize_supplier_name(payload.legal_name),
        record_origin="MANUAL",
        duns_number=payload.duns_number.strip(),
        tax_id=payload.tax_id.strip(),
        category=payload.category,
        tier=payload.tier,
        status="Active",
        risk_level="Low",
        country=payload.country.strip(),
        region=payload.region.strip(),
        headquarters=payload.headquarters.strip(),
        plants_served=payload.plants_served,
        annual_contracted_spend=payload.annual_contracted_spend_usd,
        last_audit_date=date.today(),
        primary_contact=payload.primary_contact.model_dump(by_alias=True),
        account_owner=payload.account_owner.strip(),
        iso_certifications=payload.iso_certifications,
        notes=payload.notes,
        monitoring_enabled=True,
    )
    db.add(supplier)
    db.flush()

    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="Suppliers",
        action="SUPPLIER_REGISTERED",
        entity_type="Supplier",
        entity_ref=supplier.code,
        plant=supplier.plants_served[0] if supplier.plants_served else "Global",
        details=f"Registered supplier {supplier.legal_name} ({supplier.code}) with annual spend ${supplier.annual_contracted_spend}.",
        after_state={"id": str(supplier.id), "code": supplier.code, "legalName": supplier.legal_name},
    )

    response = make_response(_serialize_supplier(db, supplier))
    store_idempotent_response(
        db,
        organization_id=current_user.organization_id,
        idempotency_key=idempotency_key,
        endpoint="POST /api/v1/suppliers",
        request_payload=payload_dict,
        status_code=201,
        response_body=response,
    )
    db.commit()
    return response


@router.patch("/suppliers/{supplier_id}")
def patch_supplier(
    supplier_id: UUID,
    payload: SupplierPatchRequest,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    current_user: CurrentUser = Depends(require_permission("supplier:update")),
    db: Session = Depends(get_db),
):
    """Update permitted SCC governance annotations on a supplier (D-5/D-6 source ownership enforced)."""
    payload_dict = payload.model_dump(mode="json", exclude_unset=True)
    endpoint_key = f"PATCH /api/v1/suppliers/{supplier_id}"
    cached = lookup_idempotent_response(
        db,
        organization_id=current_user.organization_id,
        idempotency_key=idempotency_key,
        endpoint=endpoint_key,
        request_payload=payload_dict,
    )
    if cached is not None:
        return cached

    supplier = db.execute(
        select(Supplier).where(
            Supplier.id == supplier_id,
            Supplier.organization_id == current_user.organization_id,
        )
    ).scalar_one_or_none()
    if supplier is None:
        raise ApiException(
            status_code=404,
            code="SUPPLIER_NOT_FOUND",
            message=f"Supplier '{supplier_id}' was not found in your organization.",
        )

    is_source_owned = supplier.record_origin == "INTEGRATED" or supplier.source_system_id is not None
    locked_candidates = AUTHORITATIVE_SUPPLIER_FIELDS | {"code"}
    attempted_locked = [
        f
        for f in sorted(payload.model_fields_set & locked_candidates)
        if getattr(supplier, f) != getattr(payload, f)
    ]
    if is_source_owned and attempted_locked:
        raise ApiException(
            status_code=409,
            code="SOURCE_OWNED_FIELD_LOCKED",
            message=(
                "Cannot modify ERP-owned master fields on an integrated supplier inside SCC; "
                "update the authoritative source system and resynchronize."
            ),
            details=[
                {
                    "code": "SOURCE_OWNED_FIELD_LOCKED",
                    "supplierId": str(supplier.id),
                    "recordOrigin": supplier.record_origin,
                    "sourceSystemId": str(supplier.source_system_id) if supplier.source_system_id else None,
                    "lockedFields": attempted_locked,
                }
            ],
        )

    allowed_fields = sorted(
        (SCC_GOVERNANCE_SUPPLIER_FIELDS & payload.model_fields_set)
        | (
            (AUTHORITATIVE_SUPPLIER_FIELDS & payload.model_fields_set)
            if not is_source_owned
            else set()
        )
    )

    before_state: dict = {}
    after_state: dict = {}
    for fname in allowed_fields:
        new_val = getattr(payload, fname)
        if isinstance(new_val, str):
            new_val = new_val.strip()
        old_val = getattr(supplier, fname)
        if old_val != new_val:
            before_state[fname] = old_val
            setattr(supplier, fname, new_val)
            after_state[fname] = new_val
            if fname == "legal_name" and isinstance(new_val, str):
                supplier.normalized_name = normalize_supplier_name(new_val)

    supplier.updated_at = datetime.now(timezone.utc)
    if after_state:
        write_audit_log(
            db,
            organization_id=current_user.organization_id,
            actor=current_user,
            module="Suppliers",
            action="SUPPLIER_GOVERNANCE_UPDATED",
            entity_type="Supplier",
            entity_ref=supplier.code,
            details=f"Updated SCC-owned fields on supplier '{supplier.code}': {sorted(after_state.keys())}.",
            before_state=before_state,
            after_state=after_state,
        )

    response = make_response(_serialize_supplier(db, supplier))
    store_idempotent_response(
        db,
        organization_id=current_user.organization_id,
        idempotency_key=idempotency_key,
        endpoint=endpoint_key,
        request_payload=payload_dict,
        status_code=200,
        response_body=response,
    )
    db.commit()
    return response


@router.get("/suppliers/{supplier_id}")
def get_supplier_detail(
    supplier_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    supplier = db.execute(
        select(Supplier).where(
            Supplier.id == supplier_id,
            Supplier.organization_id == current_user.organization_id,
        )
    ).scalar_one_or_none()
    if supplier is None:
        raise ApiException(
            status_code=404,
            code="SUPPLIER_NOT_FOUND",
            message=f"Supplier '{supplier_id}' was not found.",
        )

    contracts = db.execute(
        select(Contract)
        .where(
            Contract.organization_id == current_user.organization_id,
            Contract.supplier_id == supplier.id,
        )
        .order_by(Contract.contract_number)
    ).scalars().all()

    cases = db.execute(
        select(AssuranceCase)
        .where(
            AssuranceCase.organization_id == current_user.organization_id,
            AssuranceCase.supplier_id == supplier.id,
        )
        .order_by(AssuranceCase.opened_at.desc())
    ).scalars().all()

    from app.api.v1.contracts import serialize_contract

    return make_response(
        {
            "supplier": _serialize_supplier(db, supplier),
            "contracts": [serialize_contract(db, c, supplier) for c in contracts],
            "exceptions": [],
            "goodsReceipts": [],
            "workOrders": [],
            "assuranceCases": [
                {
                    "id": str(ac.id),
                    "caseNumber": ac.case_number,
                    "title": ac.title,
                    "supplierId": str(ac.supplier_id),
                    "supplierName": supplier.legal_name,
                    "contractId": str(ac.contract_id),
                    "contractNumber": next(
                        (c.contract_number for c in contracts if c.id == ac.contract_id), "N/A"
                    ),
                    "domain": ac.business_module,
                    "severity": ac.priority,
                    "status": lifecycle_to_ui_status(ac.lifecycle_state),
                    "lifecycleState": ac.lifecycle_state,
                    "classification": ac.classification,
                    "claimAmountUsd": float(ac.claim_amount),
                    "agreedRecoveryUsd": float(ac.agreed_recovery),
                    "openedDate": ac.opened_at.date().isoformat(),
                    "targetResolutionDate": ac.target_resolution_date.isoformat(),
                    "owner": ac.owner_name,
                    "linkedExceptionIds": [],
                    "evidenceCount": len(ac.evidence_items),
                    "clauseCitations": ac.clause_citations,
                    "nextAction": ac.next_action,
                }
                for ac in cases
            ],
        }
    )


@router.get("/integrations/mappings")
def list_external_mappings(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(ExternalEntityMapping, Supplier)
        .join(Supplier, ExternalEntityMapping.supplier_id == Supplier.id)
        .where(ExternalEntityMapping.organization_id == current_user.organization_id)
        .order_by(ExternalEntityMapping.source_system, ExternalEntityMapping.external_vendor_id)
    ).all()

    return make_response([serialize_supplier_mapping(m, s.legal_name) for m, s in rows])


@router.post("/integrations/mappings", status_code=201)
def create_external_mapping(
    payload: CreateExternalMappingRequest,
    current_user: CurrentUser = Depends(require_permission("supplier:configure_monitoring")),
    db: Session = Depends(get_db),
):
    supplier = db.execute(
        select(Supplier).where(
            Supplier.id == payload.supplier_id,
            Supplier.organization_id == current_user.organization_id,
        )
    ).scalar_one_or_none()
    if supplier is None:
        raise ApiException(
            status_code=404,
            code="SUPPLIER_NOT_FOUND",
            message="Supplier not found in your organization.",
        )

    if payload.source_system_id is not None:
        src = db.execute(
            select(SourceSystem).where(
                SourceSystem.id == payload.source_system_id,
                SourceSystem.organization_id == current_user.organization_id,
            )
        ).scalar_one_or_none()
        if src is None:
            raise ApiException(
                status_code=404,
                code="SOURCE_SYSTEM_NOT_FOUND",
                message="Source system not found in your organization.",
            )

    ext_vendor_id = payload.external_vendor_id.strip()
    dup_clauses = [
        (ExternalEntityMapping.source_system == payload.source_system)
        & (ExternalEntityMapping.external_vendor_id == ext_vendor_id)
    ]
    if payload.source_system_id is not None:
        dup_clauses.append(
            (ExternalEntityMapping.source_system_id == payload.source_system_id)
            & (ExternalEntityMapping.external_vendor_id == ext_vendor_id)
        )
    existing = db.execute(
        select(ExternalEntityMapping).where(
            ExternalEntityMapping.organization_id == current_user.organization_id,
            or_(*dup_clauses),
        )
    ).scalars().first()
    if existing is not None:
        raise ApiException(
            status_code=409,
            code="MAPPING_ALREADY_EXISTS",
            message=f"External vendor mapping '{ext_vendor_id}' already exists for source '{payload.source_system}'.",
        )

    # Creation and verification are strictly separate operations (SoD enforced in PATCH /mappings/{id})
    mapping = ExternalEntityMapping(
        organization_id=current_user.organization_id,
        supplier_id=supplier.id,
        source_system=payload.source_system,
        source_system_id=payload.source_system_id,
        external_vendor_id=ext_vendor_id,
        external_contract_ref=payload.external_contract_ref,
        business_unit=payload.business_unit.strip(),
        monitoring_enabled=payload.monitoring_enabled,
        sync_cadence=payload.sync_cadence,
        verified=False,
        verified_by_id=None,
        verified_at=None,
        mapping_status="ACTIVE",
        is_primary_source=payload.is_primary_source,
        raw_metadata={"createdById": str(current_user.id)},
    )
    db.add(mapping)
    db.flush()

    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="Suppliers",
        action="EXTERNAL_ERP_MAPPING_CREATED",
        entity_type="ExternalEntityMapping",
        entity_ref=f"{mapping.source_system}:{mapping.external_vendor_id}",
        details=f"Registered unverified mapping from {supplier.legal_name} to {mapping.source_system} vendor {mapping.external_vendor_id}.",
    )
    db.commit()

    return make_response(serialize_supplier_mapping(mapping, supplier.legal_name))


@router.patch("/integrations/mappings/{mapping_id}")
def patch_external_mapping(
    mapping_id: UUID,
    payload: ExternalEntityMappingPatchRequest,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    mapping, supplier = patch_supplier_mapping(
        db,
        organization_id=current_user.organization_id,
        mapping_id=mapping_id,
        payload=payload,
        actor=current_user,
    )
    return make_response(serialize_supplier_mapping(mapping, supplier.legal_name))
