"""Thin FastAPI Router for Task 2D.2b Deterministic Services Assurance Engine.

All business logic resides in `app.modules.assurance.services.*`.
Preserves existing `/api/v1/assurance/*` Goods Assurance and `/api/v1/assurance/cases*` routes untouched.
API clients can NEVER override calculated payable, hold, SLA credit, or recovery figures.
"""
from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.schemas import make_response
from app.core.security import CurrentUser, get_current_user, require_permission
from app.models.entities import AssuranceRun
from app.modules.assurance.services.engine import (
    evaluate_entry_sheet,
    evaluate_service_invoice,
    evaluate_work_order,
)
from app.modules.assurance.services.result_repository import (
    get_service_evaluation_checks,
    get_service_evaluation_run,
    list_service_evaluation_runs,
)
from app.modules.assurance.services.rule_registry import SERVICE_RULE_REGISTRY
from app.modules.assurance.services.schemas import EvaluateServiceAssuranceRequest

router = APIRouter(prefix="/assurance/services", tags=["Services Assurance Engine"])


def _ser_service_run_summary(run: AssuranceRun) -> dict:
    return {
        "evaluationId": str(run.id),
        "runCode": run.run_code,
        "organizationId": str(run.organization_id),
        "supplierId": str(run.supplier_id),
        "contractId": str(run.contract_id) if run.contract_id else None,
        "purchaseOrderId": str(run.purchase_order_id) if run.purchase_order_id else None,
        "workOrderId": str(run.work_order_id) if run.work_order_id else None,
        "serviceEntrySheetId": str(run.service_entry_sheet_id) if run.service_entry_sheet_id else None,
        "invoiceId": str(run.invoice_id) if run.invoice_id else None,
        "evaluationScope": run.evaluation_scope,
        "businessModule": run.business_module,
        "ruleVersion": run.rule_version,
        "evidenceFingerprint": run.evidence_fingerprint,
        "overallOutcome": run.outcome,
        "currency": run.currency,
        "recommendedPayable": str(run.recommended_payable),
        "recommendedHold": str(run.recommended_hold),
        "calculatedExposure": str(run.calculated_exposure),
        "evidenceCompletenessPct": str(run.evidence_completeness_pct),
        "summary": run.summary,
        "initiatedBy": run.initiated_by,
        "executedAt": run.executed_at.isoformat(),
    }


@router.get("/rules")
def api_list_service_rules(
    category: Optional[str] = Query(default=None),
    current_user: CurrentUser = Depends(get_current_user),
):
    rules = SERVICE_RULE_REGISTRY
    if category and category.upper() != "ALL":
        cat = category.strip().upper()
        rules = tuple(r for r in rules if r.category == cat)
    return make_response([r.to_dict() for r in rules])


@router.post("/evaluate/work-orders/{work_order_id}")
def api_evaluate_work_order(
    work_order_id: UUID,
    payload: Optional[EvaluateServiceAssuranceRequest] = None,
    current_user: CurrentUser = Depends(require_permission("investigation:run_on_demand")),
    db: Session = Depends(get_db),
):
    req = payload or EvaluateServiceAssuranceRequest()
    result = evaluate_work_order(
        db,
        organization_id=current_user.organization_id,
        work_order_id=work_order_id,
        actor=current_user,
        rule_version=req.rule_version,
        persist=True,
        force_new_run=req.force_new_run,
    )
    return make_response(result)


@router.post("/evaluate/entry-sheets/{entry_sheet_id}")
def api_evaluate_entry_sheet(
    entry_sheet_id: UUID,
    payload: Optional[EvaluateServiceAssuranceRequest] = None,
    current_user: CurrentUser = Depends(require_permission("investigation:run_on_demand")),
    db: Session = Depends(get_db),
):
    req = payload or EvaluateServiceAssuranceRequest()
    result = evaluate_entry_sheet(
        db,
        organization_id=current_user.organization_id,
        entry_sheet_id=entry_sheet_id,
        actor=current_user,
        rule_version=req.rule_version,
        persist=True,
        force_new_run=req.force_new_run,
    )
    return make_response(result)


@router.post("/evaluate/invoices/{invoice_id}")
def api_evaluate_service_invoice(
    invoice_id: UUID,
    payload: Optional[EvaluateServiceAssuranceRequest] = None,
    current_user: CurrentUser = Depends(require_permission("investigation:run_on_demand")),
    db: Session = Depends(get_db),
):
    req = payload or EvaluateServiceAssuranceRequest()
    result = evaluate_service_invoice(
        db,
        organization_id=current_user.organization_id,
        invoice_id=invoice_id,
        actor=current_user,
        rule_version=req.rule_version,
        persist=True,
        force_new_run=req.force_new_run,
    )
    return make_response(result)


