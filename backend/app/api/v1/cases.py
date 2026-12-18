import hashlib
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional
from uuid import UUID, uuid4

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
from app.core.money import quantize_ledger, validate_currency
from app.core.schemas import ApiException, ApiModel, make_response
from app.core.security import CurrentUser, get_current_user, require_permission
from app.models.entities import (
    ApprovalWorkflow,
    AssuranceCase,
    Contract,
    EvidenceItem,
    RecoveryClaim,
    Supplier,
)
from app.modules.cases.fsm import (
    CaseLifecycleState,
    TransitionContext,
    lifecycle_to_ui_status,
    validate_case_transition,
)

router = APIRouter(tags=["Supplier Assurance Cases"])


class CreateCaseRequest(ApiModel):
    title: str = Field(min_length=5, max_length=255)
    supplier_id: UUID
    contract_id: UUID
    domain: str = Field(default="Goods Assurance")
    severity: str = Field(default="High")
    claim_amount_usd: Decimal = Field(ge=Decimal("0"))
    target_resolution_date: date
    owner: str = Field(min_length=2, max_length=200)
    clause_citations: list[str] = Field(default_factory=list)
    next_action: str = Field(default="Assign analyst and collect primary ERP/GRN evidence")


class CaseTransitionRequest(ApiModel):
    target_state: CaseLifecycleState
    reason: str = ""


class AddEvidenceRequest(ApiModel):
    field_label: str = Field(min_length=2, max_length=200)
    contract_expectation: str = Field(min_length=1, max_length=255)
    observed_value: str = Field(min_length=1, max_length=255)
    source_system: str = Field(min_length=2, max_length=100)
    source_ref: str = Field(min_length=2, max_length=120)
    document_id: Optional[UUID] = None
    transaction_id: Optional[UUID] = None


class VerifyEvidenceRequest(ApiModel):
    verified: bool


class RecordSettlementRequest(ApiModel):
    mechanism: str = Field(default="Credit Note")
    currency: str = Field(default="USD")
    recovered_amount_usd: Decimal = Field(gt=Decimal("0"))
    adjustment_amount_usd: Decimal = Field(default=Decimal("0.0000"))
    settlement_ref: str = Field(min_length=3, max_length=120)
    is_simulated: bool = True


class UpdateCapaRequest(ApiModel):
    capa_completed: bool


def _serialize_case(ac: AssuranceCase, supplier: Supplier, contract: Contract, evidence_count: int) -> dict:
    return {
        "id": str(ac.id),
        "caseNumber": ac.case_number,
        "title": ac.title,
        "supplierId": str(ac.supplier_id),
        "supplierName": supplier.legal_name,
        "contractId": str(ac.contract_id),
        "contractNumber": contract.contract_number,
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
        "evidenceCount": evidence_count,
        "clauseCitations": ac.clause_citations,
        "nextAction": ac.next_action,
        "capaCompleted": ac.capa_completed,
        "closedAt": ac.closed_at.isoformat() if ac.closed_at else None,
    }


def _load_case_for_tenant(db: Session, case_id: UUID, organization_id: UUID) -> tuple[AssuranceCase, Supplier, Contract]:
    row = db.execute(
        select(AssuranceCase, Supplier, Contract)
        .join(Supplier, AssuranceCase.supplier_id == Supplier.id)
        .join(Contract, AssuranceCase.contract_id == Contract.id)
        .where(
            AssuranceCase.id == case_id,
            AssuranceCase.organization_id == organization_id,
        )
    ).one_or_none()
    if row is None:
        raise ApiException(
            status_code=404,
            code="CASE_NOT_FOUND",
            message=f"Assurance case '{case_id}' was not found.",
        )
    return row


@router.get("/assurance/cases")
def list_cases(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(AssuranceCase, Supplier, Contract)
        .join(Supplier, AssuranceCase.supplier_id == Supplier.id)
        .join(Contract, AssuranceCase.contract_id == Contract.id)
        .where(AssuranceCase.organization_id == current_user.organization_id)
        .order_by(AssuranceCase.opened_at.desc())
    ).all()

    results = []
    for ac, supplier, contract in rows:
        ev_count = db.execute(
            select(func.count(EvidenceItem.id)).where(
                EvidenceItem.case_id == ac.id,
                EvidenceItem.organization_id == current_user.organization_id,
            )
        ).scalar_one()
        results.append(_serialize_case(ac, supplier, contract, int(ev_count)))

    return make_response(results)


