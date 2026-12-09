from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from fastapi import APIRouter, Depends, Query
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.core.database import get_db
from app.core.schemas import ApiModel, make_response
from app.core.security import CurrentUser, get_current_user, require_permission
from app.models.entities import (
    ApprovalWorkflow,
    AssuranceCase,
    AuditLog,
    Contract,
    OrganizationSetting,
    RecoveryClaim,
    Supplier,
)

router = APIRouter(tags=["Dashboard, Audit Trail & Settings"])


class UpdateSettingsRequest(ApiModel):
    api_base_url: str = "http://localhost:8000/api/v1"
    use_mock_data: bool = False
    price_variance_tolerance_pct: Decimal = Field(ge=Decimal("0"), le=Decimal("25"))
    quantity_shortfall_tolerance_pct: Decimal = Field(ge=Decimal("0"), le=Decimal("25"))
    auto_escalate_threshold_usd: Decimal = Field(ge=Decimal("0"))
    dual_approval_threshold_usd: Decimal = Field(ge=Decimal("0"))
    default_currency: str = Field(pattern="^(USD|EUR)$")
    erp_sync_schedule: str = Field(default="Every 4 Hours")
    notify_procurement_leads: bool = True
    notify_plant_controllers: bool = True


@router.get("/dashboard/overview")
def get_dashboard_overview(
    plant: Optional[str] = Query(default=None),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    suppliers = db.execute(
        select(Supplier).where(Supplier.organization_id == current_user.organization_id)
    ).scalars().all()
    contracts = db.execute(
        select(Contract).where(Contract.organization_id == current_user.organization_id)
    ).scalars().all()
    cases = db.execute(
        select(AssuranceCase).where(AssuranceCase.organization_id == current_user.organization_id)
    ).scalars().all()
    approvals = db.execute(
        select(ApprovalWorkflow).where(
            ApprovalWorkflow.organization_id == current_user.organization_id
        )
    ).scalars().all()
    claims = db.execute(
        select(RecoveryClaim).where(RecoveryClaim.organization_id == current_user.organization_id)
    ).scalars().all()

    if plant and plant != "ALL":
        suppliers = [s for s in suppliers if plant in s.plants_served]
        contracts = [c for c in contracts if plant in c.covered_plants]

    monitored_value = sum((c.total_contract_value for c in contracts), Decimal("0.00"))
    open_cases = [c for c in cases if c.lifecycle_state not in {"CLOSED", "DISMISSED"}]
    critical_cases = [c for c in open_cases if c.priority == "Critical"]
    identified_exposure = sum((c.claim_amount for c in open_cases), Decimal("0.00"))
    recovered_ytd = sum((r.recovered_amount for r in claims), Decimal("0.00"))

    conversion_pct = (
        (recovered_ytd / identified_exposure * Decimal("100")).quantize(
            Decimal("0.1"), rounding=ROUND_HALF_UP
        )
        if identified_exposure > Decimal("0")
        else Decimal("0.0")
    )
    avg_compliance = (
        (
            sum((c.compliance_score_pct for c in contracts), Decimal("0.00"))
            / Decimal(len(contracts))
        ).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        if contracts
        else Decimal("100.0")
    )

    today = date.today()
    expiring_count = sum(1 for c in contracts if 0 <= (c.expiration_date - today).days <= 90)
    pending_approvals = sum(1 for a in approvals if a.status == "Pending Approval")

    exposure_by_domain: dict[str, dict] = {}
    for c in open_cases:
        bucket = exposure_by_domain.setdefault(
            c.business_module, {"category": c.business_module, "count": 0, "exposureUsd": Decimal("0.00")}
        )
        bucket["count"] += 1
        bucket["exposureUsd"] += c.claim_amount

    return make_response(
        {
            "metrics": {
                "monitoredContractValueUsd": float(monitored_value),
                "activeSuppliersCount": sum(1 for s in suppliers if s.status == "Active"),
                "activeContractsCount": sum(1 for c in contracts if c.status == "Active"),
                "overallComplianceRatePct": float(avg_compliance),
                "openExceptionsCount": len(open_cases),
                "criticalExceptionsCount": len(critical_cases),
                "identifiedExposureUsd": float(identified_exposure),
                "recoveredYtdUsd": float(recovered_ytd),
                "recoveryConversionRatePct": float(conversion_pct),
                "pendingApprovalsCount": pending_approvals,
                "expiringContractsCount": expiring_count,
            },
            "monthlyTrend": [
                {
                    "month": "Current",
                    "identifiedExposureUsd": float(identified_exposure),
                    "recoveredUsd": float(recovered_ytd),
                    "inDisputeUsd": float(
                        sum(
                            (
                                c.claim_amount
                                for c in open_cases
                                if c.lifecycle_state == "SUPPLIER_CLARIFICATION"
                            ),
                            Decimal("0.00"),
                        )
                    ),
                }
            ],
            "exposureByCategory": [
                {
                    "category": item["category"],
                    "count": item["count"],
                    "exposureUsd": float(item["exposureUsd"]),
                }
                for item in exposure_by_domain.values()
            ],
            "plantCompliance": [],
            "recentExceptions": [],
        }
    )


@router.get("/audit-trail")
def list_audit_trail(
    limit: int = Query(default=100, ge=1, le=500),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(AuditLog)
        .where(AuditLog.organization_id == current_user.organization_id)
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
    ).scalars().all()

    return make_response(
        [
            {
                "id": str(row.id),
                "timestamp": row.created_at.isoformat(),
                "actorName": row.actor_name,
                "actorRole": row.actor_role,
                "action": row.action,
                "module": row.module,
                "entityRef": row.entity_ref,
                "plant": row.plant,
                "outcome": row.outcome,
                "details": row.details,
            }
            for row in rows
        ]
    )


@router.get("/settings")
def get_platform_settings(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cfg = db.execute(
        select(OrganizationSetting).where(
            OrganizationSetting.organization_id == current_user.organization_id
        )
    ).scalar_one_or_none()
    if cfg is None:
        cfg = OrganizationSetting(organization_id=current_user.organization_id)
        db.add(cfg)
        db.commit()
        db.refresh(cfg)

    return make_response(
        {
            "apiBaseUrl": "http://localhost:8000/api/v1",
            "useMockData": False,
            "priceVarianceTolerancePct": float(cfg.price_variance_tolerance_pct),
            "quantityShortfallTolerancePct": float(cfg.quantity_shortfall_tolerance_pct),
            "autoEscalateThresholdUsd": float(cfg.auto_escalate_threshold_usd),
            "dualApprovalThresholdUsd": float(cfg.dual_approval_threshold_usd),
            "defaultCurrency": cfg.default_currency,
            "erpSyncSchedule": cfg.erp_sync_schedule,
            "notifyProcurementLeads": cfg.notify_procurement_leads,
            "notifyPlantControllers": cfg.notify_plant_controllers,
        }
    )


@router.put("/settings")
def update_platform_settings(
    payload: UpdateSettingsRequest,
    current_user: CurrentUser = Depends(require_permission("rules:edit")),
    db: Session = Depends(get_db),
):
    cfg = db.execute(
        select(OrganizationSetting).where(
            OrganizationSetting.organization_id == current_user.organization_id
        )
    ).scalar_one_or_none()
    if cfg is None:
        cfg = OrganizationSetting(organization_id=current_user.organization_id)
        db.add(cfg)

    cfg.price_variance_tolerance_pct = payload.price_variance_tolerance_pct
    cfg.quantity_shortfall_tolerance_pct = payload.quantity_shortfall_tolerance_pct
    cfg.auto_escalate_threshold_usd = payload.auto_escalate_threshold_usd
    cfg.dual_approval_threshold_usd = payload.dual_approval_threshold_usd
    cfg.default_currency = payload.default_currency
    cfg.erp_sync_schedule = payload.erp_sync_schedule
    cfg.notify_procurement_leads = payload.notify_procurement_leads
    cfg.notify_plant_controllers = payload.notify_plant_controllers
    cfg.updated_at = datetime.now(timezone.utc)

    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="Settings",
        action="PLATFORM_SETTINGS_UPDATED",
        entity_type="OrganizationSetting",
        entity_ref=str(current_user.organization_id),
        details=(
            f"Updated tolerances: price={cfg.price_variance_tolerance_pct}%, "
            f"qty={cfg.quantity_shortfall_tolerance_pct}%, dualApproval=${cfg.dual_approval_threshold_usd}."
        ),
    )
    db.commit()
    db.refresh(cfg)

    return make_response(
        {
            "apiBaseUrl": payload.api_base_url,
            "useMockData": payload.use_mock_data,
            "priceVarianceTolerancePct": float(cfg.price_variance_tolerance_pct),
            "quantityShortfallTolerancePct": float(cfg.quantity_shortfall_tolerance_pct),
            "autoEscalateThresholdUsd": float(cfg.auto_escalate_threshold_usd),
            "dualApprovalThresholdUsd": float(cfg.dual_approval_threshold_usd),
            "defaultCurrency": cfg.default_currency,
            "erpSyncSchedule": cfg.erp_sync_schedule,
            "notifyProcurementLeads": cfg.notify_procurement_leads,
            "notifyPlantControllers": cfg.notify_plant_controllers,
        }
    )