@router.get("/evaluations")
def api_list_service_evaluations(
    work_order_id: Optional[UUID] = Query(default=None),
    service_entry_sheet_id: Optional[UUID] = Query(default=None),
    invoice_id: Optional[UUID] = Query(default=None),
    evaluation_scope: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows, total = list_service_evaluation_runs(
        db,
        organization_id=current_user.organization_id,
        work_order_id=work_order_id,
        service_entry_sheet_id=service_entry_sheet_id,
        invoice_id=invoice_id,
        evaluation_scope=evaluation_scope,
        limit=limit,
        offset=offset,
    )
    return make_response(
        {
            "items": [_ser_service_run_summary(r) for r in rows],
            "total": total,
            "limit": limit,
            "offset": offset,
        }
    )


@router.get("/evaluations/{evaluation_id}")
def api_get_service_evaluation(
    evaluation_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    run = get_service_evaluation_run(
        db, organization_id=current_user.organization_id, evaluation_id=evaluation_id
    )
    return make_response(run.result_payload or _ser_service_run_summary(run))


@router.get("/evaluations/{evaluation_id}/findings")
def api_get_service_evaluation_findings(
    evaluation_id: UUID,
    status: Optional[str] = Query(default=None),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    checks = get_service_evaluation_checks(
        db, organization_id=current_user.organization_id, evaluation_id=evaluation_id
    )
    if status and status.upper() != "ALL":
        st = status.strip().upper()
        checks = [c for c in checks if c.decision_outcome == st]
    return make_response(
        [
            {
                "id": str(c.id),
                "ruleId": c.rule_code,
                "ruleVersion": c.rule_version,
                "severity": c.severity,
                "status": c.decision_outcome,
                "calculatedExposure": str(c.calculated_exposure),
                "explanation": c.explanation,
                "evidenceRefs": c.evidence_refs,
                "missingEvidence": c.missing_evidence,
            }
            for c in checks
        ]
    )


@router.get("/evaluations/{evaluation_id}/exposure")
def api_get_service_evaluation_exposure(
    evaluation_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    run = get_service_evaluation_run(
        db, organization_id=current_user.organization_id, evaluation_id=evaluation_id
    )
    snap = run.result_payload or {}
    return make_response(
        {
            "evaluationId": str(run.id),
            "overallOutcome": run.outcome,
            "evidenceCompletenessPct": str(run.evidence_completeness_pct),
            "exposure": snap.get("exposure"),
            "mixedInvoiceAllocations": snap.get("mixedInvoiceAllocations", []),
            "paymentReconciliation": snap.get("paymentReconciliation"),
        }
    )


@router.get("/evaluations/{evaluation_id}/sla")
def api_get_service_evaluation_sla(
    evaluation_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    run = get_service_evaluation_run(
        db, organization_id=current_user.organization_id, evaluation_id=evaluation_id
    )
    snap = run.result_payload or {}
    return make_response(
        {
            "evaluationId": str(run.id),
            "ruleVersion": run.rule_version,
            "slaMeasurements": snap.get("slaMeasurements", []),
            "potentialSlaCredit": (snap.get("exposure") or {}).get("potentialSlaCredit", "0.0000"),
        }
    )


@router.get("/evaluations/{evaluation_id}/trace")
def api_get_service_evaluation_trace(
    evaluation_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    run = get_service_evaluation_run(
        db, organization_id=current_user.organization_id, evaluation_id=evaluation_id
    )
    snap = run.result_payload or {}
    return make_response(
        {
            "evaluationId": str(run.id),
            "ruleVersion": run.rule_version,
            "evidenceFingerprint": run.evidence_fingerprint,
            "calculationTrace": snap.get("calculationTrace", []),
        }
    )


@router.get("/evaluations/{evaluation_id}/evidence")
def api_get_service_evaluation_evidence(
    evaluation_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    run = get_service_evaluation_run(
        db, organization_id=current_user.organization_id, evaluation_id=evaluation_id
    )
    snap = run.result_payload or {}
    return make_response(
        {
            "evaluationId": str(run.id),
            "evidenceItems": snap.get("evidenceItems", []),
            "unresolvedConditions": snap.get("unresolvedConditions", []),
        }
    )