@router.post("/assurance/cases", status_code=201)
def create_case(
    payload: CreateCaseRequest,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    current_user: CurrentUser = Depends(require_permission("case:create")),
    db: Session = Depends(get_db),
):
    payload_dict = payload.model_dump(mode="json")
    cached = lookup_idempotent_response(
        db,
        organization_id=current_user.organization_id,
        idempotency_key=idempotency_key,
        endpoint="POST /api/v1/assurance/cases",
        request_payload=payload_dict,
    )
    if cached is not None:
        return cached

    supplier = db.execute(
        select(Supplier).where(
            Supplier.id == payload.supplier_id,
            Supplier.organization_id == current_user.organization_id,
        )
    ).scalar_one_or_none()
    contract = db.execute(
        select(Contract).where(
            Contract.id == payload.contract_id,
            Contract.organization_id == current_user.organization_id,
        )
    ).scalar_one_or_none()
    if supplier is None or contract is None:
        raise ApiException(
            status_code=404,
            code="SUPPLIER_OR_CONTRACT_NOT_FOUND",
            message="Supplier or contract not found in your organization.",
        )

    existing_count = db.execute(
        select(func.count(AssuranceCase.id)).where(
            AssuranceCase.organization_id == current_user.organization_id
        )
    ).scalar_one()
    case_number = f"SAC-2026-{int(existing_count) + 101:03d}"

    ac = AssuranceCase(
        organization_id=current_user.organization_id,
        supplier_id=supplier.id,
        contract_id=contract.id,
        case_number=case_number,
        title=payload.title.strip(),
        business_module=payload.domain,
        lifecycle_state=CaseLifecycleState.POTENTIAL_EXCEPTION.value,
        classification="POTENTIAL_EXCEPTION",
        priority=payload.severity,
        claim_amount=payload.claim_amount_usd,
        agreed_recovery=Decimal("0.0000"),
        owner_id=current_user.id,
        owner_name=payload.owner.strip(),
        target_resolution_date=payload.target_resolution_date,
        clause_citations=payload.clause_citations,
        next_action=payload.next_action,
    )
    db.add(ac)
    db.flush()

    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="Assurance Cases",
        action="ASSURANCE_CASE_CREATED",
        entity_type="AssuranceCase",
        entity_ref=ac.case_number,
        details=f"Opened Supplier Assurance Case {ac.case_number} in state POTENTIAL_EXCEPTION (${ac.claim_amount}).",
        after_state={"lifecycleState": ac.lifecycle_state, "classification": ac.classification},
    )

    response = make_response(_serialize_case(ac, supplier, contract, 0))
    store_idempotent_response(
        db,
        organization_id=current_user.organization_id,
        idempotency_key=idempotency_key,
        endpoint="POST /api/v1/assurance/cases",
        request_payload=payload_dict,
        status_code=201,
        response_body=response,
    )
    db.commit()
    return response


