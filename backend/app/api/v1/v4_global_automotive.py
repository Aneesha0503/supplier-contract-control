"""FastAPI Router for SCC V4 Wave 5 — Global Automotive & EAM Extension:
Maintenance/Assets (`S07`/`M01`), Warranty (`G02`), Trade Tariffs (`E03`),
Append-Only FX Rates (`E04`/`X11`), and Human-Reviewed Sanctions (`E01`/`R02`/`X10`).

Mounted at `/api/v1/v4/global-automotive`.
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
from app.models.entities import AuditLog
from app.models.v4_canonical_schemas import (
    CanonicalMaintenanceWorkOrder,
    CanonicalRiskExposure,
)
from app.models.v4_global_automotive import (
    V4FxRateSetORM,
    V4MaintenanceAssetORM,
    V4SanctionsScreeningORM,
    V4TariffMeasureORM,
)

router = APIRouter(
    prefix="/v4/global-automotive",
    tags=["V4 Global Automotive: EAM, Warranty, Trade, FX & Sanctions"],
)


@router.get("/summary")
def api_get_v4_global_automotive_summary(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    oid = current_user.organization_id
    assets = db.scalars(select(V4MaintenanceAssetORM).where(V4MaintenanceAssetORM.organization_id == oid).order_by(V4MaintenanceAssetORM.asset_code)).all()
    tariffs = db.scalars(select(V4TariffMeasureORM).where(V4TariffMeasureORM.organization_id == oid).order_by(V4TariffMeasureORM.measure_code)).all()
    fx = db.scalars(select(V4FxRateSetORM).where(V4FxRateSetORM.organization_id == oid).order_by(V4FxRateSetORM.fixing_date.desc())).all()
    sanctions = db.scalars(select(V4SanctionsScreeningORM).where(V4SanctionsScreeningORM.organization_id == oid).order_by(V4SanctionsScreeningORM.screened_at.desc())).all()
    canon_work_orders = db.scalars(
        select(CanonicalMaintenanceWorkOrder).order_by(CanonicalMaintenanceWorkOrder.scheduled_date.desc())
    ).all()
    canon_risk_exposures = db.scalars(select(CanonicalRiskExposure)).all()
    return make_response(
        {
            "canonicalGlobalAutomotive": {
                "workOrders": [
                    {
                        "id": str(wo.id),
                        "workOrderNo": wo.work_order_no,
                        "workType": wo.work_type,
                        "status": wo.status,
                        "scheduledDate": wo.scheduled_date.isoformat(),
                    }
                    for wo in canon_work_orders
                ],
                "riskExposures": [
                    {
                        "id": str(re_.id),
                        "exposureType": re_.exposure_type,
                        "amount": str(re_.amount) if re_.amount is not None else None,
                        "currency": re_.currency,
                    }
                    for re_ in canon_risk_exposures
                ],
            },
            "assets": [
                {"id": str(a.id), "assetCode": a.asset_code, "name": a.name, "assetCategory": a.asset_category, "criticality": a.criticality, "status": a.status}
                for a in assets
            ],
            "tariffMeasures": [
                {
                    "id": str(t.id),
                    "measureCode": t.measure_code,
                    "hsCode": t.hs_code,
                    "originCountryCode": t.origin_country_code,
                    "destinationCountryCode": t.destination_country_code,
                    "dutyRatePct": str(t.duty_rate_pct),
                    "providerSource": t.provider_source,
                    "sourceVersion": t.source_version,
                    "validFrom": t.valid_from.isoformat(),
                }
                for t in tariffs
            ],
            "fxRates": [
                {
                    "id": str(r.id),
                    "providerSource": r.provider_source,
                    "pair": f"{r.base_currency_code}/{r.quote_currency_code}",
                    "fixingDate": r.fixing_date.isoformat(),
                    "exchangeRate": str(r.exchange_rate),
                    "sourceVersion": r.source_version,
                }
                for r in fx
            ],
            "sanctionsScreenings": [
                {
                    "id": str(s.id),
                    "screeningCode": s.screening_code,
                    "listProvider": s.list_provider,
                    "listVersion": s.list_version,
                    "matchScore": str(s.match_score),
                    "matchedName": s.matched_name,
                    "reviewStatus": s.review_status,
                }
                for s in sanctions
            ],
        }
    )


class CreateAssetRequest(BaseModel):
    asset_code: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=200)
    plant_id: Optional[UUID] = None
    asset_category: str = Field(default="PRODUCTION_LINE", max_length=64)
    criticality: str = Field(default="HIGH", max_length=24)


class CreateTariffMeasureRequest(BaseModel):
    measure_code: str = Field(..., min_length=2, max_length=80)
    hs_code: str = Field(..., min_length=4, max_length=24)
    origin_country_code: str = Field(..., min_length=2, max_length=2)
    destination_country_code: str = Field(..., min_length=2, max_length=2)
    duty_rate_pct: Decimal = Field(..., ge=0)
    provider_source: str = Field(..., min_length=2, max_length=80)
    source_version: str = Field(..., min_length=1, max_length=64)
    valid_from: date
    valid_to: Optional[date] = None


class RecordFxRateRequest(BaseModel):
    provider_source: str = Field(..., min_length=2, max_length=80)
    rate_type: str = Field(default="SPOT_FIXING", max_length=32)
    base_currency_code: str = Field(..., min_length=3, max_length=3)
    quote_currency_code: str = Field(..., min_length=3, max_length=3)
    fixing_date: date
    exchange_rate: Decimal = Field(..., gt=0)
    source_version: str = Field(..., min_length=1, max_length=64)


class CreateSanctionsScreeningRequest(BaseModel):
    screening_code: str = Field(..., min_length=2, max_length=80)
    supplier_legal_entity_id: UUID
    list_provider: str = Field(..., min_length=2, max_length=80)
    list_version: str = Field(..., min_length=1, max_length=64)
    match_score: Decimal = Field(..., ge=0, le=1)
    matched_name: str = Field(..., min_length=2, max_length=240)


class ReviewSanctionsRequest(BaseModel):
    review_status: str = Field(..., pattern="^(CONFIRMED_MATCH|FALSE_POSITIVE|ESCALATED)$")
    review_notes: str = Field(..., min_length=3)


@router.post("/assets", status_code=201)
def api_create_v4_asset(
    payload: CreateAssetRequest,
    current_user: CurrentUser = Depends(require_permission("org:manage")),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    row = V4MaintenanceAssetORM(
        id=uuid4(),
        organization_id=current_user.organization_id,
        asset_code=payload.asset_code.upper(),
        name=payload.name,
        plant_id=payload.plant_id,
        asset_category=payload.asset_category.upper(),
        criticality=payload.criticality.upper(),
    )
    db.add(row)
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="V4_GLOBAL_AUTOMOTIVE",
        action="V4_ASSET_CREATED",
        entity_type="v4_maintenance_assets",
        entity_ref=row.asset_code,
        details=f"Created maintenance asset {row.asset_code} ({row.name})",
        after_state={"id": str(row.id), "asset_code": row.asset_code, "criticality": row.criticality},
    )
    db.commit()
    return make_response({"id": str(row.id), "assetCode": row.asset_code, "name": row.name})


@router.post("/tariffs", status_code=201)
def api_create_v4_tariff_measure(
    payload: CreateTariffMeasureRequest,
    current_user: CurrentUser = Depends(require_permission("rules:edit")),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    row = V4TariffMeasureORM(
        id=uuid4(),
        organization_id=current_user.organization_id,
        measure_code=payload.measure_code.upper(),
        hs_code=payload.hs_code,
        origin_country_code=payload.origin_country_code.upper(),
        destination_country_code=payload.destination_country_code.upper(),
        duty_rate_pct=payload.duty_rate_pct,
        provider_source=payload.provider_source,
        source_version=payload.source_version,
        valid_from=payload.valid_from,
        valid_to=payload.valid_to,
    )
    db.add(row)
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="V4_GLOBAL_AUTOMOTIVE",
        action="V4_TARIFF_MEASURE_CREATED",
        entity_type="v4_tariff_measures",
        entity_ref=row.measure_code,
        details=f"Created tariff measure {row.measure_code} (HS {row.hs_code}, duty={row.duty_rate_pct}%)",
        after_state={"id": str(row.id), "measure_code": row.measure_code, "duty_rate_pct": str(row.duty_rate_pct)},
    )
    db.commit()
    return make_response(
        {"id": str(row.id), "measureCode": row.measure_code, "dutyRatePct": str(row.duty_rate_pct)}
    )


@router.post("/fx-rates", status_code=201)
def api_record_v4_fx_rate(
    payload: RecordFxRateRequest,
    current_user: CurrentUser = Depends(require_permission("recovery:record_settlement")),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    row = V4FxRateSetORM(
        id=uuid4(),
        organization_id=current_user.organization_id,
        provider_source=payload.provider_source,
        rate_type=payload.rate_type.upper(),
        base_currency_code=payload.base_currency_code.upper(),
        quote_currency_code=payload.quote_currency_code.upper(),
        fixing_date=payload.fixing_date,
        exchange_rate=payload.exchange_rate,
        source_version=payload.source_version,
    )
    db.add(row)
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="V4_GLOBAL_AUTOMOTIVE",
        action="V4_FX_RATE_RECORDED",
        entity_type="v4_fx_rate_sets",
        entity_ref=f"{row.base_currency_code}/{row.quote_currency_code}:{row.fixing_date.isoformat()}",
        details=f"Recorded immutable FX rate {row.base_currency_code}/{row.quote_currency_code}={row.exchange_rate} ({row.provider_source})",
        after_state={"id": str(row.id), "exchange_rate": str(row.exchange_rate)},
    )
    db.commit()
    return make_response(
        {
            "id": str(row.id),
            "pair": f"{row.base_currency_code}/{row.quote_currency_code}",
            "fixingDate": row.fixing_date.isoformat(),
            "exchangeRate": str(row.exchange_rate),
            "sourceVersion": row.source_version,
        }
    )


@router.post("/sanctions/screenings", status_code=201)
def api_record_v4_sanctions_screening(
    payload: CreateSanctionsScreeningRequest,
    current_user: CurrentUser = Depends(require_permission("investigation:run_on_demand")),
    db: Session = Depends(get_db),
):
    """X10 invariant: always enters PENDING_HUMAN_REVIEW; never auto-determines guilt."""
    set_rls_org_context(db, current_user.organization_id)
    row = V4SanctionsScreeningORM(
        id=uuid4(),
        organization_id=current_user.organization_id,
        screening_code=payload.screening_code.upper(),
        supplier_legal_entity_id=payload.supplier_legal_entity_id,
        list_provider=payload.list_provider,
        list_version=payload.list_version,
        match_score=payload.match_score,
        matched_name=payload.matched_name,
        review_status="PENDING_HUMAN_REVIEW",
    )
    db.add(row)
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="V4_GLOBAL_AUTOMOTIVE",
        action="V4_SANCTIONS_SCREENING_RECORDED",
        entity_type="v4_sanctions_screenings",
        entity_ref=str(row.id),
        details=f"Recorded sanctions screening {row.screening_code} (provider={row.list_provider}, status=PENDING_HUMAN_REVIEW)",
        after_state={"id": str(row.id), "screening_code": row.screening_code, "review_status": row.review_status},
    )
    db.commit()
    return make_response(
        {"id": str(row.id), "screeningCode": row.screening_code, "reviewStatus": row.review_status}
    )


@router.post("/sanctions/screenings/{screening_id}/review")
def api_review_v4_sanctions_screening(
    screening_id: UUID,
    payload: ReviewSanctionsRequest,
    current_user: CurrentUser = Depends(require_permission("supplier:verify_mapping")),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    row = db.scalar(
        select(V4SanctionsScreeningORM).where(
            V4SanctionsScreeningORM.organization_id == current_user.organization_id,
            V4SanctionsScreeningORM.id == screening_id,
        )
    )
    if row is None:
        raise ApiException(status_code=404, code="SCREENING_NOT_FOUND", message="Sanctions screening not found.")
    # Maker-checker Separation of Duties (SoD): actor who recorded the screening cannot review/override it
    recorder_audit = db.scalar(
        select(AuditLog).where(
            AuditLog.organization_id == current_user.organization_id,
            AuditLog.action == "V4_SANCTIONS_SCREENING_RECORDED",
            AuditLog.entity_ref == str(screening_id),
        )
    )
    if recorder_audit is not None and recorder_audit.actor_id == current_user.id:
        raise ApiException(
            status_code=403,
            code="SOD_VIOLATION",
            message="Separation of Duties violation: the actor who recorded a sanctions screening cannot review or override it.",
        )
    prev_status = row.review_status
    row.review_status = payload.review_status
    row.reviewed_by_actor_id = current_user.id
    row.review_notes = payload.review_notes
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="V4_GLOBAL_AUTOMOTIVE",
        action="V4_SANCTIONS_SCREENING_REVIEWED",
        entity_type="v4_sanctions_screenings",
        entity_ref=str(row.id),
        details=f"Reviewed sanctions screening {row.screening_code}: {prev_status} -> {row.review_status}",
        before_state={"review_status": prev_status},
        after_state={"review_status": row.review_status, "reviewed_by_actor_id": str(current_user.id)},
    )
    db.commit()
    return make_response(
        {"id": str(row.id), "reviewStatus": row.review_status, "reviewedByActorId": str(row.reviewed_by_actor_id)}
    )
