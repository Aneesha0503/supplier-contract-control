"""Deterministic Services Assurance Engine Orchestrator (Task 2D.2b).

Coordinates:
  1. Evidence Collection (`evidence_loader`) under strict tenant RLS (never `set_rls_bypass`).
  2. Evidence Validation (`evidence_validator`).
  3. Delivery & Acceptance Reconciliation (`acceptance_reconciliation`).
  4. Contractual Rate & Pricing Reconciliation (`rate_reconciliation`).
  5. Invoice Reconciliation & Mixed Invoice Allocation (`invoice_reconciliation`).
  6. SLA Clock Calculation & Credit Eligibility (`sla_calculator`).
  7. Payment Reconciliation (`payment_reconciliation`).
  8. 61-Rule Deterministic Evaluation (`rules`).
  9. 5-Pillar Evidence Completeness & Overall Outcome Classification.
 10. Reproducible Persistence (`result_repository`) & Append-Only Audit Logging (`write_audit_log`).

Strict boundaries:
- NEVER modifies canonical ERP/CMMS/Email/DMS source records.
- NEVER creates `AssuranceCase` rows, payment blocks, or supplier-facing actions automatically.
- NEVER modifies Goods Assurance engine or rules.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.core.database import set_rls_org_context
from app.core.money import quantize_pct
from app.core.schemas import ApiException
from app.core.security import CurrentUser
from app.modules.assurance.models import RuleEvaluationResult, UnresolvedCondition, ZERO
from app.modules.assurance.result_repository import find_existing_evaluation_by_fingerprint
from app.modules.assurance.services.acceptance_reconciliation import (
    AcceptanceReconciliationOutput,
    reconcile_service_acceptance,
)
from app.modules.assurance.services.evidence_loader import (
    LoadedServiceEvidence,
    compute_service_evidence_fingerprint,
    load_evidence_for_entry_sheet,
    load_evidence_for_service_invoice,
    load_evidence_for_work_order,
)
from app.modules.assurance.services.evidence_validator import (
    ServiceEvidenceValidationReport,
    validate_service_evidence,
)
from app.modules.assurance.services.invoice_reconciliation import (
    ServiceInvoiceReconciliationOutput,
    reconcile_service_invoices,
)
from app.modules.assurance.services.payment_reconciliation import reconcile_service_payments
from app.modules.assurance.services.rate_reconciliation import reconcile_service_rates
from app.modules.assurance.services.result_repository import save_service_evaluation_run
from app.modules.assurance.services.rules import evaluate_service_rules
from app.modules.assurance.services.schemas import (
    SERVICE_RULE_ENGINE_VERSION,
    SUPPORTED_SERVICE_RULE_VERSIONS,
    ServiceAssuranceEvaluationResult,
    ServiceEvidenceItem,
)
from app.modules.assurance.services.service_calculator import TraceCollector
from app.modules.assurance.services.sla_calculator import evaluate_service_slas


def _compute_service_completeness_pct(
    evidence: LoadedServiceEvidence,
    acceptance: AcceptanceReconciliationOutput,
) -> Decimal:
    """Deterministic 5-pillar completeness score (20% per verified lifecycle stage).

    1. Governing Contract linked (20%)
    2. Work Order or Purchase Order present (20%)
    3. Active SES or Milestone submission present (20%)
    4. Acceptance complete (accepted_qty > 0 with pending_qty == 0, or all milestones accepted) (20%)
    5. Active Service/Mixed Invoice present (20%)
    """
    score = Decimal("0.00")
    if evidence.contract is not None:
        score += Decimal("20.00")
    if evidence.work_order is not None or evidence.purchase_order is not None:
        score += Decimal("20.00")
    d = acceptance.summary
    if d.active_ses_count > 0 or d.milestones_total > 0:
        score += Decimal("20.00")
    acc_complete = (d.accepted_qty > ZERO and d.pending_qty == ZERO) or (
        d.milestones_total > 0 and d.milestones_accepted == d.milestones_total
    )
    if acc_complete:
        score += Decimal("20.00")
    active_svc_inv = [
        i
        for i in evidence.invoices
        if i.document_type == "INVOICE"
        and i.source_invoice_status not in ("VOIDED", "CANCELLED")
        and i.invoice_domain in ("SERVICE", "MIXED")
    ]
    if active_svc_inv:
        score += Decimal("20.00")
    return quantize_pct(score)


def _classify_service_outcome(
    *,
    evidence: LoadedServiceEvidence,
    validation: ServiceEvidenceValidationReport,
    acceptance: AcceptanceReconciliationOutput,
    invoices: ServiceInvoiceReconciliationOutput,
    rule_results: list[RuleEvaluationResult],
) -> str:
    exp = invoices.exposure
    has_fail = any(r.status == "FAIL" for r in rule_results)
    has_review = any(r.status == "REVIEW_REQUIRED" for r in rule_results)
    has_insuff = any(r.status == "INSUFFICIENT_EVIDENCE" for r in rule_results)

    if validation.blocks_payable_contract_missing or validation.blocks_payable_currency_mismatch or validation.blocks_payable_supplier_mismatch:
        return "REVIEW_REQUIRED"

    if has_fail or exp.total_recommended_hold > ZERO or exp.potential_recovery_exposure > ZERO or exp.potential_sla_credit > ZERO:
        return "POTENTIAL_DISCREPANCY"

    if has_review:
        return "REVIEW_REQUIRED"

    if acceptance.summary.active_ses_count == 0 and acceptance.summary.milestones_total == 0 and len(evidence.invoices) == 0:
        return "INSUFFICIENT_EVIDENCE"

    if has_insuff:
        return "INSUFFICIENT_EVIDENCE"

    return "COMPLIANT"


def _advisory_lock_key(organization_id: UUID, scope: str, fingerprint: str, rule_version: str) -> int:
    """Deterministic signed 64-bit PostgreSQL advisory lock key for identical concurrent evaluations."""
    raw = f"{organization_id}:{scope}:{fingerprint}:{rule_version}".encode("utf-8")
    digest = hashlib.sha256(raw).digest()[:8]
    return int.from_bytes(digest, byteorder="big", signed=True)


def _evaluate_loaded_service_evidence(
    db: Session,
    *,
    evidence: LoadedServiceEvidence,
    actor: Optional[CurrentUser] = None,
    rule_version: str = SERVICE_RULE_ENGINE_VERSION,
    persist: bool = True,
    force_new_run: bool = False,
    as_of: Optional[datetime] = None,
) -> dict:
    if rule_version not in SUPPORTED_SERVICE_RULE_VERSIONS:
        raise ApiException(
            status_code=400,
            code="UNSUPPORTED_RULE_VERSION",
            message=f"Rule version '{rule_version}' is not supported. Supported: {list(SUPPORTED_SERVICE_RULE_VERSIONS)}.",
        )

    set_rls_org_context(db, evidence.organization_id)
    fingerprint = compute_service_evidence_fingerprint(evidence, rule_version=rule_version)

    # F6: Serialize concurrent identical evaluation requests via transaction-scoped advisory lock
    # (zero schema migration required; automatically released on commit/rollback).
    if persist and not force_new_run:
        lock_key = _advisory_lock_key(
            evidence.organization_id, evidence.evaluation_scope, fingerprint, rule_version
        )
        db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": lock_key})
        existing = find_existing_evaluation_by_fingerprint(
            db,
            organization_id=evidence.organization_id,
            evidence_fingerprint=fingerprint,
            evaluation_scope=evidence.evaluation_scope,
            rule_version=rule_version,
        )
        if existing is not None and existing.result_payload:
            reused = dict(existing.result_payload)
            reused["reusedExistingRun"] = True
            return reused

    evaluation_id = uuid4()
    now = datetime.now(timezone.utc)
    scope_tag = evidence.evaluation_scope.replace("SERVICE_", "")[:3]
    run_code = f"SVC-{scope_tag}-{evaluation_id.hex[:8].upper()}"

    # 1. Evidence validation
    validation = validate_service_evidence(evidence)
    ccy = validation.governing_currency
    trace = TraceCollector(
        evaluation_id=str(evaluation_id),
        default_currency=ccy,
        rule_version=rule_version,
    )

    # 2. Delivery & acceptance reconciliation
    acceptance = reconcile_service_acceptance(evidence, trace=trace, governing_currency=ccy, as_of=as_of or now)

    # 3. Contractual rate & pricing reconciliation
    rates = reconcile_service_rates(evidence, acceptance=acceptance, trace=trace, governing_currency=ccy)

    # 4. Invoice reconciliation & mixed invoice allocation
    invoices = reconcile_service_invoices(
        evidence,
        validation=validation,
        acceptance=acceptance,
        rates=rates,
        trace=trace,
    )
    exp = invoices.exposure

    # 5. SLA clock evaluation & credit eligibility
    base_fee: Optional[Decimal] = None
    if exp.authorized_service_commitment > ZERO:
        base_fee = exp.authorized_service_commitment
    elif exp.accepted_service_value > ZERO:
        base_fee = exp.accepted_service_value
    elif exp.gross_service_invoice_amount > ZERO:
        base_fee = exp.gross_service_invoice_amount

    sla = evaluate_service_slas(
        evidence,
        tz_name=validation.resolved_timezone,
        governing_currency=ccy,
        base_fee_for_credits=base_fee,
        trace=trace,
        rule_version=rule_version,
    )
    exp.potential_sla_credit = sla.total_potential_sla_credit

    # 6. Payment reconciliation (never auto-deducts potential SLA credits)
    payments = reconcile_service_payments(
        evidence,
        exposure=exp,
        mixed_allocations=invoices.mixed_allocations,
        trace=trace,
    )

    all_unresolved: list[UnresolvedCondition] = [
        *validation.unresolved_conditions,
        *acceptance.unresolved_conditions,
        *rates.unresolved_conditions,
        *invoices.unresolved_conditions,
        *sla.unresolved_conditions,
        *payments.unresolved_conditions,
    ]

    # 7. Deterministic 61-rule evaluation
    rule_results = evaluate_service_rules(
        evidence,
        validation=validation,
        acceptance=acceptance,
        rates=rates,
        invoices=invoices,
        sla=sla,
        all_unresolved=all_unresolved,
        rule_version=rule_version,
    )

    # 8. Completeness & overall outcome
    completeness_pct = _compute_service_completeness_pct(evidence, acceptance)
    overall_outcome = _classify_service_outcome(
        evidence=evidence,
        validation=validation,
        acceptance=acceptance,
        invoices=invoices,
        rule_results=rule_results,
    )

    target_label = (
        evidence.work_order.work_order_number
        if evidence.work_order is not None
        else (
            evidence.target_entry_sheet.ses_number
            if evidence.target_entry_sheet is not None
            else (evidence.target_invoice.invoice_number if evidence.target_invoice is not None else "UNKNOWN")
        )
    )
    summary = (
        f"[{overall_outcome}] {evidence.evaluation_scope} {target_label}: "
        f"Supported={exp.supported_invoice_amount} {ccy}, "
        f"Hold={exp.total_recommended_hold} {ccy}, "
        f"PotentialSlaCredit={exp.potential_sla_credit} {ccy}, "
        f"Completeness={completeness_pct}%."
    )

    # Deduplicated evidence items
    seen_ev: set[tuple[str, Optional[str], str]] = set()
    ev_items: list[ServiceEvidenceItem] = []
    for item in validation.evidence_items:
        k = (item.entity_type, item.entity_id, item.reference_code)
        if k not in seen_ev:
            seen_ev.add(k)
            ev_items.append(item)

    result = ServiceAssuranceEvaluationResult(
        evaluation_id=evaluation_id,
        run_code=run_code,
        organization_id=evidence.organization_id,
        supplier_id=evidence.supplier.id,
        contract_id=evidence.contract.id if evidence.contract else None,
        purchase_order_id=evidence.purchase_order.id if evidence.purchase_order else None,
        work_order_id=evidence.work_order.id if evidence.work_order else None,
        service_entry_sheet_id=evidence.target_entry_sheet.id if evidence.target_entry_sheet else None,
        invoice_id=evidence.target_invoice.id if evidence.target_invoice else None,
        evaluation_scope=evidence.evaluation_scope,
        rule_version=rule_version,
        evidence_fingerprint=fingerprint,
        overall_outcome=overall_outcome,
        evidence_completeness_pct=completeness_pct,
        currency=ccy,
        summary=summary,
        executed_at=now,
        reused_existing_run=False,
        delivery=acceptance.summary,
        rate_resolutions=rates.resolutions,
        invoice_evaluations=invoices.invoice_evaluations,
        mixed_invoice_allocations=list(invoices.mixed_allocations.values()),
        sla_measurements=sla.measurements,
        payment_reconciliation=payments.summary,
        exposure=exp,
        rule_results=rule_results,
        unresolved_conditions=all_unresolved,
        calculation_trace=trace.entries,
        evidence_items=ev_items,
    )

    # Capture snapshot dict BEFORE db.commit() so post-commit RLS pool expiry cannot affect reads
    snapshot = result.to_snapshot_dict()

    if persist:
        period_start = (
            evidence.work_order.scheduled_start_at.date()
            if evidence.work_order and evidence.work_order.scheduled_start_at
            else (
                evidence.target_entry_sheet.service_period_start
                if evidence.target_entry_sheet
                else (evidence.target_invoice.invoice_date if evidence.target_invoice else date.today())
            )
        )
        period_end = date.today()
        save_service_evaluation_run(
            db,
            result=result,
            initiated_by=actor.full_name if actor else "System",
            period_start=period_start,
            period_end=period_end,
        )
        write_audit_log(
            db,
            organization_id=evidence.organization_id,
            actor=actor,
            module="Services Assurance",
            action="SERVICES_ASSURANCE_EVALUATED",
            entity_type="AssuranceRun",
            entity_ref=run_code,
            outcome="Success" if overall_outcome == "COMPLIANT" else "Flagged",
            details=summary,
            after_state={
                "evaluationId": str(evaluation_id),
                "scope": evidence.evaluation_scope,
                "ruleVersion": rule_version,
                "evidenceFingerprint": fingerprint,
                "overallOutcome": overall_outcome,
                "supportedInvoiceAmount": str(exp.supported_invoice_amount),
                "recommendedHold": str(exp.total_recommended_hold),
                "potentialSlaCredit": str(exp.potential_sla_credit),
                "completenessPct": str(completeness_pct),
            },
        )
        db.commit()

    return snapshot


def evaluate_work_order(
    db: Session,
    *,
    organization_id: UUID,
    work_order_id: UUID,
    actor: Optional[CurrentUser] = None,
    rule_version: str = SERVICE_RULE_ENGINE_VERSION,
    persist: bool = True,
    force_new_run: bool = False,
    as_of: Optional[datetime] = None,
) -> dict:
    evidence = load_evidence_for_work_order(db, organization_id=organization_id, work_order_id=work_order_id)
    return _evaluate_loaded_service_evidence(
        db,
        evidence=evidence,
        actor=actor,
        rule_version=rule_version,
        persist=persist,
        force_new_run=force_new_run,
        as_of=as_of,
    )


def evaluate_entry_sheet(
    db: Session,
    *,
    organization_id: UUID,
    entry_sheet_id: UUID,
    actor: Optional[CurrentUser] = None,
    rule_version: str = SERVICE_RULE_ENGINE_VERSION,
    persist: bool = True,
    force_new_run: bool = False,
) -> dict:
    evidence = load_evidence_for_entry_sheet(db, organization_id=organization_id, entry_sheet_id=entry_sheet_id)
    return _evaluate_loaded_service_evidence(
        db,
        evidence=evidence,
        actor=actor,
        rule_version=rule_version,
        persist=persist,
        force_new_run=force_new_run,
    )


def evaluate_service_invoice(
    db: Session,
    *,
    organization_id: UUID,
    invoice_id: UUID,
    actor: Optional[CurrentUser] = None,
    rule_version: str = SERVICE_RULE_ENGINE_VERSION,
    persist: bool = True,
    force_new_run: bool = False,
) -> dict:
    evidence = load_evidence_for_service_invoice(db, organization_id=organization_id, invoice_id=invoice_id)
    return _evaluate_loaded_service_evidence(
        db,
        evidence=evidence,
        actor=actor,
        rule_version=rule_version,
        persist=persist,
        force_new_run=force_new_run,
    )