@router.get("/assurance/cases/{case_id}")
def get_case_detail(
    case_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ac, supplier, contract = _load_case_for_tenant(db, case_id, current_user.organization_id)

    evidence = db.execute(
        select(EvidenceItem)
        .where(
            EvidenceItem.case_id == ac.id,
            EvidenceItem.organization_id == current_user.organization_id,
        )
        .order_by(EvidenceItem.created_at)
    ).scalars().all()

    claims = db.execute(
        select(RecoveryClaim)
        .where(
            RecoveryClaim.case_id == ac.id,
            RecoveryClaim.organization_id == current_user.organization_id,
        )
        .order_by(RecoveryClaim.created_at.desc())
    ).scalars().all()

    approvals = db.execute(
        select(ApprovalWorkflow)
        .where(
            ApprovalWorkflow.case_id == ac.id,
            ApprovalWorkflow.organization_id == current_user.organization_id,
        )
        .order_by(ApprovalWorkflow.submitted_at.desc())
    ).scalars().all()

    verified_count = sum(1 for e in evidence if e.verified_by_human)
    has_approved = any(a.status == "Approved" for a in approvals)
    has_settled = any(c.status == "Settled" for c in claims)

    closure_gates = [
        {
            "id": "gate-evidence",
            "label": "Primary Evidence Verified by Analyst",
            "satisfied": verified_count >= 1,
            "requirement": "At least one provenance-tracked evidence item signed off.",
        },
        {
            "id": "gate-approval",
            "label": "Segregated Financial Recovery Approval",
            "satisfied": has_approved,
            "requirement": "Independent approver sign-off enforcing Segregation of Duties.",
        },
        {
            "id": "gate-capa",
            "label": "Corrective Action (CAPA) Verified",
            "satisfied": ac.capa_completed,
            "requirement": "Supplier corrective action completed and verified.",
        },
        {
            "id": "gate-settlement",
            "label": "Recovery Settlement Recorded",
            "satisfied": has_settled,
            "requirement": "Credit note or simulated settlement recorded with reference.",
        },
    ]
    satisfied_gates = sum(1 for g in closure_gates if g["satisfied"])

    return make_response(
        {
            "assuranceCase": _serialize_case(ac, supplier, contract, len(evidence)),
            "evidenceComparisons": [
                {
                    "id": str(e.id),
                    "fieldLabel": e.field_label,
                    "contractExpectation": e.contract_expectation,
                    "observedValue": e.observed_value,
                    "sourceSystem": e.source_system,
                    "sourceRef": e.source_ref,
                    "provenanceHash": e.provenance_hash,
                    "verifiedByHuman": e.verified_by_human,
                    "verifiedAt": e.verified_at.isoformat() if e.verified_at else None,
                }
                for e in evidence
            ],
            "recoveryClaims": [
                {
                    "id": str(c.id),
                    "claimRef": c.claim_ref,
                    "mechanism": c.mechanism,
                    "claimAmountUsd": float(c.claim_amount),
                    "recoveredAmountUsd": float(c.recovered_amount),
                    "status": c.status,
                    "settlementRef": c.settlement_ref,
                    "isSimulated": c.is_simulated,
                }
                for c in claims
            ],
            "closureGates": closure_gates,
            "closureReadiness": {
                "ready": satisfied_gates == len(closure_gates),
                "satisfiedCount": satisfied_gates,
                "totalCount": len(closure_gates),
            },
        }
    )


@router.post("/assurance/cases/{case_id}/transition")
def transition_case_state(
    case_id: UUID,
    payload: CaseTransitionRequest,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ac, supplier, contract = _load_case_for_tenant(db, case_id, current_user.organization_id)

    evidence = db.execute(
        select(EvidenceItem).where(
            EvidenceItem.case_id == ac.id,
            EvidenceItem.organization_id == current_user.organization_id,
        )
    ).scalars().all()
    verified_count = sum(1 for e in evidence if e.verified_by_human)

    # Check whether newly linked AND human-verified evidence exists since entering EVIDENCE_INSUFFICIENT
    has_new_verified_since_insufficient = False
    if ac.evidence_insufficient_since is not None:
        since = ac.evidence_insufficient_since
        has_new_verified_since_insufficient = any(
            e.verified_by_human
            and e.verified_at is not None
            and e.created_at >= since
            and e.verified_at >= since
            for e in evidence
        )
    else:
        has_new_verified_since_insufficient = verified_count >= 1

    approvals = db.execute(
        select(ApprovalWorkflow)
        .where(
            ApprovalWorkflow.case_id == ac.id,
            ApprovalWorkflow.organization_id == current_user.organization_id,
        )
        .order_by(ApprovalWorkflow.submitted_at.desc())
    ).scalars().all()
    has_approved = any(a.status == "Approved" for a in approvals)
    latest_submitter_id = approvals[0].submitted_by_id if approvals else None

    claims = db.execute(
        select(RecoveryClaim).where(
            RecoveryClaim.case_id == ac.id,
            RecoveryClaim.organization_id == current_user.organization_id,
        )
    ).scalars().all()
    has_settled = any(c.status == "Settled" for c in claims)

    ctx = TransitionContext(
        current_state=CaseLifecycleState(ac.lifecycle_state),
        target_state=payload.target_state,
        actor=current_user,
        reason=payload.reason,
        verified_evidence_count=verified_count,
        has_new_verified_evidence_since_insufficient=has_new_verified_since_insufficient,
        claim_amount=ac.claim_amount,
        has_approved_workflow=has_approved,
        latest_workflow_submitter_id=latest_submitter_id,
        has_settled_recovery=has_settled,
        capa_completed=ac.capa_completed,
    )

    try:
        new_classification = validate_case_transition(ctx)
    except ApiException as exc:
        write_audit_log(
            db,
            organization_id=current_user.organization_id,
            actor=current_user,
            module="Assurance Cases",
            action="CASE_TRANSITION_REJECTED",
            entity_type="AssuranceCase",
            entity_ref=ac.case_number,
            outcome="Rejected",
            details=f"Blocked {ac.lifecycle_state} -> {payload.target_state.value}: {exc.message}",
        )
        db.commit()
        raise

    before = {"lifecycleState": ac.lifecycle_state, "classification": ac.classification}
    ac.lifecycle_state = payload.target_state.value
    ac.classification = new_classification
    if payload.target_state == CaseLifecycleState.EVIDENCE_INSUFFICIENT:
        ac.evidence_insufficient_since = datetime.now(timezone.utc)
    elif payload.target_state == CaseLifecycleState.CLOSED:
        ac.closed_at = datetime.now(timezone.utc)

    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="Assurance Cases",
        action="CASE_STATE_TRANSITIONED",
        entity_type="AssuranceCase",
        entity_ref=ac.case_number,
        outcome="Success",
        details=payload.reason or f"Transitioned {before['lifecycleState']} -> {ac.lifecycle_state}.",
        before_state=before,
        after_state={"lifecycleState": ac.lifecycle_state, "classification": ac.classification},
    )
    db.commit()
    db.refresh(ac)
    return make_response(_serialize_case(ac, supplier, contract, len(evidence)))


@router.post("/assurance/cases/{case_id}/evidence", status_code=201)
def add_case_evidence(
    case_id: UUID,
    payload: AddEvidenceRequest,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ac, _, _ = _load_case_for_tenant(db, case_id, current_user.organization_id)
    provenance_hash = hashlib.sha256(
        f"{ac.id}:{payload.source_system}:{payload.source_ref}:{payload.observed_value}".encode("utf-8")
    ).hexdigest()

    item = EvidenceItem(
        organization_id=current_user.organization_id,
        case_id=ac.id,
        document_id=payload.document_id,
        transaction_id=payload.transaction_id,
        field_label=payload.field_label,
        contract_expectation=payload.contract_expectation,
        observed_value=payload.observed_value,
        source_system=payload.source_system,
        source_ref=payload.source_ref,
        provenance_hash=provenance_hash,
        verified_by_human=False,
    )
    db.add(item)
    db.flush()

    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="Assurance Cases",
        action="CASE_EVIDENCE_ATTACHED",
        entity_type="EvidenceItem",
        entity_ref=ac.case_number,
        details=f"Attached evidence '{item.field_label}' from {item.source_system} ({item.source_ref}).",
    )
    db.commit()
    return make_response(
        {
            "id": str(item.id),
            "fieldLabel": item.field_label,
            "contractExpectation": item.contract_expectation,
            "observedValue": item.observed_value,
            "sourceSystem": item.source_system,
            "sourceRef": item.source_ref,
            "provenanceHash": item.provenance_hash,
            "verifiedByHuman": item.verified_by_human,
        }
    )


@router.patch("/assurance/cases/{case_id}/evidence/{evidence_id}")
def verify_case_evidence(
    case_id: UUID,
    evidence_id: UUID,
    payload: VerifyEvidenceRequest,
    current_user: CurrentUser = Depends(require_permission("case:verify_evidence")),
    db: Session = Depends(get_db),
):
    ac, _, _ = _load_case_for_tenant(db, case_id, current_user.organization_id)
    item = db.execute(
        select(EvidenceItem).where(
            EvidenceItem.id == evidence_id,
            EvidenceItem.case_id == ac.id,
            EvidenceItem.organization_id == current_user.organization_id,
        )
    ).scalar_one_or_none()
    if item is None:
        raise ApiException(
            status_code=404,
            code="EVIDENCE_NOT_FOUND",
            message="Evidence item not found on this case.",
        )

    item.verified_by_human = payload.verified
    item.verified_by_id = current_user.id if payload.verified else None
    item.verified_at = datetime.now(timezone.utc) if payload.verified else None

    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="Assurance Cases",
        action="CASE_EVIDENCE_VERIFIED" if payload.verified else "CASE_EVIDENCE_UNVERIFIED",
        entity_type="EvidenceItem",
        entity_ref=ac.case_number,
        details=f"Evidence '{item.field_label}' marked verified={payload.verified}.",
    )
    db.commit()
    return make_response(
        {
            "id": str(item.id),
            "verifiedByHuman": item.verified_by_human,
            "verifiedAt": item.verified_at.isoformat() if item.verified_at else None,
        }
    )


