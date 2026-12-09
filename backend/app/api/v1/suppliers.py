from datetime import date
from decimal import Decimal
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import (
    lookup_idempotent_response,
    store_idempotent_response,
    write_audit_log,
)
from app.core.database import get_db
from app.core.schemas import ApiException, ApiModel, make_response
from app.core.security import CurrentUser, get_current_user, require_permission
from app.models.entities import (
    AssuranceCase,
    Contract,
    ExternalEntityMapping,
    RecoveryClaim,
    Supplier,
)
from app.modules.cases.fsm import lifecycle_to_ui_status

router = APIRouter(tags=["Suppliers & External Mappings"])


class SupplierContactInput(ApiModel):
    name: str
    role: str
    email: str
    phone: str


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
    external_vendor_id: str = Field(min_length=2, max_length=120)
    external_contract_ref: Optional[str] = None
    business_unit: str = Field(min_length=2, max_length=120)
    monitoring_enabled: bool = True
    sync_cadence: str = "Every 4 Hours"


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
            in f"{s.legal_name} {s.code} {s.country} {s.category} {s.account_owner}".lower()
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

    return make_response(
        [
            {
                "id": str(m.id),
                "supplierId": str(m.supplier_id),
                "supplierName": s.legal_name,
                "sourceSystem": m.source_system,
                "externalVendorId": m.external_vendor_id,
                "externalContractRef": m.external_contract_ref,
                "businessUnit": m.business_unit,
                "monitoringEnabled": m.monitoring_enabled,
                "syncCadence": m.sync_cadence,
                "verified": m.verified,
                "lastMatchedAt": m.last_matched_at.isoformat(),
            }
            for m, s in rows
        ]
    )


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

    mapping = ExternalEntityMapping(
        organization_id=current_user.organization_id,
        supplier_id=supplier.id,
        source_system=payload.source_system,
        external_vendor_id=payload.external_vendor_id.strip(),
        external_contract_ref=payload.external_contract_ref,
        business_unit=payload.business_unit.strip(),
        monitoring_enabled=payload.monitoring_enabled,
        sync_cadence=payload.sync_cadence,
        verified=True,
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
        details=f"Mapped {supplier.legal_name} to {mapping.source_system} vendor {mapping.external_vendor_id}.",
    )
    db.commit()

    return make_response(
        {
            "id": str(mapping.id),
            "supplierId": str(mapping.supplier_id),
            "supplierName": supplier.legal_name,
            "sourceSystem": mapping.source_system,
            "externalVendorId": mapping.external_vendor_id,
            "externalContractRef": mapping.external_contract_ref,
            "businessUnit": mapping.business_unit,
            "monitoringEnabled": mapping.monitoring_enabled,
            "syncCadence": mapping.sync_cadence,
            "verified": mapping.verified,
            "lastMatchedAt": mapping.last_matched_at.isoformat(),
        }
    )
