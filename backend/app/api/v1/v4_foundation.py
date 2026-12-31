"""FastAPI Router for SCC V4 Wave 1 — Platform, Organisation Hierarchy, Reference Data & Configuration.

Mounted at `/api/v1/v4/foundation`. Backed 100% by PostgreSQL with tenant RLS isolation
and exact Decimal string serialization.
"""
from __future__ import annotations

from datetime import date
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
from app.models.v4_canonical_schemas import (
    CanonicalLegalEntity,
    CanonicalSite,
)
from app.models.v4_platform_org_config import (
    V4ApprovalMatrixORM,
    V4BusinessUnitORM,
    V4CorporateOrganisationORM,
    V4RefCountryORM,
    V4RefCurrencyORM,
    V4RefIncotermORM,
    V4RefLanguageORM,
    V4RefUnitOfMeasureORM,
    V4SiteCalendarORM,
    V4TenantORM,
    V4ToleranceProfileORM,
)

router = APIRouter(
    prefix="/v4/foundation",
    tags=["V4 Platform, Organisation & Reference Foundation"],
)


class CreateBusinessUnitRequest(BaseModel):
    corporate_org_id: UUID
    unit_code: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=200)
    cost_center: Optional[str] = Field(default=None, max_length=64)


class CreateToleranceProfileRequest(BaseModel):
    profile_code: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=160)
    domain_scope: str = Field(default="GOODS", max_length=32)
    price_variance_pct: Decimal = Field(default=Decimal("0.0000"), ge=0)
    qty_variance_pct: Decimal = Field(default=Decimal("0.0000"), ge=0)
    amount_threshold: Decimal = Field(default=Decimal("0.0000"), ge=0)
    currency_code: str = Field(default="USD", min_length=3, max_length=3)
    effective_from: Optional[date] = None
    effective_to: Optional[date] = None


class CreateApprovalMatrixRequest(BaseModel):
    matrix_code: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=160)
    domain_scope: str = Field(default="RECOVERY_CLAIM", max_length=32)
    min_amount: Decimal = Field(default=Decimal("0.0000"), ge=0)
    max_amount: Optional[Decimal] = Field(default=None, ge=0)
    currency_code: str = Field(default="USD", min_length=3, max_length=3)
    required_role_key: str = Field(..., min_length=2, max_length=80)
    require_sod: bool = True
    sla_hours: int = Field(default=48, ge=1)


