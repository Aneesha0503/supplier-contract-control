"""FastAPI Router for SCC V4 Wave 2 — 3-Tier Supplier Identity, Site Approvals & Merge Queue.

Mounted at `/api/v1/v4/suppliers`. Backed 100% by PostgreSQL with tenant RLS (`app.current_tenant_id`).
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

from app.core.audit import write_audit_log
from app.core.database import get_db, set_rls_org_context
from app.core.schemas import ApiException, make_response
from app.core.security import CurrentUser, get_current_user, require_permission
from app.models.v4_canonical_schemas import CanonicalSupplier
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
    canon_suppliers = db.scalars(
        select(CanonicalSupplier).order_by(CanonicalSupplier.supplier_number)
    ).all()
    return make_response(
        {
            "canonicalSuppliers": [
                {
                    "id": str(cs.id),
                    "supplierNumber": cs.supplier_number,
                    "legalName": cs.legal_name,
                    "lifecycleStatus": cs.lifecycle_status,
                }
                for cs in canon_suppliers
            ],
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
    current_user: CurrentUser = Depends(require_permission("supplier:create")),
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
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="V4_SUPPLIERS",
        action="V4_SUPPLIER_GROUP_CREATED",
        entity_type="v4_supplier_groups",
        entity_ref=row.group_code,
        details=f"Created V4 supplier group {row.group_code} ({row.name})",
        after_state={"id": str(row.id), "group_code": row.group_code, "name": row.name},
    )
    db.commit()
    return make_response(
        {"id": str(row.id), "groupCode": row.group_code, "name": row.name, "status": row.status}
    )


@router.post("/legal-entities", status_code=201)
def api_create_v4_supplier_legal_entity(
    payload: CreateSupplierLegalEntityRequest,
    current_user: CurrentUser = Depends(require_permission("supplier:create")),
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
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="V4_SUPPLIERS",
        action="V4_SUPPLIER_LEGAL_ENTITY_CREATED",
        entity_type="v4_supplier_legal_entities",
        entity_ref=row.entity_code,
        details=f"Created V4 supplier legal entity {row.entity_code} ({row.legal_name})",
        after_state={"id": str(row.id), "entity_code": row.entity_code, "legal_name": row.legal_name},
    )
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
    current_user: CurrentUser = Depends(require_permission("supplier:create")),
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
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="V4_SUPPLIERS",
        action="V4_SUPPLIER_SITE_CREATED",
        entity_type="v4_supplier_sites",
        entity_ref=row.site_code,
        details=f"Created V4 supplier site {row.site_code} ({row.name})",
        after_state={"id": str(row.id), "site_code": row.site_code, "site_type": row.site_type},
    )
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
    current_user: CurrentUser = Depends(require_permission("supplier:create")),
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
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="V4_SUPPLIERS",
        action="V4_SITE_APPROVAL_CREATED",
        entity_type="v4_supplier_site_approvals",
        entity_ref=str(row.id),
        details=f"Approved supplier site {row.supplier_site_id} ({row.certificate_type})",
        after_state={"id": str(row.id), "certificate_type": row.certificate_type, "status": row.status},
    )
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
    current_user: CurrentUser = Depends(require_permission("supplier:review_identity_candidates")),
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
        proposed_by_actor=f"{current_user.id}|{current_user.full_name}",
    )
    db.add(row)
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="V4_SUPPLIERS",
        action="V4_MERGE_CANDIDATE_PROPOSED",
        entity_type="v4_identity_merge_candidates",
        entity_ref=str(row.id),
        details=f"Proposed merge {row.source_entity_id} -> {row.target_entity_id} (score={row.match_score})",
        after_state={"id": str(row.id), "status": row.status, "match_score": str(row.match_score)},
    )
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
    current_user: CurrentUser = Depends(require_permission("supplier:verify_mapping")),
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
    # Maker-checker Separation of Duties (SoD): proposer cannot review their own merge candidate
    proposer = (row.proposed_by_actor or "").strip()
    if proposer and (proposer == current_user.full_name or proposer.startswith(f"{current_user.id}|")):
        raise ApiException(
            status_code=403,
            code="SOD_VIOLATION",
            message="Separation of Duties violation: the actor who proposed a merge candidate cannot approve or reject it.",
        )
    prev_status = row.status
    row.status = payload.decision
    row.reviewed_by_actor_id = current_user.id
    row.reviewed_at = datetime.now(timezone.utc)
    row.decision_reason = payload.decision_reason
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="V4_SUPPLIERS",
        action="V4_MERGE_CANDIDATE_REVIEWED",
        entity_type="v4_identity_merge_candidates",
        entity_ref=str(row.id),
        details=f"Reviewed merge candidate {row.id}: {prev_status} -> {row.status} ({row.decision_reason})",
        before_state={"status": prev_status},
        after_state={"status": row.status, "reviewed_by_actor_id": str(current_user.id)},
    )
    db.commit()
    return make_response(
        {
            "id": str(row.id),
            "status": row.status,
            "reviewedByActorId": str(row.reviewed_by_actor_id),
            "decisionReason": row.decision_reason,
        }
    )
