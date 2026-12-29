"""Deterministic Financial Assurance & Reconciliation Engine Orchestrator (Task 2C.3).

Coordinates:
  1. Evidence Collection (`evidence_loader`) under strict tenant RLS (never `rls_bypass`).
  2. Evidence Validation (`evidence_validator`).
  3. Quantity Reconciliation (`quantity_reconciliation`).
  4. Price Reconciliation (`price_reconciliation`).
  5. Invoice Reconciliation (`invoice_reconciliation`).
  6. Payment Reconciliation (`payment_reconciliation`).
  7. Deterministic Rule Evaluation (`rules`).
  8. 5-Pillar Evidence Completeness & Overall Outcome Classification.
  9. Reproducible Persistence (`result_repository`) & Append-Only Audit Logging (`write_audit_log`).

Strict boundaries:
- NEVER releases payments, modifies ERP records, alters ingestion status/checkpoints, creates
  supplier cases automatically, or declares legal breaches without evidence and human review.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.core.database import set_rls_org_context
from app.core.money import quantize_pct
from app.core.security import CurrentUser
from app.modules.assurance.evidence_loader import (
    LoadedAssuranceEvidence,
    compute_evidence_fingerprint,
    load_evidence_for_invoice,
    load_evidence_for_purchase_order,
)
from app.modules.assurance.evidence_validator import (
    EvidenceValidationReport,
    validate_loaded_evidence,
)
from app.modules.assurance.financial_calculator import TraceCollector
from app.modules.assurance.invoice_reconciliation import (
    InvoiceReconciliationOutput,
    reconcile_invoices,
)
from app.modules.assurance.models import (
    RULE_ENGINE_VERSION,
    ZERO,
    AssuranceEvaluationResult,
    RuleEvaluationResult,
    UnresolvedCondition,
)
from app.modules.assurance.payment_reconciliation import reconcile_payments
from app.modules.assurance.price_reconciliation import reconcile_prices
from app.modules.assurance.quantity_reconciliation import (
    QuantityReconciliationOutput,
    reconcile_quantities,
)
from app.modules.assurance.result_repository import (
    find_existing_evaluation_by_fingerprint,
    save_evaluation_run,
)
from app.modules.assurance.rules import evaluate_assurance_rules


def _compute_evidence_completeness_pct(
    evidence: LoadedAssuranceEvidence,
    qty_out: QuantityReconciliationOutput,
) -> Decimal:
    """Deterministic 5-pillar completeness score (20% per verified lifecycle stage).

    Pillars:
      1. Governing Contract linked (20%)
      2. Purchase Order & lines present (20%)
      3. Posted Goods Receipt(s) present (20%)
      4. Completed QMS Quality Inspection for ALL posted GRNs (20% only when ALL GRNs inspected!)
      5. Active Supplier Invoice present (20%)

    Reproduces established regression invariant:
    - Contract + PO + 2 GRNs + QMS on GRN1 only (GRN2 pending) + Invoice -> 80.00%
    - Both GRNs inspected -> 100.00%
    - Open PO with Contract only (no GRN, no QMS, no Invoice) -> 40.00%
    """
    score = Decimal("0.00")
    if evidence.contract is not None:
        score += Decimal("20.00")
    if evidence.purchase_order is not None and len(evidence.po_lines) > 0:
        score += Decimal("20.00")
    if qty_out.total_posted_grns > 0:
        score += Decimal("20.00")
    if (
        qty_out.total_posted_grns > 0
        and qty_out.fully_inspected_grns == qty_out.total_posted_grns
        and not qty_out.has_ambiguous_lineage
        and not qty_out.has_uom_mismatch
    ):
        score += Decimal("20.00")
    active_invoices = [
        i
        for i in evidence.invoices
        if i.document_type == "INVOICE" and i.source_invoice_status not in ("VOIDED", "CANCELLED")
    ]
    if len(active_invoices) > 0:
        score += Decimal("20.00")
    return quantize_pct(score)


def _classify_overall_outcome(
    *,
    evidence: LoadedAssuranceEvidence,
    validation: EvidenceValidationReport,
    inv_out: InvoiceReconciliationOutput,
    rule_results: list[RuleEvaluationResult],
) -> str:
    """Distinguish INSUFFICIENT_EVIDENCE, REVIEW_REQUIRED, POTENTIAL_DISCREPANCY, and COMPLIANT."""
    exp = inv_out.exposure
    has_active_invoice = any(
        i.document_type == "INVOICE" and i.source_invoice_status not in ("VOIDED", "CANCELLED")
        for i in evidence.invoices
    )
    has_fail_rule = any(r.status == "FAIL" for r in rule_results)
    has_review_rule = any(r.status == "REVIEW_REQUIRED" for r in rule_results)
    has_insufficient_rule = any(r.status == "INSUFFICIENT_EVIDENCE" for r in rule_results)

    # Open PO with no receipts and no invoices is strictly INSUFFICIENT_EVIDENCE (never non-compliant)
    if not has_active_invoice and len(evidence.goods_receipts) == 0:
        return "INSUFFICIENT_EVIDENCE"

    if has_fail_rule or exp.total_recommended_hold > ZERO or exp.potential_recovery_amount > ZERO:
        # Even with holds, classify as POTENTIAL_DISCREPANCY (never auto-declare legal breach!)
        if validation.blocks_payable_contract_missing or validation.blocks_payable_currency_mismatch:
            return "REVIEW_REQUIRED"
        return "POTENTIAL_DISCREPANCY"

    if has_review_rule:
        return "REVIEW_REQUIRED"

    if has_insufficient_rule:
        return "INSUFFICIENT_EVIDENCE"

    return "COMPLIANT"


def _evaluate_loaded_evidence(
    db: Session,
    *,
    evidence: LoadedAssuranceEvidence,
    actor: Optional[CurrentUser] = None,
    rule_version: str = RULE_ENGINE_VERSION,
    persist: bool = True,
    force_new_run: bool = False,
) -> dict:
    """Execute the deterministic assurance pipeline over loaded canonical evidence."""
    set_rls_org_context(db, evidence.organization_id)
    fingerprint = compute_evidence_fingerprint(evidence, rule_version=rule_version)

    # Repeatability: reuse identical persisted run when evidence & rule_version are unchanged
    if persist and not force_new_run:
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
    run_code = f"EVAL-{evidence.evaluation_scope[:3]}-{evaluation_id.hex[:8].upper()}"

    # 1. Evidence validation
    validation = validate_loaded_evidence(evidence)
    trace = TraceCollector(
        evaluation_id=str(evaluation_id),
        default_currency=validation.governing_currency,
        rule_version=rule_version,
    )

    # 2. Quantity reconciliation
    qty_out = reconcile_quantities(evidence, trace=trace)

    # 3. Price reconciliation
    price_out = reconcile_prices(evidence, trace=trace)

    # 4. Invoice reconciliation & disjoint financial exposure waterfall
    inv_out = reconcile_invoices(
        evidence,
        validation=validation,
        qty_out=qty_out,
        price_out=price_out,
        trace=trace,
    )

    # 5. Payment reconciliation
    pay_out = reconcile_payments(
        evidence,
        exposure=inv_out.exposure,
        trace=trace,
    )

    # Combine all unresolved conditions deterministically
    all_unresolved: list[UnresolvedCondition] = [
        *validation.unresolved_conditions,
        *qty_out.unresolved_conditions,
        *price_out.unresolved_conditions,
        *inv_out.unresolved_conditions,
        *pay_out.unresolved_conditions,
    ]

    # 6. Deterministic assurance rules
    rule_results = evaluate_assurance_rules(
        evidence,
        validation=validation,
        qty_out=qty_out,
        price_out=price_out,
        inv_out=inv_out,
        pay_out=pay_out,
        all_unresolved=all_unresolved,
        rule_version=rule_version,
    )

    # 7. Evidence completeness & overall outcome
    completeness_pct = _compute_evidence_completeness_pct(evidence, qty_out)
    overall_outcome = _classify_overall_outcome(
        evidence=evidence,
        validation=validation,
        inv_out=inv_out,
        rule_results=rule_results,
    )

    exp = inv_out.exposure
    target_label = (
        evidence.target_invoice.invoice_number
        if evidence.target_invoice is not None
        else (evidence.purchase_order.po_number if evidence.purchase_order else "UNKNOWN")
    )
    summary = (
        f"[{overall_outcome}] {evidence.evaluation_scope} {target_label}: "
        f"Payable={exp.supported_payable} {exp.currency}, "
        f"Hold={exp.total_recommended_hold} {exp.currency}, "
        f"Completeness={completeness_pct}%."
    )

    # Aggregate evidence provenance without duplicates
    seen_prov: set[tuple[str, Optional[str], str]] = set()
    provenance_refs = []
    temporal_refs = (
        list(evidence.temporal_authority.evidence_refs)
        if evidence.temporal_authority is not None
        else []
    )
    for ref in (
        list(validation.provenance_refs)
        + temporal_refs
        + [r for l in qty_out.lines for r in l.evidence_refs]
        + [r for p in price_out.lines for r in p.evidence_refs]
        + [r for ie in inv_out.invoice_evaluations for r in ie.evidence_refs]
    ):
        key = (ref.entity_type, ref.entity_id, ref.reference_code)
        if key not in seen_prov:
            seen_prov.add(key)
            provenance_refs.append(ref)

    result = AssuranceEvaluationResult(
        evaluation_id=evaluation_id,
        run_code=run_code,
        organization_id=evidence.organization_id,
        supplier_id=evidence.supplier.id,
        contract_id=evidence.contract.id if evidence.contract else None,
        contract_version_id=(
            evidence.temporal_authority.authoritative_version_id
            if evidence.temporal_authority is not None
            else None
        ),
        temporal_authority=(
            evidence.temporal_authority.to_dict()
            if evidence.temporal_authority is not None
            else None
        ),
        purchase_order_id=evidence.purchase_order.id if evidence.purchase_order else None,
        invoice_id=evidence.target_invoice.id if evidence.target_invoice else None,
        evaluation_scope=evidence.evaluation_scope,
        rule_version=rule_version,
        evidence_fingerprint=fingerprint,
        overall_outcome=overall_outcome,
        evidence_completeness_pct=completeness_pct,
        currency=exp.currency,
        summary=summary,
        executed_at=now,
        reused_existing_run=False,
        line_quantities=qty_out.lines,
        line_prices=price_out.lines,
        invoice_evaluations=inv_out.invoice_evaluations,
        payment_reconciliation=pay_out.summary,
        exposure=exp,
        rule_results=rule_results,
        unresolved_conditions=all_unresolved,
        calculation_trace=trace.entries,
        evidence_provenance=provenance_refs,
    )

    if persist:
        period_start = (
            evidence.purchase_order.order_date
            if evidence.purchase_order
            else (evidence.target_invoice.invoice_date if evidence.target_invoice else date.today())
        )
        period_end = date.today()
        save_evaluation_run(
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
            module="Financial Assurance",
            action="FINANCIAL_ASSURANCE_EVALUATED",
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
                "supportedPayable": str(exp.supported_payable),
                "recommendedHold": str(exp.total_recommended_hold),
                "completenessPct": str(completeness_pct),
            },
        )
        db.commit()

    return result.to_snapshot_dict()


def evaluate_purchase_order(
    db: Session,
    *,
    organization_id: UUID,
    po_id: UUID,
    actor: Optional[CurrentUser] = None,
    rule_version: str = RULE_ENGINE_VERSION,
    persist: bool = True,
    force_new_run: bool = False,
) -> dict:
    evidence = load_evidence_for_purchase_order(
        db,
        organization_id=organization_id,
        po_id=po_id,
        evaluation_scope="PURCHASE_ORDER",
    )
    return _evaluate_loaded_evidence(
        db,
        evidence=evidence,
        actor=actor,
        rule_version=rule_version,
        persist=persist,
        force_new_run=force_new_run,
    )


def evaluate_invoice(
    db: Session,
    *,
    organization_id: UUID,
    invoice_id: UUID,
    actor: Optional[CurrentUser] = None,
    rule_version: str = RULE_ENGINE_VERSION,
    persist: bool = True,
    force_new_run: bool = False,
) -> dict:
    evidence = load_evidence_for_invoice(
        db,
        organization_id=organization_id,
        invoice_id=invoice_id,
    )
    return _evaluate_loaded_evidence(
        db,
        evidence=evidence,
        actor=actor,
        rule_version=rule_version,
        persist=persist,
        force_new_run=force_new_run,
    )


def evaluate_po_invoices(
    db: Session,
    *,
    organization_id: UUID,
    po_id: UUID,
    actor: Optional[CurrentUser] = None,
    rule_version: str = RULE_ENGINE_VERSION,
    persist: bool = True,
    force_new_run: bool = False,
) -> dict:
    """Evaluate a PO together with all linked invoices, credit/debit notes, and payments."""
    evidence = load_evidence_for_purchase_order(
        db,
        organization_id=organization_id,
        po_id=po_id,
        evaluation_scope="PO_INVOICES",
    )
    po_level = _evaluate_loaded_evidence(
        db,
        evidence=evidence,
        actor=actor,
        rule_version=rule_version,
        persist=persist,
        force_new_run=force_new_run,
    )
    per_invoice = [
        evaluate_invoice(
            db,
            organization_id=organization_id,
            invoice_id=inv.id,
            actor=actor,
            rule_version=rule_version,
            persist=persist,
            force_new_run=force_new_run,
        )
        for inv in evidence.invoices
        if inv.document_type == "INVOICE"
    ]
    return {
        "purchaseOrderEvaluation": po_level,
        "invoiceEvaluations": per_invoice,
        "evaluatedInvoiceCount": len(per_invoice),
    }
