from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Header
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
from app.models.entities import ApprovalWorkflow, AssuranceCase

router = APIRouter(tags=["Workflows & Approvals (SoD)"])


class CreateApprovalRequest(ApiModel):
    case_id: Optional[UUID] = None
    title: str = Field(min_length=4, max_length=255)
    workflow_type: str = Field(default="Recovery Claim Issuance")
    supplier_name: str = Field(min_length=2, max_length=255)
    contract_number: str = Field(min_length=2, max_length=100)
    amount_usd: Decimal = Field(ge=Decimal("0"))
    approver_role: str = Field(default="FINANCE_CONTROLLER")
    assigned_approver: str = Field(default="Richard Sterling")


class DecideApprovalRequest(ApiModel):
    status: str = Field(pattern="^(Approved|Changes Requested|Escalated)$")
    decision_note: str = ""


def _serialize_approval(item: ApprovalWorkflow) -> dict:
    return {
        "id": str(item.id),
        "workflowCode": item.workflow_code,
        "caseId": str(item.case_id) if item.case_id else None,
        "title": item.title,
        "workflowType": item.workflow_type,
        "supplierName": item.supplier_name,
        "contractNumber": item.contract_number,
        "amountUsd": float(item.amount),
        "currentStage": item.current_stage,
        "approverRole": item.approver_role,
        "assignedApprover": item.assigned_approver,
        "submittedBy": item.submitted_by_name,
        "submittedById": str(item.submitted_by_id),
        "decidedBy": item.decided_by_name,
        "decidedById": str(item.decided_by_id) if item.decided_by_id else None,
        "submittedAt": item.submitted_at.isoformat(),
        "slaDueDate": item.sla_due_date.isoformat(),
        "status": item.status,
    }


@router.get("/workflows/approvals")
def list_approvals(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(ApprovalWorkflow)
        .where(ApprovalWorkflow.organization_id == current_user.organization_id)
        .order_by(ApprovalWorkflow.submitted_at.desc())
    ).scalars().all()
    return make_response([_serialize_approval(r) for r in rows])