@router.get("/reference-data")
def api_get_v4_reference_data(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    countries = db.scalars(select(V4RefCountryORM).where(V4RefCountryORM.is_active.is_(True)).order_by(V4RefCountryORM.code)).all()
    currencies = db.scalars(select(V4RefCurrencyORM).where(V4RefCurrencyORM.is_active.is_(True)).order_by(V4RefCurrencyORM.code)).all()
    uoms = db.scalars(select(V4RefUnitOfMeasureORM).where(V4RefUnitOfMeasureORM.is_active.is_(True)).order_by(V4RefUnitOfMeasureORM.code)).all()
    incoterms = db.scalars(select(V4RefIncotermORM).where(V4RefIncotermORM.is_active.is_(True)).order_by(V4RefIncotermORM.code)).all()
    languages = db.scalars(select(V4RefLanguageORM).where(V4RefLanguageORM.is_active.is_(True)).order_by(V4RefLanguageORM.code)).all()
    return make_response(
        {
            "countries": [{"code": c.code, "alpha3Code": c.alpha3_code, "name": c.name, "regionCode": c.region_code} for c in countries],
            "currencies": [{"code": c.code, "name": c.name, "minorUnit": c.minor_unit, "symbol": c.symbol} for c in currencies],
            "unitsOfMeasure": [{"code": u.code, "name": u.name, "category": u.category} for u in uoms],
            "incoterms": [{"code": i.code, "name": i.name, "versionYear": i.version_year} for i in incoterms],
            "languages": [{"code": l.code, "name": l.name} for l in languages],
        }
    )


@router.get("/hierarchy")
def api_get_v4_org_hierarchy(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    tenant = db.scalar(select(V4TenantORM).where(V4TenantORM.organization_id == current_user.organization_id))
    corps = db.scalars(
        select(V4CorporateOrganisationORM)
        .where(V4CorporateOrganisationORM.organization_id == current_user.organization_id)
        .order_by(V4CorporateOrganisationORM.org_code)
    ).all()
    bus = db.scalars(
        select(V4BusinessUnitORM)
        .where(V4BusinessUnitORM.organization_id == current_user.organization_id)
        .order_by(V4BusinessUnitORM.unit_code)
    ).all()
    calendars = db.scalars(
        select(V4SiteCalendarORM)
        .where(V4SiteCalendarORM.organization_id == current_user.organization_id)
        .order_by(V4SiteCalendarORM.calendar_code)
    ).all()
    canon_entities = db.scalars(
        select(CanonicalLegalEntity).order_by(CanonicalLegalEntity.entity_code)
    ).all()
    canon_sites = db.scalars(
        select(CanonicalSite).order_by(CanonicalSite.site_code)
    ).all()
    return make_response(
        {
            "canonicalOrganisation": {
                "legalEntities": [
                    {
                        "id": str(le.id),
                        "entityCode": le.entity_code,
                        "legalName": le.legal_name,
                        "registrationCountry": le.registration_country,
                        "functionalCurrency": le.functional_currency,
                        "isBuyer": le.is_buyer,
                        "status": le.status,
                    }
                    for le in canon_entities
                ],
                "sites": [
                    {
                        "id": str(st.id),
                        "siteCode": st.site_code,
                        "name": st.name,
                        "siteType": st.site_type,
                        "status": st.status,
                    }
                    for st in canon_sites
                ],
            },
            "tenant": (
                {
                    "id": str(tenant.id),
                    "tenantKey": tenant.tenant_key,
                    "name": tenant.name,
                    "status": tenant.status,
                    "residencyRegion": tenant.residency_region,
                    "deploymentTier": tenant.deployment_tier,
                }
                if tenant
                else None
            ),
            "corporateOrganisations": [
                {
                    "id": str(c.id),
                    "orgCode": c.org_code,
                    "name": c.name,
                    "countryCode": c.country_code,
                    "defaultCurrencyCode": c.default_currency_code,
                    "status": c.status,
                }
                for c in corps
            ],
            "businessUnits": [
                {
                    "id": str(b.id),
                    "corporateOrgId": str(b.corporate_org_id),
                    "unitCode": b.unit_code,
                    "name": b.name,
                    "costCenter": b.cost_center,
                    "status": b.status,
                }
                for b in bus
            ],
            "siteCalendars": [
                {
                    "id": str(cal.id),
                    "plantId": str(cal.plant_id) if cal.plant_id else None,
                    "calendarCode": cal.calendar_code,
                    "name": cal.name,
                    "timezone": cal.timezone,
                    "workDays": cal.work_days_json,
                    "isDefault": cal.is_default,
                }
                for cal in calendars
            ],
        }
    )


@router.post("/business-units", status_code=201)
def api_create_v4_business_unit(
    payload: CreateBusinessUnitRequest,
    current_user: CurrentUser = Depends(require_permission("org:manage")),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    corp = db.scalar(
        select(V4CorporateOrganisationORM).where(
            V4CorporateOrganisationORM.organization_id == current_user.organization_id,
            V4CorporateOrganisationORM.id == payload.corporate_org_id,
        )
    )
    if corp is None:
        raise ApiException(status_code=404, code="CORPORATE_ORG_NOT_FOUND", message="Corporate organisation not found.")
    row = V4BusinessUnitORM(
        id=uuid4(),
        organization_id=current_user.organization_id,
        corporate_org_id=payload.corporate_org_id,
        unit_code=payload.unit_code.strip().upper(),
        name=payload.name.strip(),
        cost_center=payload.cost_center,
        status="ACTIVE",
    )
    db.add(row)
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="V4_FOUNDATION",
        action="V4_BUSINESS_UNIT_CREATED",
        entity_type="v4_business_units",
        entity_ref=row.unit_code,
        details=f"Created V4 business unit {row.unit_code} ({row.name})",
        after_state={"id": str(row.id), "unit_code": row.unit_code, "name": row.name},
    )
    db.commit()
    return make_response(
        {
            "id": str(row.id),
            "corporateOrgId": str(row.corporate_org_id),
            "unitCode": row.unit_code,
            "name": row.name,
            "costCenter": row.cost_center,
            "status": row.status,
        }
    )


@router.get("/tolerance-profiles")
def api_list_v4_tolerance_profiles(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    rows = db.scalars(
        select(V4ToleranceProfileORM)
        .where(V4ToleranceProfileORM.organization_id == current_user.organization_id)
        .order_by(V4ToleranceProfileORM.profile_code)
    ).all()
    return make_response(
        [
            {
                "id": str(r.id),
                "profileCode": r.profile_code,
                "name": r.name,
                "domainScope": r.domain_scope,
                "priceVariancePct": str(r.price_variance_pct),
                "qtyVariancePct": str(r.qty_variance_pct),
                "amountThreshold": str(r.amount_threshold),
                "currencyCode": r.currency_code,
                "effectiveFrom": r.effective_from.isoformat(),
                "effectiveTo": r.effective_to.isoformat() if r.effective_to else None,
                "isActive": r.is_active,
            }
            for r in rows
        ]
    )


@router.post("/tolerance-profiles", status_code=201)
def api_create_v4_tolerance_profile(
    payload: CreateToleranceProfileRequest,
    current_user: CurrentUser = Depends(require_permission("rules:edit")),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    row = V4ToleranceProfileORM(
        id=uuid4(),
        organization_id=current_user.organization_id,
        profile_code=payload.profile_code.strip().upper(),
        name=payload.name.strip(),
        domain_scope=payload.domain_scope.strip().upper(),
        price_variance_pct=payload.price_variance_pct,
        qty_variance_pct=payload.qty_variance_pct,
        amount_threshold=payload.amount_threshold,
        currency_code=payload.currency_code.strip().upper(),
        effective_from=payload.effective_from or date.today(),
        effective_to=payload.effective_to,
        is_active=True,
    )
    db.add(row)
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="V4_FOUNDATION",
        action="V4_TOLERANCE_PROFILE_CREATED",
        entity_type="v4_tolerance_profiles",
        entity_ref=row.profile_code,
        details=f"Created V4 tolerance profile {row.profile_code} ({row.domain_scope})",
        after_state={"id": str(row.id), "profile_code": row.profile_code, "amount_threshold": str(row.amount_threshold)},
    )
    db.commit()
    return make_response(
        {
            "id": str(row.id),
            "profileCode": row.profile_code,
            "name": row.name,
            "domainScope": row.domain_scope,
            "priceVariancePct": str(row.price_variance_pct),
            "qtyVariancePct": str(row.qty_variance_pct),
            "amountThreshold": str(row.amount_threshold),
            "currencyCode": row.currency_code,
        }
    )


@router.get("/approval-matrices")
def api_list_v4_approval_matrices(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    rows = db.scalars(
        select(V4ApprovalMatrixORM)
        .where(V4ApprovalMatrixORM.organization_id == current_user.organization_id)
        .order_by(V4ApprovalMatrixORM.matrix_code)
    ).all()
    return make_response(
        [
            {
                "id": str(r.id),
                "matrixCode": r.matrix_code,
                "name": r.name,
                "domainScope": r.domain_scope,
                "minAmount": str(r.min_amount),
                "maxAmount": str(r.max_amount) if r.max_amount is not None else None,
                "currencyCode": r.currency_code,
                "requiredRoleKey": r.required_role_key,
                "requireSod": r.require_sod,
                "slaHours": r.sla_hours,
                "isActive": r.is_active,
            }
            for r in rows
        ]
    )


@router.post("/approval-matrices", status_code=201)
def api_create_v4_approval_matrix(
    payload: CreateApprovalMatrixRequest,
    current_user: CurrentUser = Depends(require_permission("rules:edit")),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    row = V4ApprovalMatrixORM(
        id=uuid4(),
        organization_id=current_user.organization_id,
        matrix_code=payload.matrix_code.strip().upper(),
        name=payload.name.strip(),
        domain_scope=payload.domain_scope.strip().upper(),
        min_amount=payload.min_amount,
        max_amount=payload.max_amount,
        currency_code=payload.currency_code.strip().upper(),
        required_role_key=payload.required_role_key.strip().upper(),
        require_sod=payload.require_sod,
        sla_hours=payload.sla_hours,
        is_active=True,
    )
    db.add(row)
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="V4_FOUNDATION",
        action="V4_APPROVAL_MATRIX_CREATED",
        entity_type="v4_approval_matrices",
        entity_ref=row.matrix_code,
        details=f"Created V4 approval matrix {row.matrix_code} (role={row.required_role_key}, sod={row.require_sod})",
        after_state={"id": str(row.id), "matrix_code": row.matrix_code, "required_role_key": row.required_role_key},
    )
    db.commit()
    return make_response(
        {
            "id": str(row.id),
            "matrixCode": row.matrix_code,
            "name": row.name,
            "minAmount": str(row.min_amount),
            "maxAmount": str(row.max_amount) if row.max_amount is not None else None,
            "requiredRoleKey": row.required_role_key,
            "requireSod": row.require_sod,
        }
    )
