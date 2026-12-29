"""Thin FastAPI Router for Task 2C.3 Deterministic Financial Assurance & Reconciliation Engine.

All business logic resides in `app.modules.assurance.*`.
Preserves existing Milestone 1 `/api/v1/assurance/cases*` routes in `cases.py` untouched.
API clients can NEVER override calculated payable, hold, or recovery figures.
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
from app.modules.assurance.engine import (
    evaluate_invoice,
    evaluate_po_invoices,
    evaluate_purchase_order,
)
from app.modules.assurance.result_repository import (
    get_evaluation_checks,
    get_evaluation_run,
    list_evaluation_runs,
)
from app.modules.assurance.rules import RULE_REGISTRY
from app.modules.assurance.schemas import EvaluateAssuranceRequest
from app.modules.cases.escalation import escalate_check_to_case

router = APIRouter(prefix="/assurance", tags=["Financial Assurance & Reconciliation Engine"])


def _ser_run_summary(run: AssuranceRun) -> dict:
    return {
        "evaluationId": str(run.id),
        "runCode": run.run_code,
        "organizationId": str(run.organization_id),
        "supplierId": str(run.supplier_id),
        "contractId": str(run.contract_id) if run.contract_id else None,
        "contractVersionId": str(run.contract_version_id) if run.contract_version_id else None,
        "purchaseOrderId": str(run.purchase_order_id) if run.purchase_order_id else None,
        "invoiceId": str(run.invoice_id) if run.invoice_id else None,
        "evaluationScope": run.evaluation_scope,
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
def api_list_assurance_rules(
    current_user: CurrentUser = Depends(get_current_user),
):
    return make_response([r.to_dict() for r in RULE_REGISTRY])


@router.post("/evaluate/purchase-orders/{po_id}")
def api_evaluate_purchase_order(
    po_id: UUID,
    payload: Optional[EvaluateAssuranceRequest] = None,
    current_user: CurrentUser = Depends(require_permission("investigation:run_on_demand")),
    db: Session = Depends(get_db),
):
    req = payload or EvaluateAssuranceRequest()
    result = evaluate_purchase_order(
        db,
        organization_id=current_user.organization_id,
        po_id=po_id,
        actor=current_user,
        rule_version=req.rule_version,
        persist=True,
        force_new_run=req.force_new_run,
    )
    return make_response(result)


@router.post("/evaluate/invoices/{invoice_id}")
def api_evaluate_invoice(
    invoice_id: UUID,
    payload: Optional[EvaluateAssuranceRequest] = None,
    current_user: CurrentUser = Depends(require_permission("investigation:run_on_demand")),
    db: Session = Depends(get_db),
):
    req = payload or EvaluateAssuranceRequest()
    result = evaluate_invoice(
        db,
        organization_id=current_user.organization_id,
        invoice_id=invoice_id,
        actor=current_user,
        rule_version=req.rule_version,
        persist=True,
        force_new_run=req.force_new_run,
    )
    return make_response(result)


@router.post("/evaluate/purchase-orders/{po_id}/invoices")
def api_evaluate_po_invoices(
    po_id: UUID,
    payload: Optional[EvaluateAssuranceRequest] = None,
    current_user: CurrentUser = Depends(require_permission("investigation:run_on_demand")),
    db: Session = Depends(get_db),
):
    req = payload or EvaluateAssuranceRequest()
    result = evaluate_po_invoices(
        db,
        organization_id=current_user.organization_id,
        po_id=po_id,
        actor=current_user,
        rule_version=req.rule_version,
        persist=True,
        force_new_run=req.force_new_run,
    )
    return make_response(result)


@router.get("/evaluations")
def api_list_evaluations(
    purchase_order_id: Optional[UUID] = Query(default=None),
    invoice_id: Optional[UUID] = Query(default=None),
    evaluation_scope: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = list_evaluation_runs(
        db,
        organization_id=current_user.organization_id,
        purchase_order_id=purchase_order_id,
        invoice_id=invoice_id,
        evaluation_scope=evaluation_scope,
        limit=limit,
    )
    return make_response([_ser_run_summary(r) for r in rows])


@router.get("/evaluations/{evaluation_id}")
def api_get_evaluation(
    evaluation_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    run = get_evaluation_run(
        db, organization_id=current_user.organization_id, evaluation_id=evaluation_id
    )
    return make_response(run.result_payload or _ser_run_summary(run))


@router.get("/evaluations/{evaluation_id}/lines")
def api_get_evaluation_lines(
    evaluation_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    run = get_evaluation_run(
        db, organization_id=current_user.organization_id, evaluation_id=evaluation_id
    )
    snap = run.result_payload or {}
    return make_response(
        {
            "evaluationId": str(run.id),
            "lineQuantities": snap.get("lineQuantities", []),
            "linePrices": snap.get("linePrices", []),
            "invoiceEvaluations": snap.get("invoiceEvaluations", []),
        }
    )


@router.get("/evaluations/{evaluation_id}/exposure")
def api_get_evaluation_exposure(
    evaluation_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    run = get_evaluation_run(
        db, organization_id=current_user.organization_id, evaluation_id=evaluation_id
    )
    snap = run.result_payload or {}
    return make_response(
        {
            "evaluationId": str(run.id),
            "overallOutcome": run.outcome,
            "evidenceCompletenessPct": str(run.evidence_completeness_pct),
            "exposure": snap.get("exposure"),
            "paymentReconciliation": snap.get("paymentReconciliation"),
        }
    )


@router.get("/evaluations/{evaluation_id}/trace")
def api_get_evaluation_trace(
    evaluation_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    run = get_evaluation_run(
        db, organization_id=current_user.organization_id, evaluation_id=evaluation_id
    )
    snap = run.result_payload or {}
    return make_response(
        {
            "evaluationId": str(run.id),
            "ruleVersion": run.rule_version,
            "evidenceFingerprint": run.evidence_fingerprint,
            "calculationTrace": snap.get("calculationTrace", []),
            "evidenceProvenance": snap.get("evidenceProvenance", []),
        }
    )


@router.get("/evaluations/{evaluation_id}/rules")
def api_get_evaluation_rules(
    evaluation_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    checks = get_evaluation_checks(
        db, organization_id=current_user.organization_id, evaluation_id=evaluation_id
    )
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


@router.get("/evaluations/{evaluation_id}/unresolved")
def api_get_evaluation_unresolved(
    evaluation_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    run = get_evaluation_run(
        db, organization_id=current_user.organization_id, evaluation_id=evaluation_id
    )
    snap = run.result_payload or {}
    return make_response(
        {
            "evaluationId": str(run.id),
            "unresolvedConditions": snap.get("unresolvedConditions", []),
        }
    )


@router.post("/evaluations/{evaluation_id}/checks/{check_id}/escalate")
def api_escalate_check_to_case(
    evaluation_id: UUID,
    check_id: UUID,
    current_user: CurrentUser = Depends(require_permission("case:create")),
    db: Session = Depends(get_db),
):
    res = escalate_check_to_case(
        db,
        actor=current_user,
        evaluation_id=evaluation_id,
        check_id=check_id,
    )
    return make_response(res.payload)
