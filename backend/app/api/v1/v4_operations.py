"""FastAPI Router for SCC V4 Wave 4 — Durable Assurance Findings & M:N Cases (GAP-03),
A01/X15 Credit Entitlements & Applications, Outbound Communication (GAP-07),
Continuous Monitoring (GAP-06), and Governed Spend Facts (GAP-08/D12).

Mounted at `/api/v1/v4/operations`. Backed 100% by PostgreSQL with tenant RLS (`app.current_tenant_id`).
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
from app.models.v4_canonical_schemas import (
    CanonicalAssuranceCase,
    CanonicalEvaluationResult,
    CanonicalEvaluationRun,
)
from app.models.v4_assurance_ops_analytics import (
    V4CaseFindingORM,
    V4CommunicationMessageORM,
    V4CommunicationThreadORM,
    V4CreditApplicationORM,
    V4CreditEntitlementORM,
    V4EvaluationRunORM,
    V4FindingORM,
    V4MonitoringAlertORM,
    V4MonitoringRuleORM,
    V4SpendFactORM,
)

router = APIRouter(
    prefix="/v4/operations",
    tags=["V4 Assurance Findings, A01 Credit Recovery, Comm, Monitoring & Analytics"],
)


@router.get("/summary")
def api_get_v4_operations_summary(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    oid = current_user.organization_id
    findings = db.scalars(select(V4FindingORM).where(V4FindingORM.organization_id == oid).order_by(V4FindingORM.created_at.desc())).all()
    credits = db.scalars(select(V4CreditEntitlementORM).where(V4CreditEntitlementORM.organization_id == oid).order_by(V4CreditEntitlementORM.due_date)).all()
    threads = db.scalars(select(V4CommunicationThreadORM).where(V4CommunicationThreadORM.organization_id == oid).order_by(V4CommunicationThreadORM.created_at.desc())).all()
    rules = db.scalars(select(V4MonitoringRuleORM).where(V4MonitoringRuleORM.organization_id == oid).order_by(V4MonitoringRuleORM.rule_code)).all()
    alerts = db.scalars(select(V4MonitoringAlertORM).where(V4MonitoringAlertORM.organization_id == oid).order_by(V4MonitoringAlertORM.triggered_at.desc())).all()
    spend = db.scalars(select(V4SpendFactORM).where(V4SpendFactORM.organization_id == oid).order_by(V4SpendFactORM.period_month.desc())).all()
    canon_eval_runs = db.scalars(select(CanonicalEvaluationRun)).all()
    canon_eval_results = db.scalars(select(CanonicalEvaluationResult)).all()
    canon_cases = db.scalars(select(CanonicalAssuranceCase)).all()
    return make_response(
        {
            "canonicalAssurance": {
                "evaluationRuns": len(canon_eval_runs),
                "evaluationResults": len(canon_eval_results),
                "assuranceCases": len(canon_cases),
            },
            "findings": [
                {
                    "id": str(f.id),
                    "findingCode": f.finding_code,
                    "ruleId": f.rule_id,
                    "scenarioCode": f.scenario_code,
                    "severity": f.severity,
                    "status": f.status,
                    "financialExposureAmount": str(f.financial_exposure_amount),
                    "currencyCode": f.currency_code,
                    "explanation": f.explanation,
                }
                for f in findings
            ],
            "creditEntitlements": [
                {
                    "id": str(c.id),
                    "entitlementCode": c.entitlement_code,
                    "entitledAmount": str(c.entitled_amount),
                    "appliedAmount": str(c.applied_amount),
                    "remainingAmount": str(c.entitled_amount - c.applied_amount),
                    "currencyCode": c.currency_code,
                    "dueDate": c.due_date.isoformat(),
                    "status": c.status,
                }
                for c in credits
            ],
            "communicationThreads": [
                {"id": str(t.id), "threadCode": t.thread_code, "subject": t.subject, "channel": t.channel, "status": t.status}
                for t in threads
            ],
            "monitoringRules": [
                {"id": str(r.id), "ruleCode": r.rule_code, "name": r.name, "monitorType": r.monitor_type, "leadTimeDays": r.lead_time_days, "severity": r.severity}
                for r in rules
            ],
            "monitoringAlerts": [
                {"id": str(a.id), "subjectEntityType": a.subject_entity_type, "dueDate": a.due_date.isoformat(), "status": a.status, "alertMessage": a.alert_message}
                for a in alerts
            ],
            "spendFacts": [
                {
                    "id": str(s.id),
                    "periodMonth": s.period_month,
                    "currencyCode": s.currency_code,
                    "poCommittedAmount": str(s.po_committed_amount),
                    "grnAcceptedAmount": str(s.grn_accepted_amount),
                    "invoicedAmount": str(s.invoiced_amount),
                    "creditedAmount": str(s.credited_amount),
                    "paidAmount": str(s.paid_amount),
                    "netReconciledSpend": str(s.invoiced_amount - s.credited_amount),
                }
                for s in spend
            ],
        }
    )


class CreateEvalRunAndFindingRequest(BaseModel):
    run_code: str = Field(..., min_length=2, max_length=80)
    finding_code: str = Field(..., min_length=2, max_length=80)
    rule_id: str = Field(..., min_length=2, max_length=64)
    scenario_code: str = Field(default="C01", max_length=32)
    severity: str = Field(default="HIGH", max_length=24)
    financial_exposure_amount: Decimal = Field(default=Decimal("0.0000"), ge=0)
    currency_code: str = Field(default="USD", min_length=3, max_length=3)
    explanation: str = Field(..., min_length=3)
    supplier_legal_entity_id: Optional[UUID] = None
    contract_id: Optional[UUID] = None


class CreateCreditEntitlementRequest(BaseModel):
    entitlement_code: str = Field(..., min_length=2, max_length=80)
    entitled_amount: Decimal = Field(..., gt=0)
    currency_code: str = Field(default="USD", min_length=3, max_length=3)
    due_date: date
    finding_id: Optional[UUID] = None
    supplier_legal_entity_id: Optional[UUID] = None
    contract_id: Optional[UUID] = None


class ApplyCreditNoteRequest(BaseModel):
    credit_note_number: str = Field(..., min_length=2, max_length=80)
    applied_amount: Decimal = Field(..., gt=0)
    payment_reference: Optional[str] = None


class CreateOutboundThreadRequest(BaseModel):
    thread_code: str = Field(..., min_length=2, max_length=80)
    subject: str = Field(..., min_length=2, max_length=240)
    case_id: Optional[UUID] = None
    supplier_legal_entity_id: Optional[UUID] = None
    recipient_addresses: list[str] = Field(..., min_length=1)
    body_text: str = Field(..., min_length=2)


class CreateMonitoringRuleRequest(BaseModel):
    rule_code: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=160)
    monitor_type: str = Field(..., pattern="^(CONTRACT_EXPIRY|CERT_EXPIRY|CREDIT_OVERDUE|DELIVERY_DELAY|OBLIGATION_DEADLINE)$")
    lead_time_days: int = Field(default=30, ge=0)
    severity: str = Field(default="MEDIUM", max_length=24)


class RecordSpendFactRequest(BaseModel):
    period_month: str = Field(..., pattern="^\\d{4}-\\d{2}$")
    currency_code: str = Field(default="USD", min_length=3, max_length=3)
    po_committed_amount: Decimal = Field(default=Decimal("0.0000"), ge=0)
    grn_accepted_amount: Decimal = Field(default=Decimal("0.0000"), ge=0)
    invoiced_amount: Decimal = Field(default=Decimal("0.0000"), ge=0)
    credited_amount: Decimal = Field(default=Decimal("0.0000"), ge=0)
    paid_amount: Decimal = Field(default=Decimal("0.0000"), ge=0)
    corporate_org_id: Optional[UUID] = None
    supplier_legal_entity_id: Optional[UUID] = None
    contract_id: Optional[UUID] = None


@router.post("/findings", status_code=201)
def api_record_v4_finding(
    payload: CreateEvalRunAndFindingRequest,
    current_user: CurrentUser = Depends(require_permission("investigation:run_on_demand")),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    run = db.scalar(
        select(V4EvaluationRunORM).where(
            V4EvaluationRunORM.organization_id == current_user.organization_id,
            V4EvaluationRunORM.run_code == payload.run_code,
        )
    )
    if run is None:
        run = V4EvaluationRunORM(
            id=uuid4(),
            organization_id=current_user.organization_id,
            run_code=payload.run_code,
            status="COMPLETED",
            completed_at=datetime.now(timezone.utc),
        )
        db.add(run)
        db.flush()
    finding = V4FindingORM(
        id=uuid4(),
        organization_id=current_user.organization_id,
        evaluation_run_id=run.id,
        finding_code=payload.finding_code,
        rule_id=payload.rule_id,
        scenario_code=payload.scenario_code,
        severity=payload.severity,
        supplier_legal_entity_id=payload.supplier_legal_entity_id,
        contract_id=payload.contract_id,
        financial_exposure_amount=payload.financial_exposure_amount,
        currency_code=payload.currency_code.upper(),
        explanation=payload.explanation,
    )
    db.add(finding)
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="V4_OPERATIONS",
        action="V4_FINDING_RECORDED",
        entity_type="v4_findings",
        entity_ref=finding.finding_code,
        details=f"Recorded V4 finding {finding.finding_code} ({finding.scenario_code}, exposure={finding.financial_exposure_amount} {finding.currency_code})",
        after_state={"id": str(finding.id), "finding_code": finding.finding_code, "exposure": str(finding.financial_exposure_amount)},
    )
    db.commit()
    return make_response(
        {
            "id": str(finding.id),
            "evaluationRunId": str(run.id),
            "findingCode": finding.finding_code,
            "scenarioCode": finding.scenario_code,
            "financialExposureAmount": str(finding.financial_exposure_amount),
        }
    )


@router.post("/cases/{case_id}/findings/{finding_id}", status_code=201)
def api_link_v4_finding_to_case(
    case_id: UUID,
    finding_id: UUID,
    current_user: CurrentUser = Depends(require_permission("case:verify_evidence")),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    link = V4CaseFindingORM(
        id=uuid4(),
        organization_id=current_user.organization_id,
        case_id=case_id,
        finding_id=finding_id,
        linked_by_actor=current_user.full_name,
    )
    db.add(link)
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="V4_OPERATIONS",
        action="V4_CASE_FINDING_LINKED",
        entity_type="v4_case_findings",
        entity_ref=str(link.id),
        details=f"Linked finding {finding_id} to case {case_id}",
        after_state={"id": str(link.id), "case_id": str(case_id), "finding_id": str(finding_id)},
    )
    db.commit()
    return make_response({"id": str(link.id), "caseId": str(case_id), "findingId": str(finding_id)})


@router.post("/credit-entitlements", status_code=201)
def api_create_v4_credit_entitlement(
    payload: CreateCreditEntitlementRequest,
    current_user: CurrentUser = Depends(require_permission("workflow:approve_recovery")),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    ent = V4CreditEntitlementORM(
        id=uuid4(),
        organization_id=current_user.organization_id,
        entitlement_code=payload.entitlement_code,
        supplier_legal_entity_id=payload.supplier_legal_entity_id,
        contract_id=payload.contract_id,
        finding_id=payload.finding_id,
        entitled_amount=payload.entitled_amount,
        applied_amount=Decimal("0.0000"),
        currency_code=payload.currency_code.upper(),
        due_date=payload.due_date,
        status="OPEN",
    )
    db.add(ent)
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="V4_OPERATIONS",
        action="V4_CREDIT_ENTITLEMENT_CREATED",
        entity_type="v4_credit_entitlements",
        entity_ref=ent.entitlement_code,
        details=f"Created credit entitlement {ent.entitlement_code} ({ent.entitled_amount} {ent.currency_code})",
        after_state={"id": str(ent.id), "entitled_amount": str(ent.entitled_amount), "status": ent.status},
    )
    db.commit()
    return make_response(
        {
            "id": str(ent.id),
            "entitlementCode": ent.entitlement_code,
            "entitledAmount": str(ent.entitled_amount),
            "appliedAmount": str(ent.applied_amount),
            "remainingAmount": str(ent.entitled_amount - ent.applied_amount),
            "status": ent.status,
        }
    )


@router.post("/credit-entitlements/{entitlement_id}/apply", status_code=201)
def api_apply_v4_credit_note(
    entitlement_id: UUID,
    payload: ApplyCreditNoteRequest,
    current_user: CurrentUser = Depends(require_permission("recovery:record_settlement")),
    db: Session = Depends(get_db),
):
    """A01 / X15 deterministic partial/full credit application without double-counting."""
    set_rls_org_context(db, current_user.organization_id)
    ent = db.scalar(
        select(V4CreditEntitlementORM)
        .where(
            V4CreditEntitlementORM.organization_id == current_user.organization_id,
            V4CreditEntitlementORM.id == entitlement_id,
        )
        .with_for_update()
    )
    if ent is None:
        raise ApiException(status_code=404, code="ENTITLEMENT_NOT_FOUND", message="Credit entitlement not found.")
    new_applied = ent.applied_amount + payload.applied_amount
    if new_applied > ent.entitled_amount:
        raise ApiException(
            status_code=422,
            code="CREDIT_OVER_APPLICATION",
            message=f"Applied amount ({new_applied}) exceeds entitled amount ({ent.entitled_amount}).",
        )
    prev_applied = str(ent.applied_amount)
    app_row = V4CreditApplicationORM(
        id=uuid4(),
        organization_id=current_user.organization_id,
        credit_entitlement_id=ent.id,
        credit_note_number=payload.credit_note_number,
        applied_amount=payload.applied_amount,
        payment_reference=payload.payment_reference,
        recorded_by_actor=current_user.full_name,
    )
    ent.applied_amount = new_applied
    ent.status = "APPLIED" if new_applied == ent.entitled_amount else "PARTIALLY_APPLIED"
    db.add(app_row)
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="V4_OPERATIONS",
        action="V4_CREDIT_NOTE_APPLIED",
        entity_type="v4_credit_applications",
        entity_ref=payload.credit_note_number,
        details=f"Applied {payload.applied_amount} to entitlement {ent.entitlement_code} ({ent.status})",
        before_state={"applied_amount": prev_applied},
        after_state={"applied_amount": str(ent.applied_amount), "status": ent.status},
    )
    db.commit()
    return make_response(
        {
            "applicationId": str(app_row.id),
            "entitlementId": str(ent.id),
            "entitledAmount": str(ent.entitled_amount),
            "appliedAmount": str(ent.applied_amount),
            "remainingAmount": str(ent.entitled_amount - ent.applied_amount),
            "status": ent.status,
        }
    )


@router.post("/communications/outbound", status_code=201)
def api_send_v4_outbound_communication(
    payload: CreateOutboundThreadRequest,
    current_user: CurrentUser = Depends(require_permission("case:create")),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    thread = V4CommunicationThreadORM(
        id=uuid4(),
        organization_id=current_user.organization_id,
        thread_code=payload.thread_code,
        case_id=payload.case_id,
        supplier_legal_entity_id=payload.supplier_legal_entity_id,
        subject=payload.subject,
        channel="EMAIL",
        status="OPEN",
    )
    db.add(thread)
    db.flush()
    msg = V4CommunicationMessageORM(
        id=uuid4(),
        organization_id=current_user.organization_id,
        thread_id=thread.id,
        direction="OUTBOUND",
        sender_address=current_user.email,
        recipient_addresses_json=payload.recipient_addresses,
        body_text=payload.body_text,
        delivery_status="QUEUED",
    )
    db.add(msg)
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="V4_OPERATIONS",
        action="V4_OUTBOUND_COMMUNICATION_QUEUED",
        entity_type="v4_communication_threads",
        entity_ref=thread.thread_code,
        details=f"Queued outbound communication {thread.thread_code} ({thread.subject})",
        after_state={"thread_id": str(thread.id), "message_id": str(msg.id)},
    )
    db.commit()
    return make_response(
        {"threadId": str(thread.id), "messageId": str(msg.id), "direction": msg.direction, "status": msg.delivery_status}
    )


@router.post("/monitoring/rules", status_code=201)
def api_create_v4_monitoring_rule(
    payload: CreateMonitoringRuleRequest,
    current_user: CurrentUser = Depends(require_permission("rules:edit")),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    rule = V4MonitoringRuleORM(
        id=uuid4(),
        organization_id=current_user.organization_id,
        rule_code=payload.rule_code.upper(),
        name=payload.name,
        monitor_type=payload.monitor_type,
        lead_time_days=payload.lead_time_days,
        severity=payload.severity.upper(),
    )
    db.add(rule)
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="V4_OPERATIONS",
        action="V4_MONITORING_RULE_CREATED",
        entity_type="v4_monitoring_rules",
        entity_ref=rule.rule_code,
        details=f"Created monitoring rule {rule.rule_code} ({rule.monitor_type}, severity={rule.severity})",
        after_state={"id": str(rule.id), "rule_code": rule.rule_code, "severity": rule.severity},
    )
    db.commit()
    return make_response({"id": str(rule.id), "ruleCode": rule.rule_code, "monitorType": rule.monitor_type})


@router.post("/analytics/spend-facts", status_code=201)
def api_record_v4_spend_fact(
    payload: RecordSpendFactRequest,
    current_user: CurrentUser = Depends(require_permission("recovery:record_settlement")),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    fact = V4SpendFactORM(
        id=uuid4(),
        organization_id=current_user.organization_id,
        period_month=payload.period_month,
        corporate_org_id=payload.corporate_org_id,
        supplier_legal_entity_id=payload.supplier_legal_entity_id,
        contract_id=payload.contract_id,
        currency_code=payload.currency_code.upper(),
        po_committed_amount=payload.po_committed_amount,
        grn_accepted_amount=payload.grn_accepted_amount,
        invoiced_amount=payload.invoiced_amount,
        credited_amount=payload.credited_amount,
        paid_amount=payload.paid_amount,
    )
    db.add(fact)
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="V4_OPERATIONS",
        action="V4_SPEND_FACT_RECORDED",
        entity_type="v4_spend_facts",
        entity_ref=f"{fact.period_month}:{fact.id}",
        details=f"Recorded spend fact for {fact.period_month} (invoiced={fact.invoiced_amount}, credited={fact.credited_amount})",
        after_state={"id": str(fact.id), "period_month": fact.period_month, "invoiced": str(fact.invoiced_amount)},
    )
    db.commit()
    net_spend = fact.invoiced_amount - fact.credited_amount
    return make_response(
        {
            "id": str(fact.id),
            "periodMonth": fact.period_month,
            "invoicedAmount": str(fact.invoiced_amount),
            "creditedAmount": str(fact.credited_amount),
            "netReconciledSpend": str(net_spend),
        }
    )
