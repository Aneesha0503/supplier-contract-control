"""FastAPI Router for SCC V4 Wave 2 — 3-Tier Supplier Identity, Site Approvals & Merge Queue.

Mounted at `/api/v1/v4/suppliers`. Backed 100% by PostgreSQL with tenant RLS (`app.current_org_id`).
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db, set_rls_org_context
from app.core.schemas import ApiException, make_response
from app.core.security import CurrentUser, get_current_user
from app.models.v4_supplier_mdm import (
    V4IdentityMergeCandidateORM,
    V4SupplierGroupORM,
    V4SupplierLegalEntityORM,
    V4SupplierSiteApprovalORM,
    V4SupplierSiteORM,
)

router = APIRouter(
    prefix="/v4/suppliers",
    tags=["V4 3-Tier Supplier Identity & MDM"],
)


class CreateSupplierGroupRequest(BaseModel):
    group_code: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=200)
    headquarters_country_code: str = Field(default="US", min_length=2, max_length=2)


class CreateSupplierLegalEntityRequest(BaseModel):
    supplier_group_id: UUID
    entity_code: str = Field(..., min_length=2, max_length=64)
    legal_name: str = Field(..., min_length=2, max_length=240)
    country_code: str = Field(default="US", min_length=2, max_length=2)
    jurisdictional_tax_id: Optional[str] = Field(default=None, max_length=80)
    duns_number: Optional[str] = Field(default=None, max_length=32)
    legacy_supplier_id: Optional[UUID] = None


class CreateSupplierSiteRequest(BaseModel):
    supplier_legal_entity_id: UUID
    site_code: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=200)
    site_type: str = Field(default="MANUFACTURING", max_length=32)
    country_code: str = Field(default="US", min_length=2, max_length=2)
    city: Optional[str] = Field(default=None, max_length=120)
    timezone: str = Field(default="UTC", max_length=64)


class CreateSiteApprovalRequest(BaseModel):
    supplier_site_id: UUID
    plant_id: Optional[UUID] = None
    approval_scope: str = Field(default="GENERAL", max_length=120)
    certificate_type: str = Field(default="IATF_16949", max_length=64)
    certificate_number: Optional[str] = Field(default=None, max_length=120)
    valid_from: Optional[date] = None
    valid_to: Optional[date] = None


class CreateMergeCandidateRequest(BaseModel):
    entity_domain: str = Field(default="SUPPLIER_LEGAL_ENTITY", max_length=48)
    source_entity_id: UUID
    target_entity_id: UUID
    match_score: Decimal = Field(..., ge=0, le=1)
    match_reasons: list[str] = Field(default_factory=list)


class ReviewMergeCandidateRequest(BaseModel):
    decision: str = Field(..., pattern="^(APPROVED_MERGE|REJECTED)$")
    decision_reason: str = Field(..., min_length=3)


@router.get("/hierarchy")
def api_get_v4_supplier_hierarchy(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    groups = db.scalars(
        select(V4SupplierGroupORM)
        .where(V4SupplierGroupORM.organization_id == current_user.organization_id)
        .order_by(V4SupplierGroupORM.group_code)
    ).all()
    entities = db.scalars(
        select(V4SupplierLegalEntityORM)
        .where(V4SupplierLegalEntityORM.organization_id == current_user.organization_id)
        .order_by(V4SupplierLegalEntityORM.entity_code)
    ).all()
    sites = db.scalars(
        select(V4SupplierSiteORM)
        .where(V4SupplierSiteORM.organization_id == current_user.organization_id)
        .order_by(V4SupplierSiteORM.site_code)
    ).all()
    approvals = db.scalars(
        select(V4SupplierSiteApprovalORM)
        .where(V4SupplierSiteApprovalORM.organization_id == current_user.organization_id)
        .order_by(V4SupplierSiteApprovalORM.valid_from.desc())
    ).all()
    return make_response(
        {
            "groups": [
                {
                    "id": str(g.id),
                    "groupCode": g.group_code,
                    "name": g.name,
                    "headquartersCountryCode": g.headquarters_country_code,
                    "status": g.status,
                }
                for g in groups
            ],
            "legalEntities": [
                {
                    "id": str(e.id),
                    "supplierGroupId": str(e.supplier_group_id),
                    "legacySupplierId": str(e.legacy_supplier_id) if e.legacy_supplier_id else None,
                    "entityCode": e.entity_code,
                    "legalName": e.legal_name,
                    "countryCode": e.country_code,
                    "jurisdictionalTaxId": e.jurisdictional_tax_id,
                    "dunsNumber": e.duns_number,
                    "status": e.status,
                }
                for e in entities
            ],
            "sites": [
                {
                    "id": str(s.id),
                    "supplierLegalEntityId": str(s.supplier_legal_entity_id),
                    "siteCode": s.site_code,
                    "name": s.name,
                    "siteType": s.site_type,
                    "countryCode": s.country_code,
                    "city": s.city,
                    "timezone": s.timezone,
                    "status": s.status,
                }
                for s in sites
            ],
            "siteApprovals": [
                {
                    "id": str(a.id),
                    "supplierSiteId": str(a.supplier_site_id),
                    "plantId": str(a.plant_id) if a.plant_id else None,
                    "approvalScope": a.approval_scope,
                    "certificateType": a.certificate_type,
                    "certificateNumber": a.certificate_number,
                    "validFrom": a.valid_from.isoformat(),
                    "validTo": a.valid_to.isoformat() if a.valid_to else None,
                    "status": a.status,
                }
                for a in approvals
            ],
        }
    )


@router.post("/groups", status_code=201)
def api_create_v4_supplier_group(
    payload: CreateSupplierGroupRequest,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    row = V4SupplierGroupORM(
        id=uuid4(),
        organization_id=current_user.organization_id,
        group_code=payload.group_code.strip().upper(),
        name=payload.name.strip(),
        headquarters_country_code=payload.headquarters_country_code.strip().upper(),
    )
    db.add(row)
    db.commit()
    return make_response(
        {"id": str(row.id), "groupCode": row.group_code, "name": row.name, "status": row.status}
    )


@router.post("/legal-entities", status_code=201)
def api_create_v4_supplier_legal_entity(
    payload: CreateSupplierLegalEntityRequest,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    row = V4SupplierLegalEntityORM(
        id=uuid4(),
        organization_id=current_user.organization_id,
        supplier_group_id=payload.supplier_group_id,
        legacy_supplier_id=payload.legacy_supplier_id,
        entity_code=payload.entity_code.strip().upper(),
        legal_name=payload.legal_name.strip(),
        country_code=payload.country_code.strip().upper(),
        jurisdictional_tax_id=payload.jurisdictional_tax_id,
        duns_number=payload.duns_number,
    )
    db.add(row)
    db.commit()
    return make_response(
        {
            "id": str(row.id),
            "supplierGroupId": str(row.supplier_group_id),
            "entityCode": row.entity_code,
            "legalName": row.legal_name,
            "countryCode": row.country_code,
        }
    )


@router.post("/sites", status_code=201)
def api_create_v4_supplier_site(
    payload: CreateSupplierSiteRequest,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    row = V4SupplierSiteORM(
        id=uuid4(),
        organization_id=current_user.organization_id,
        supplier_legal_entity_id=payload.supplier_legal_entity_id,
        site_code=payload.site_code.strip().upper(),
        name=payload.name.strip(),
        site_type=payload.site_type.strip().upper(),
        country_code=payload.country_code.strip().upper(),
        city=payload.city,
        timezone=payload.timezone,
    )
    db.add(row)
    db.commit()
    return make_response(
        {
            "id": str(row.id),
            "supplierLegalEntityId": str(row.supplier_legal_entity_id),
            "siteCode": row.site_code,
            "name": row.name,
            "countryCode": row.country_code,
        }
    )


@router.post("/site-approvals", status_code=201)
def api_create_v4_site_approval(
    payload: CreateSiteApprovalRequest,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    row = V4SupplierSiteApprovalORM(
        id=uuid4(),
        organization_id=current_user.organization_id,
        supplier_site_id=payload.supplier_site_id,
        plant_id=payload.plant_id,
        approval_scope=payload.approval_scope,
        certificate_type=payload.certificate_type,
        certificate_number=payload.certificate_number,
        valid_from=payload.valid_from or date.today(),
        valid_to=payload.valid_to,
        status="APPROVED",
    )
    db.add(row)
    db.commit()
    return make_response(
        {
            "id": str(row.id),
            "supplierSiteId": str(row.supplier_site_id),
            "certificateType": row.certificate_type,
            "validFrom": row.valid_from.isoformat(),
            "validTo": row.valid_to.isoformat() if row.valid_to else None,
            "status": row.status,
        }
    )


@router.post("/merge-candidates", status_code=201)
def api_create_v4_merge_candidate(
    payload: CreateMergeCandidateRequest,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    if payload.source_entity_id == payload.target_entity_id:
        raise ApiException(status_code=422, code="SAME_ENTITY_MERGE", message="Source and target entity must differ.")
    row = V4IdentityMergeCandidateORM(
        id=uuid4(),
        organization_id=current_user.organization_id,
        entity_domain=payload.entity_domain.strip().upper(),
        source_entity_id=payload.source_entity_id,
        target_entity_id=payload.target_entity_id,
        match_score=payload.match_score,
        match_reasons_json=payload.match_reasons,
        status="PENDING_REVIEW",
        proposed_by_actor=current_user.full_name,
    )
    db.add(row)
    db.commit()
    return make_response(
        {
            "id": str(row.id),
            "status": row.status,
            "matchScore": str(row.match_score),
        }
    )


@router.post("/merge-candidates/{candidate_id}/review")
def api_review_v4_merge_candidate(
    candidate_id: UUID,
    payload: ReviewMergeCandidateRequest,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    row = db.scalar(
        select(V4IdentityMergeCandidateORM).where(
            V4IdentityMergeCandidateORM.organization_id == current_user.organization_id,
            V4IdentityMergeCandidateORM.id == candidate_id,
        )
    )
    if row is None:
        raise ApiException(status_code=404, code="MERGE_CANDIDATE_NOT_FOUND", message="Merge candidate not found.")
    row.status = payload.decision
    row.reviewed_by_actor_id = current_user.id
    row.reviewed_at = datetime.now(timezone.utc)
    row.decision_reason = payload.decision_reason
    db.commit()
    return make_response(
        {
            "id": str(row.id),
            "status": row.status,
            "reviewedByActorId": str(row.reviewed_by_actor_id),
            "decisionReason": row.decision_reason,
        }
    )