@router.get("/workflows/inbox")
def get_workflows_inbox(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    approvals = db.execute(
        select(ApprovalWorkflow)
        .where(ApprovalWorkflow.organization_id == current_user.organization_id)
        .order_by(ApprovalWorkflow.submitted_at.desc())
    ).scalars().all()

    pending_count = sum(1 for a in approvals if a.status == "Pending Approval")
    escalated_count = sum(1 for a in approvals if a.status == "Escalated")
    pending_amount = sum(
        (a.amount for a in approvals if a.status == "Pending Approval"), Decimal("0.00")
    )

    return make_response(
        {
            "approvals": [_serialize_approval(a) for a in approvals],
            "tasks": [],
            "summary": {
                "pendingApprovals": pending_count,
                "assignedInvestigations": 0,
                "clarificationsPending": 0,
                "escalatedItems": escalated_count,
                "pendingRecoveryValueUsd": float(pending_amount),
            },
        }
    )


@router.post("/workflows/approvals", status_code=201)
def create_approval_workflow(
    payload: CreateApprovalRequest,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    payload_dict = payload.model_dump(mode="json")
    cached = lookup_idempotent_response(
        db,
        organization_id=current_user.organization_id,
        idempotency_key=idempotency_key,
        endpoint="POST /api/v1/workflows/approvals",
        request_payload=payload_dict,
    )
    if cached is not None:
        return cached

    if payload.case_id:
        ac = db.execute(
            select(AssuranceCase).where(
                AssuranceCase.id == payload.case_id,
                AssuranceCase.organization_id == current_user.organization_id,
            )
        ).scalar_one_or_none()
        if ac is None:
            raise ApiException(
                status_code=404,
                code="CASE_NOT_FOUND",
                message="Linked assurance case was not found in your organization.",
            )

    count = db.execute(
        select(func.count(ApprovalWorkflow.id)).where(
            ApprovalWorkflow.organization_id == current_user.organization_id
        )
    ).scalar_one()
    code = f"APR-2026-{int(count) + 101:03d}"

    wf = ApprovalWorkflow(
        organization_id=current_user.organization_id,
        case_id=payload.case_id,
        workflow_code=code,
        title=payload.title.strip(),
        workflow_type=payload.workflow_type,
        supplier_name=payload.supplier_name.strip(),
        contract_number=payload.contract_number.strip(),
        amount=payload.amount_usd,
        current_stage="Stage 1 — Finance & Commercial Review",
        approver_role=payload.approver_role,
        assigned_approver=payload.assigned_approver,
        submitted_by_id=current_user.id,
        submitted_by_name=current_user.full_name,
        status="Pending Approval",
        sla_due_date=date.today() + timedelta(days=5),
    )
    db.add(wf)
    db.flush()

    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="Workflows",
        action="APPROVAL_SUBMITTED",
        entity_type="ApprovalWorkflow",
        entity_ref=wf.workflow_code,
        details=f"Submitted approval workflow {wf.workflow_code} for ${wf.amount}.",
    )

    response = make_response(_serialize_approval(wf))
    store_idempotent_response(
        db,
        organization_id=current_user.organization_id,
        idempotency_key=idempotency_key,
        endpoint="POST /api/v1/workflows/approvals",
        request_payload=payload_dict,
        status_code=201,
        response_body=response,
    )
    db.commit()
    return response


@router.patch("/workflows/approvals/{approval_id}")
def decide_approval_workflow(
    approval_id: UUID,
    payload: DecideApprovalRequest,
    current_user: CurrentUser = Depends(require_permission("workflow:approve_recovery")),
    db: Session = Depends(get_db),
):
    """Backend-enforced Segregation of Duties: submitter cannot approve or reject their own request."""
    wf = db.execute(
        select(ApprovalWorkflow).where(
            ApprovalWorkflow.id == approval_id,
            ApprovalWorkflow.organization_id == current_user.organization_id,
        )
    ).scalar_one_or_none()
    if wf is None:
        raise ApiException(
            status_code=404,
            code="APPROVAL_NOT_FOUND",
            message=f"Approval workflow '{approval_id}' was not found.",
        )

    # STRICT SEGREGATION OF DUTIES CHECK
    if wf.submitted_by_id == current_user.id:
        write_audit_log(
            db,
            organization_id=current_user.organization_id,
            actor=current_user,
            module="Workflows",
            action="SOD_SELF_APPROVAL_BLOCKED",
            entity_type="ApprovalWorkflow",
            entity_ref=wf.workflow_code,
            outcome="Flagged",
            details=(
                f"Blocked Segregation of Duties violation: {current_user.full_name} attempted "
                f"to decide own submission {wf.workflow_code}."
            ),
        )
        db.commit()
        raise ApiException(
            status_code=403,
            code="SOD_VIOLATION",
            message=(
                "Segregation of Duties violation: you submitted this approval request and "
                "cannot decide on it. Route to an independent approver."
            ),
        )

    before = {"status": wf.status}
    wf.status = payload.status
    wf.decided_by_id = current_user.id
    wf.decided_by_name = current_user.full_name
    wf.decision_note = payload.decision_note
    wf.decided_at = datetime.now(timezone.utc)

    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="Workflows",
        action=f"APPROVAL_{payload.status.upper().replace(' ', '_')}",
        entity_type="ApprovalWorkflow",
        entity_ref=wf.workflow_code,
        outcome="Success",
        details=payload.decision_note
        or f"{current_user.full_name} marked {wf.workflow_code} as {payload.status}.",
        before_state=before,
        after_state={"status": wf.status, "decidedBy": current_user.full_name},
    )
    db.commit()
    db.refresh(wf)
    return make_response(_serialize_approval(wf))