@router.post("/assurance/cases/{case_id}/settlement", status_code=201)
def record_recovery_settlement(
    case_id: UUID,
    payload: RecordSettlementRequest,
    current_user: CurrentUser = Depends(require_permission("recovery:record_settlement")),
    db: Session = Depends(get_db),
):
    ac, _, _ = _load_case_for_tenant(db, case_id, current_user.organization_id)
    if ac.claim_amount <= Decimal("0"):
        raise ApiException(
            status_code=422,
            code="POSITIVE_CLAIM_AMOUNT_REQUIRED",
            message="Recovery claim requires a positive Decimal claim_amount on the case.",
        )

    currency = validate_currency(payload.currency)
    recovered_dec = quantize_ledger(payload.recovered_amount_usd, field_name="recoveredAmountUsd")
    adjustment_dec = quantize_ledger(payload.adjustment_amount_usd, field_name="adjustmentAmountUsd")
    claim_ref = f"RCV-{uuid4().hex[:6].upper()}"
    claim = RecoveryClaim(
        organization_id=current_user.organization_id,
        case_id=ac.id,
        claim_ref=claim_ref,
        mechanism=payload.mechanism,
        currency=currency,
        claim_amount=quantize_ledger(ac.claim_amount, field_name="claimAmount"),
        adjustment_amount=adjustment_dec,
        recovered_amount=recovered_dec,
        status="Settled",
        settlement_ref=payload.settlement_ref.strip(),
        is_simulated=payload.is_simulated,
        finance_owner=current_user.full_name,
    )
    db.add(claim)
    ac.agreed_recovery = recovered_dec

    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="Assurance Cases",
        action="RECOVERY_SETTLEMENT_RECORDED",
        entity_type="RecoveryClaim",
        entity_ref=ac.case_number,
        details=(
            f"Recorded {'SIMULATED ' if payload.is_simulated else ''}settlement {payload.settlement_ref} "
            f"for {currency} {recovered_dec} (adjustment {adjustment_dec}) via {payload.mechanism}."
        ),
        after_state={
            "claimRef": claim_ref,
            "currency": currency,
            "recoveredAmount": str(recovered_dec),
            "adjustmentAmount": str(adjustment_dec),
            "isSimulated": payload.is_simulated,
        },
    )
    db.commit()
    return make_response(
        {
            "id": str(claim.id),
            "claimRef": claim.claim_ref,
            "mechanism": claim.mechanism,
            "currency": claim.currency,
            "claimAmountExact": str(claim.claim_amount),
            "adjustmentAmountExact": str(claim.adjustment_amount),
            "recoveredAmountExact": str(claim.recovered_amount),
            "recoveredAmountUsd": float(claim.recovered_amount),
            "status": claim.status,
            "settlementRef": claim.settlement_ref,
            "isSimulated": claim.is_simulated,
        }
    )


@router.patch("/assurance/cases/{case_id}/capa")
def update_case_capa(
    case_id: UUID,
    payload: UpdateCapaRequest,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ac, _, _ = _load_case_for_tenant(db, case_id, current_user.organization_id)
    ac.capa_completed = payload.capa_completed
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="Assurance Cases",
        action="CASE_CAPA_UPDATED",
        entity_type="AssuranceCase",
        entity_ref=ac.case_number,
        details=f"Set capaCompleted={payload.capa_completed} on {ac.case_number}.",
    )
    db.commit()
    return make_response({"id": str(ac.id), "capaCompleted": ac.capa_completed})
