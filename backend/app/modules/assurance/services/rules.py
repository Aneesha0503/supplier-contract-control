"""Deterministic Evaluator for all 61 `RULE-SVC-*` Services Assurance Rules (Task 2D.2b).

Uses deterministic statuses: `PASS | FAIL | WARNING | REVIEW_REQUIRED | INSUFFICIENT_EVIDENCE`.
Never classifies missing/pending evidence or quarantined source events as `SUPPLIER_NON_COMPLIANCE`.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Optional

from app.modules.assurance.models import EvidenceRef, RuleEvaluationResult, UnresolvedCondition, ZERO
from app.modules.assurance.services.acceptance_reconciliation import AcceptanceReconciliationOutput
from app.modules.assurance.services.evidence_loader import LoadedServiceEvidence
from app.modules.assurance.services.evidence_validator import ServiceEvidenceValidationReport
from app.modules.assurance.services.invoice_reconciliation import ServiceInvoiceReconciliationOutput
from app.modules.assurance.services.rate_reconciliation import RateReconciliationOutput
from app.modules.assurance.services.rule_registry import SERVICE_RULE_DEF_MAP
from app.modules.assurance.services.schemas import SERVICE_RULE_ENGINE_VERSION
from app.modules.assurance.services.service_calculator import sum_decimals
from app.modules.assurance.services.sla_calculator import SlaEvaluationOutput


def evaluate_service_rules(
    evidence: LoadedServiceEvidence,
    *,
    validation: ServiceEvidenceValidationReport,
    acceptance: AcceptanceReconciliationOutput,
    rates: RateReconciliationOutput,
    invoices: ServiceInvoiceReconciliationOutput,
    sla: SlaEvaluationOutput,
    all_unresolved: list[UnresolvedCondition],
    rule_version: str = SERVICE_RULE_ENGINE_VERSION,
) -> list[RuleEvaluationResult]:
    results: list[RuleEvaluationResult] = []
    d = acceptance.summary
    exp = invoices.exposure
    ccy = exp.currency
    cond_codes = {c.code for c in all_unresolved}

    def _add(
        rule_id: str,
        *,
        status: str,
        category: str,
        explanation: str,
        exposure: Decimal = ZERO,
        refs: Optional[list[EvidenceRef]] = None,
        missing: Optional[list[str]] = None,
        severity: Optional[str] = None,
    ) -> None:
        rdef = SERVICE_RULE_DEF_MAP[rule_id]
        results.append(
            RuleEvaluationResult(
                rule_id=rdef.rule_id,
                rule_name=rdef.rule_name,
                rule_family=rdef.category,
                rule_version=rule_version,
                severity=severity or rdef.default_severity,
                status=status,
                finding_category=category,
                calculated_exposure=exposure,
                explanation=explanation,
                evidence_refs=refs or [],
                missing_evidence=missing or [],
            )
        )

    # ── A. DELIVERY & ACCEPTANCE ──────────────────────────────────────────────
    _add(
        "RULE-SVC-DEL-MISSING-WO-01",
        status="INSUFFICIENT_EVIDENCE" if evidence.work_order is None else "PASS",
        category="INSUFFICIENT_EVIDENCE" if evidence.work_order is None else "COMPLIANT",
        explanation=(
            "No linked service work order found for this evaluation."
            if evidence.work_order is None
            else f"Linked to work order '{evidence.work_order.work_order_number}'."
        ),
        missing=["ServiceWorkOrder"] if evidence.work_order is None else None,
    )

    # F1: Source-backed fulfillment status (never treat active pre-due WIP as supplier non-compliance)
    fs = d.fulfillment_status
    if fs == "FULFILLED":
        _add(
            "RULE-SVC-DEL-UNFULFILLED-02",
            status="PASS",
            category="COMPLIANT",
            explanation="Authorized service commitment is fulfilled.",
        )
    elif fs == "WORK_NOT_YET_DUE":
        _add(
            "RULE-SVC-DEL-UNFULFILLED-02",
            status="PASS",
            category="COMPLIANT",
            severity="INFO",
            explanation=f"Work not yet due (future service period; remainingQty={d.remaining_authorized_qty}).",
        )
    elif fs == "WORK_IN_PROGRESS":
        _add(
            "RULE-SVC-DEL-UNFULFILLED-02",
            status="PASS",
            category="COMPLIANT",
            severity="INFO",
            explanation=(
                f"Work in progress prior to due date {d.due_date_used} "
                f"(remainingQty={d.remaining_authorized_qty}, milestones={d.milestones_accepted}/{d.milestones_total})."
            ),
        )
    elif fs == "MISSING_CONTRACTUAL_DEADLINE":
        _add(
            "RULE-SVC-DEL-UNFULFILLED-02",
            status="INSUFFICIENT_EVIDENCE",
            category="INSUFFICIENT_EVIDENCE",
            explanation=(
                f"Remaining service commitment exists (remainingQty={d.remaining_authorized_qty}), "
                "but no completion deadline (scheduled_end_at or expected_delivery_date) is recorded; "
                "not classified as a breach."
            ),
            missing=["Work order scheduled_end_at or PO expected_delivery_date"],
        )
    elif fs == "OVERDUE_WORK":
        _add(
            "RULE-SVC-DEL-UNFULFILLED-02",
            status="WARNING",
            category="OPERATIONAL_DELAY",
            severity="HIGH",
            explanation=(
                f"Overdue work: remainingQty={d.remaining_authorized_qty} past due date {d.due_date_used}."
            ),
        )
    elif fs == "CONTRACTUALLY_MISSED_MILESTONE":
        _add(
            "RULE-SVC-DEL-UNFULFILLED-02",
            status="FAIL",
            category="OPERATIONAL_DELAY",
            severity="HIGH",
            explanation=(
                f"Contractually missed milestone(s): {d.overdue_milestone_count} milestone(s) past due date {d.due_date_used}."
            ),
        )
    else:  # EXPIRED_SERVICE_COMMITMENT
        _add(
            "RULE-SVC-DEL-UNFULFILLED-02",
            status="FAIL",
            category="FINANCIAL_DISCREPANCY",
            severity="HIGH",
            explanation=(
                f"Expired service commitment: remainingQty={d.remaining_authorized_qty} past contract expiration."
            ),
        )

    _add(
        "RULE-SVC-DEL-EXCESS-SUB-03",
        status="FAIL" if d.excess_submitted_qty > ZERO else "PASS",
        category="FINANCIAL_DISCREPANCY" if d.excess_submitted_qty > ZERO else "COMPLIANT",
        exposure=exp.unsupported_or_excess_service_value if d.excess_submitted_qty > ZERO else ZERO,
        explanation=(
            f"Submitted quantity ({d.submitted_qty}) exceeds authorized quantity ({d.authorized_qty}) by {d.excess_submitted_qty}."
            if d.excess_submitted_qty > ZERO
            else "Submitted quantity is within authorized commitment."
        ),
    )

    acc_below = d.submitted_qty > ZERO and d.accepted_qty < d.submitted_qty
    _add(
        "RULE-SVC-DEL-ACC-BELOW-SUB-04",
        status="WARNING" if acc_below else "PASS",
        category="OPERATIONAL_DELAY" if acc_below else "COMPLIANT",
        explanation=(
            f"Accepted quantity ({d.accepted_qty}) is below submitted quantity ({d.submitted_qty})."
            if acc_below
            else "All submitted service quantities have been accepted."
        ),
    )

    has_rej = d.rejected_qty > ZERO or d.milestones_rejected > 0
    _add(
        "RULE-SVC-DEL-REJECTED-05",
        status="FAIL" if has_rej else "PASS",
        category="SUPPLIER_NON_COMPLIANCE" if has_rej else "COMPLIANT",
        exposure=exp.rejected_service_value if has_rej else ZERO,
        explanation=(
            f"Rejected service quantity={d.rejected_qty}, rejected milestones={d.milestones_rejected} "
            f"(value {exp.rejected_service_value} {ccy})."
            if has_rej
            else "No rejected service quantities or milestones."
        ),
    )

    has_pend = d.pending_qty > ZERO or d.milestones_pending > 0
    _add(
        "RULE-SVC-DEL-PENDING-ACC-06",
        status="INSUFFICIENT_EVIDENCE" if has_pend else "PASS",
        category="INSUFFICIENT_EVIDENCE" if has_pend else "COMPLIANT",
        exposure=exp.pending_service_value if has_pend else ZERO,
        explanation=(
            f"Pending service acceptance: qty={d.pending_qty}, milestones={d.milestones_pending} "
            f"(value {exp.pending_service_value} {ccy}). Not classified as supplier breach."
            if has_pend
            else "No service quantities or milestones pending acceptance."
        ),
        missing=["Buyer acceptance for pending SES/milestone"] if has_pend else None,
    )

    missing_ses = d.active_ses_count == 0 and d.milestones_total == 0
    _add(
        "RULE-SVC-DEL-MISSING-SES-07",
        status="INSUFFICIENT_EVIDENCE" if missing_ses else "PASS",
        category="INSUFFICIENT_EVIDENCE" if missing_ses else "COMPLIANT",
        explanation=(
            "No active service entry sheet or milestone recorded."
            if missing_ses
            else f"{d.active_ses_count} active SES and {d.milestones_total} milestone(s) loaded."
        ),
        missing=["ServiceEntrySheet"] if missing_ses else None,
    )

    has_dup_ses = d.duplicate_ses_count > 0 or d.duplicate_ses_line_count > 0
    _add(
        "RULE-SVC-DEL-DUP-SES-08",
        status="FAIL" if has_dup_ses else "PASS",
        category="FINANCIAL_DISCREPANCY" if has_dup_ses else "COMPLIANT",
        explanation=(
            f"Detected {d.duplicate_ses_count} duplicate SES header(s) and {d.duplicate_ses_line_count} duplicate SES line(s); excluded from totals."
            if has_dup_ses
            else "No duplicate service entry sheets or lines detected."
        ),
    )

    _add(
        "RULE-SVC-DEL-MISSING-CERT-09",
        status="INSUFFICIENT_EVIDENCE" if d.missing_completion_evidence_count > 0 else "PASS",
        category="INSUFFICIENT_EVIDENCE" if d.missing_completion_evidence_count > 0 else "COMPLIANT",
        explanation=(
            f"{d.missing_completion_evidence_count} accepted SES lacking completion certificate or supporting document."
            if d.missing_completion_evidence_count > 0
            else "Completion evidence is present or not yet required."
        ),
        missing=["Completion certificate document"] if d.missing_completion_evidence_count > 0 else None,
    )

    ms_not_ach = d.milestones_pending > 0 or d.milestones_rejected > 0
    _add(
        "RULE-SVC-DEL-MS-NOT-ACH-10",
        status="WARNING" if ms_not_ach else "PASS",
        category="OPERATIONAL_DELAY" if ms_not_ach else "COMPLIANT",
        explanation=(
            f"{d.milestones_pending} pending and {d.milestones_rejected} rejected milestone(s)."
            if ms_not_ach
            else "All contractual milestones are accepted or none are defined."
        ),
    )

    _add(
        "RULE-SVC-DEL-MS-NO-EVID-11",
        status="REVIEW_REQUIRED" if d.milestones_without_evidence > 0 else "PASS",
        category="INSUFFICIENT_EVIDENCE" if d.milestones_without_evidence > 0 else "COMPLIANT",
        explanation=(
            f"{d.milestones_without_evidence} accepted milestone(s) lack a linked deliverable document."
            if d.milestones_without_evidence > 0
            else "All accepted milestones have supporting deliverable evidence."
        ),
    )

    _add(
        "RULE-SVC-DEL-TS-MISMATCH-12",
        status="FAIL" if d.timesheet_mismatch_hours > ZERO else "PASS",
        category="FINANCIAL_DISCREPANCY" if d.timesheet_mismatch_hours > ZERO else "COMPLIANT",
        explanation=(
            f"SES submitted hours differ from approved timesheet hours by {d.timesheet_mismatch_hours} HR."
            if d.timesheet_mismatch_hours > ZERO
            else "Timesheet hours align with SES submissions."
        ),
    )

    _add(
        "RULE-SVC-DEL-TS-UNAPPR-13",
        status="INSUFFICIENT_EVIDENCE" if d.timesheet_unapproved_count > 0 else "PASS",
        category="INSUFFICIENT_EVIDENCE" if d.timesheet_unapproved_count > 0 else "COMPLIANT",
        explanation=(
            f"{d.timesheet_unapproved_count} timesheet(s) are still unapproved."
            if d.timesheet_unapproved_count > 0
            else "No unapproved timesheets pending."
        ),
    )

    _add(
        "RULE-SVC-DEL-PERIOD-MISM-14",
        status="FAIL" if d.service_period_mismatch_count > 0 else "PASS",
        category="FINANCIAL_DISCREPANCY" if d.service_period_mismatch_count > 0 else "COMPLIANT",
        explanation=(
            f"{d.service_period_mismatch_count} SES service period(s) fall outside contract effective dates."
            if d.service_period_mismatch_count > 0
            else "All SES service periods are within contract term."
        ),
    )

    # ── B. CONTRACTUAL RATES & PRICING ────────────────────────────────────────
    rate_diffs = [
        r for r in rates.resolutions
        if r.source_vs_contract_delta is not None and r.source_vs_contract_delta != ZERO
        and r.authoritative_rate is not None
        and abs(r.source_vs_contract_delta) > (r.authoritative_rate * r.max_tolerance_pct / Decimal("100"))
    ]
    _add(
        "RULE-SVC-RATE-DIFF-01",
        status="FAIL" if rate_diffs else "PASS",
        category="FINANCIAL_DISCREPANCY" if rate_diffs else "COMPLIANT",
        exposure=sum_decimals((abs(r.source_vs_contract_delta or ZERO) for r in rate_diffs)),
        explanation=(
            f"{len(rate_diffs)} service rate(s) differ from authoritative contractual rate beyond tolerance."
            if rate_diffs
            else "All evaluated service rates align with contractual rates."
        ),
    )

    missing_rc = [r for r in rates.resolutions if r.resolution_status == "MISSING"]
    _add(
        "RULE-SVC-RATE-MISSING-RC-02",
        status="INSUFFICIENT_EVIDENCE" if missing_rc else "PASS",
        category="INSUFFICIENT_EVIDENCE" if missing_rc else "COMPLIANT",
        explanation=(
            f"{len(missing_rc)} service item(s) lack a matching rate card or contract price schedule entry."
            if missing_rc
            else "All evaluated service items matched a contractual rate card or price schedule."
        ),
    )

    eff_issues = [r for r in rates.resolutions if r.resolution_status in ("EXPIRED", "FUTURE_EFFECTIVE")]
    _add(
        "RULE-SVC-RATE-EFF-DATE-03",
        status="FAIL" if eff_issues else "PASS",
        category="FINANCIAL_DISCREPANCY" if eff_issues else "COMPLIANT",
        explanation=(
            f"{len(eff_issues)} rate resolution(s) failed because rate cards are expired or future-effective."
            if eff_issues
            else "All matched rate cards are within effective dates."
        ),
    )

    conflicting_rc = rates.has_overlapping_rate_cards or any(r.resolution_status == "CONFLICTING" for r in rates.resolutions)
    _add(
        "RULE-SVC-RATE-OVERLAP-04",
        status="REVIEW_REQUIRED" if conflicting_rc else "PASS",
        category="DATA_QUALITY_ISSUE" if conflicting_rc else "COMPLIANT",
        explanation=(
            "Overlapping or conflicting active rate cards detected; payable blocked for affected items."
            if conflicting_rc
            else "No overlapping active rate cards detected."
        ),
    )

    uom_bad = [r for r in rates.resolutions if r.resolution_status == "UOM_INCOMPATIBLE"]
    _add(
        "RULE-SVC-RATE-UOM-MISM-05",
        status="FAIL" if uom_bad else "PASS",
        category="DATA_QUALITY_ISSUE" if uom_bad else "COMPLIANT",
        explanation=(
            f"{len(uom_bad)} service item(s) have billing units incompatible with contractual rate cards."
            if uom_bad
            else "All billing units are compatible with contractual rate cards."
        ),
    )

    model_bad = [r for r in rates.resolutions if r.resolution_status == "MODEL_MISMATCH"]
    _add(
        "RULE-SVC-RATE-MODEL-MISM-06",
        status="FAIL" if model_bad else "PASS",
        category="FINANCIAL_DISCREPANCY" if model_bad else "COMPLIANT",
        explanation=(
            f"{len(model_bad)} service item(s) use a billing model incompatible with the matched rate card."
            if model_bad
            else "Billing models match contractual rate cards."
        ),
    )

    _add(
        "RULE-SVC-RATE-OVERTIME-07",
        status="FAIL" if rates.has_overtime_discrepancy else "PASS",
        category="FINANCIAL_DISCREPANCY" if rates.has_overtime_discrepancy else "COMPLIANT",
        explanation=(
            "Overtime or holiday rate discrepancy detected against contractual multiplier."
            if rates.has_overtime_discrepancy
            else "No overtime or holiday rate discrepancies detected."
        ),
    )

    _add(
        "RULE-SVC-RATE-TIERED-08",
        status="FAIL" if rates.has_tiered_discrepancy else "PASS",
        category="FINANCIAL_DISCREPANCY" if rates.has_tiered_discrepancy else "COMPLIANT",
        explanation=(
            "Tiered rate discrepancy detected against applicable volume tier."
            if rates.has_tiered_discrepancy
            else "No tiered pricing discrepancies detected."
        ),
    )

    loc_bad = rates.has_location_discrepancy or "COND-SVC-RATE-LOCATION-MISMATCH" in cond_codes
    _add(
        "RULE-SVC-RATE-LOCATION-09",
        status="REVIEW_REQUIRED" if loc_bad else "PASS",
        category="FINANCIAL_DISCREPANCY" if loc_bad else "COMPLIANT",
        explanation=(
            "Location-specific rate discrepancy or missing plant rate coverage detected."
            if loc_bad
            else "Location-specific rates align with plant context."
        ),
    )

    unres_rates = [r for r in rates.resolutions if r.blocks_payable]
    _add(
        "RULE-SVC-RATE-UNRESOLVED-10",
        status="REVIEW_REQUIRED" if unres_rates else "PASS",
        category="INSUFFICIENT_EVIDENCE" if unres_rates else "COMPLIANT",
        explanation=(
            f"{len(unres_rates)} contractual rate(s) could not be resolved; payable blocked for affected exposure."
            if unres_rates
            else "All contractual rates resolved unambiguously."
        ),
    )

    po_drift = [r for r in rates.by_po_line_id.values() if r.po_vs_contract_delta is not None and r.po_vs_contract_delta != ZERO]
    _add(
        "RULE-SVC-RATE-PO-CTR-MISM-11",
        status="REVIEW_REQUIRED" if po_drift else "PASS",
        category="FINANCIAL_DISCREPANCY" if po_drift else "COMPLIANT",
        exposure=sum_decimals((abs(r.po_vs_contract_delta or ZERO) for r in po_drift)),
        explanation=(
            f"{len(po_drift)} service PO line rate(s) differ from contractual rate."
            if po_drift
            else "Service PO line rates align with contractual rates."
        ),
    )

    # ── C. INVOICE RECONCILIATION ─────────────────────────────────────────────
    _add(
        "RULE-SVC-INV-DUPLICATE-01",
        status="FAIL" if invoices.duplicate_invoice_count > 0 else "PASS",
        category="FINANCIAL_DISCREPANCY" if invoices.duplicate_invoice_count > 0 else "COMPLIANT",
        exposure=exp.duplicate_invoice_exposure if invoices.duplicate_invoice_count > 0 else ZERO,
        explanation=(
            f"{invoices.duplicate_invoice_count} duplicate supplier invoice(s) detected."
            if invoices.duplicate_invoice_count > 0
            else "No duplicate supplier invoices detected."
        ),
    )

    _add(
        "RULE-SVC-INV-DUP-LINE-02",
        status="FAIL" if invoices.duplicate_invoice_line_count > 0 else "PASS",
        category="FINANCIAL_DISCREPANCY" if invoices.duplicate_invoice_line_count > 0 else "COMPLIANT",
        exposure=exp.duplicate_invoice_exposure if invoices.duplicate_invoice_line_count > 0 else ZERO,
        explanation=(
            f"{invoices.duplicate_invoice_line_count} duplicate service invoice line(s) detected."
            if invoices.duplicate_invoice_line_count > 0
            else "No duplicate service invoice lines detected."
        ),
    )

    # F2: Strictly excess billed quantity (excludes pending acceptance, rejected service, and unsupported lines)
    _add(
        "RULE-SVC-INV-QTY-EXCEED-03",
        status="FAIL" if exp.excess_quantity_hold > ZERO else "PASS",
        category="FINANCIAL_DISCREPANCY" if exp.excess_quantity_hold > ZERO else "COMPLIANT",
        exposure=exp.excess_quantity_hold,
        explanation=(
            f"Invoiced charges include {exp.excess_quantity_hold} {ccy} of excess billed quantity beyond "
            "submitted/supported SES or milestone quantities (pending, rejected, and unsupported lines reported separately)."
            if exp.excess_quantity_hold > ZERO
            else "No excess billed quantity beyond submitted/supported service quantities."
        ),
    )

    _add(
        "RULE-SVC-INV-RATE-EXCEED-04",
        status="FAIL" if exp.price_discrepancy > ZERO else "PASS",
        category="FINANCIAL_DISCREPANCY" if exp.price_discrepancy > ZERO else "COMPLIANT",
        exposure=exp.price_discrepancy,
        explanation=(
            f"Service invoice unit rates exceed contractual rates by {exp.price_discrepancy} {ccy}."
            if exp.price_discrepancy > ZERO
            else "Service invoice unit rates do not exceed contractual rates."
        ),
    )

    amt_exceed = exp.gross_service_invoice_amount > exp.accepted_service_value and exp.gross_service_invoice_amount > ZERO
    _add(
        "RULE-SVC-INV-AMT-EXCEED-05",
        status="FAIL" if amt_exceed else "PASS",
        category="FINANCIAL_DISCREPANCY" if amt_exceed else "COMPLIANT",
        exposure=(exp.gross_service_invoice_amount - exp.accepted_service_value) if amt_exceed else ZERO,
        explanation=(
            f"Gross service invoice ({exp.gross_service_invoice_amount} {ccy}) exceeds accepted service value ({exp.accepted_service_value} {ccy})."
            if amt_exceed
            else "Service invoice amount is within accepted service value."
        ),
    )

    _add(
        "RULE-SVC-INV-PERIOD-MISM-06",
        status="WARNING" if invoices.invoice_period_mismatch_count > 0 else "PASS",
        category="DATA_QUALITY_ISSUE" if invoices.invoice_period_mismatch_count > 0 else "COMPLIANT",
        explanation=(
            f"{invoices.invoice_period_mismatch_count} invoice service period mismatch(es) detected."
            if invoices.invoice_period_mismatch_count > 0
            else "Invoice service periods match SES/contract periods."
        ),
    )

    _add(
        "RULE-SVC-INV-UNSUPP-LINE-07",
        status="FAIL" if invoices.unsupported_line_count > 0 else "PASS",
        category="FINANCIAL_DISCREPANCY" if invoices.unsupported_line_count > 0 else "COMPLIANT",
        exposure=exp.unsupported_line_hold if invoices.unsupported_line_count > 0 else ZERO,
        explanation=(
            f"{invoices.unsupported_line_count} unsupported service invoice line(s) totaling {exp.unsupported_line_hold} {ccy} detected."
            if invoices.unsupported_line_count > 0
            else "All service invoice lines are supported."
        ),
    )

    _add(
        "RULE-SVC-INV-NO-SES-REF-08",
        status="REVIEW_REQUIRED" if invoices.missing_ses_line_ref_count > 0 else "PASS",
        category="INSUFFICIENT_EVIDENCE" if invoices.missing_ses_line_ref_count > 0 else "COMPLIANT",
        explanation=(
            f"{invoices.missing_ses_line_ref_count} service invoice line(s) lack a service_entry_line_id reference."
            if invoices.missing_ses_line_ref_count > 0
            else "All service invoice lines reference SES lines or milestones."
        ),
    )

    _add(
        "RULE-SVC-INV-NO-WO-REF-09",
        status="WARNING" if invoices.missing_wo_ref_count > 0 else "PASS",
        category="INSUFFICIENT_EVIDENCE" if invoices.missing_wo_ref_count > 0 else "COMPLIANT",
        explanation=(
            f"{invoices.missing_wo_ref_count} service invoice(s) lack a work_order_id reference."
            if invoices.missing_wo_ref_count > 0
            else "All service invoices reference a work order."
        ),
    )

    _add(
        "RULE-SVC-INV-MIXED-ALLOC-10",
        status="FAIL" if invoices.mixed_allocation_mismatch_count > 0 else "PASS",
        category="DATA_QUALITY_ISSUE" if invoices.mixed_allocation_mismatch_count > 0 else "COMPLIANT",
        explanation=(
            f"{invoices.mixed_allocation_mismatch_count} mixed invoice(s) failed line-to-header subtotal reconciliation."
            if invoices.mixed_allocation_mismatch_count > 0
            else "Mixed invoice domain allocations reconcile to header subtotals."
        ),
    )

    _add(
        "RULE-SVC-INV-CREDIT-MISM-11",
        status="WARNING" if invoices.credit_note_mismatch_count > 0 else "PASS",
        category="DATA_QUALITY_ISSUE" if invoices.credit_note_mismatch_count > 0 else "COMPLIANT",
        explanation=(
            f"{invoices.credit_note_mismatch_count} credit note alignment issue(s) detected."
            if invoices.credit_note_mismatch_count > 0
            else "Credit note adjustments align with parent invoices."
        ),
    )

    _add(
        "RULE-SVC-INV-DEBIT-EXP-12",
        status="WARNING" if exp.debit_note_adjustments > ZERO else "PASS",
        category="FINANCIAL_DISCREPANCY" if exp.debit_note_adjustments > ZERO else "COMPLIANT",
        exposure=exp.debit_note_adjustments,
        explanation=(
            f"Debit note exposure of {exp.debit_note_adjustments} {ccy} held pending review."
            if exp.debit_note_adjustments > ZERO
            else "No debit note exposure present."
        ),
    )

    _add(
        "RULE-SVC-INV-FX-MISMATCH-13",
        status="REVIEW_REQUIRED" if validation.blocks_payable_currency_mismatch else "PASS",
        category="FINANCIAL_DISCREPANCY" if validation.blocks_payable_currency_mismatch else "COMPLIANT",
        exposure=exp.other_unresolved_exposure if validation.blocks_payable_currency_mismatch else ZERO,
        explanation=(
            "Currency mismatch detected relative to governing currency; payable blocked without auto-FX."
            if validation.blocks_payable_currency_mismatch
            else "All evaluated records share a consistent ISO-4217 currency."
        ),
    )

    _add(
        "RULE-SVC-INV-TAX-DISC-14",
        status="WARNING" if invoices.tax_discrepancy_count > 0 else "PASS",
        category="DATA_QUALITY_ISSUE" if invoices.tax_discrepancy_count > 0 else "COMPLIANT",
        exposure=invoices.total_tax_discrepancy,
        explanation=(
            f"{invoices.tax_discrepancy_count} invoice line tax discrepancy(ies) totaling {invoices.total_tax_discrepancy} {ccy}."
            if invoices.tax_discrepancy_count > 0
            else "No invoice line tax discrepancies detected."
        ),
    )

    # ── D. SLA COMPLIANCE ─────────────────────────────────────────────────────
    resp_breach = [m for m in sla.measurements if m.measurement_type == "RESPONSE_TIME_HOURS" and m.breach_status == "BREACHED"]
    res_breach = [m for m in sla.measurements if m.measurement_type == "RESOLUTION_TIME_HOURS" and m.breach_status == "BREACHED"]
    resp_met = [m for m in sla.measurements if m.measurement_type == "RESPONSE_TIME_HOURS" and m.breach_status == "MET"]
    res_met = [m for m in sla.measurements if m.measurement_type == "RESOLUTION_TIME_HOURS" and m.breach_status == "MET"]

    _add(
        "RULE-SVC-SLA-RESP-BREACH-01",
        status="FAIL" if resp_breach else "PASS",
        category="SUPPLIER_NON_COMPLIANCE" if resp_breach else "COMPLIANT",
        exposure=sum_decimals((m.potential_credit_amount for m in resp_breach)),
        explanation=f"{len(resp_breach)} response SLA breach(es) detected." if resp_breach else "No response SLA breaches.",
    )
    _add(
        "RULE-SVC-SLA-RES-BREACH-02",
        status="FAIL" if res_breach else "PASS",
        category="SUPPLIER_NON_COMPLIANCE" if res_breach else "COMPLIANT",
        exposure=sum_decimals((m.potential_credit_amount for m in res_breach)),
        explanation=f"{len(res_breach)} resolution SLA breach(es) detected." if res_breach else "No resolution SLA breaches.",
    )
    _add(
        "RULE-SVC-SLA-RESP-MET-03",
        status="PASS",
        category="COMPLIANT",
        explanation=f"{len(resp_met)} response SLA measurement(s) met within threshold.",
    )
    _add(
        "RULE-SVC-SLA-RES-MET-04",
        status="PASS",
        category="COMPLIANT",
        explanation=f"{len(res_met)} resolution SLA measurement(s) met within threshold.",
    )
    _add(
        "RULE-SVC-SLA-MISSING-TS-05",
        status="INSUFFICIENT_EVIDENCE" if sla.missing_timestamp_count > 0 else "PASS",
        category="INSUFFICIENT_EVIDENCE" if sla.missing_timestamp_count > 0 else "COMPLIANT",
        explanation=f"{sla.missing_timestamp_count} SLA measurement(s) unresolved due to missing incident timestamps." if sla.missing_timestamp_count > 0 else "All required incident timestamps present.",
    )
    _add(
        "RULE-SVC-SLA-MISSING-DEF-06",
        status="INSUFFICIENT_EVIDENCE" if sla.missing_sla_definition_count > 0 else "PASS",
        category="INSUFFICIENT_EVIDENCE" if sla.missing_sla_definition_count > 0 else "COMPLIANT",
        explanation=f"{sla.missing_sla_definition_count} incident(s) lack a matching SLA definition (no default assumed)." if sla.missing_sla_definition_count > 0 else "All incidents matched contractual SLA definitions.",
    )
    missing_meas = sla.missing_measurement_evidence_count > 0 or "COND-SVC-MISSING-BUSINESS-CALENDAR" in cond_codes
    _add(
        "RULE-SVC-SLA-MISSING-MEAS-07",
        status="INSUFFICIENT_EVIDENCE" if missing_meas else "PASS",
        category="INSUFFICIENT_EVIDENCE" if missing_meas else "COMPLIANT",
        explanation="SLA measurement evidence or business calendar is missing." if missing_meas else "SLA measurement evidence and calendars are present.",
    )
    _add(
        "RULE-SVC-SLA-INVALID-PAUSE-08",
        status="FAIL" if sla.invalid_pause_count > 0 else "PASS",
        category="DATA_QUALITY_ISSUE" if sla.invalid_pause_count > 0 else "COMPLIANT",
        explanation=f"{sla.invalid_pause_count} invalid or inverted SLA clock pause sequence(s) detected." if sla.invalid_pause_count > 0 else "No invalid SLA clock pauses.",
    )
    _add(
        "RULE-SVC-SLA-UNAPPR-EXCL-09",
        status="REVIEW_REQUIRED" if sla.unapproved_exclusion_count > 0 else "PASS",
        category="DATA_QUALITY_ISSUE" if sla.unapproved_exclusion_count > 0 else "COMPLIANT",
        explanation=f"{sla.unapproved_exclusion_count} unapproved SLA pause/exclusion(s) were NOT deducted from SLA clocks." if sla.unapproved_exclusion_count > 0 else "No unapproved SLA exclusions.",
    )
    if sla.reopen_policy_missing_count > 0:
        _add(
            "RULE-SVC-SLA-REOPENED-10",
            status="REVIEW_REQUIRED",
            category="INSUFFICIENT_EVIDENCE",
            severity="HIGH",
            explanation=(
                f"{sla.reopened_incident_count} reopened incident(s) detected, with {sla.reopen_policy_missing_count} "
                "missing a contractual reopenPolicy (CONTINUOUS or CUMULATIVE_ACTIVE); SLA credit withheld."
            ),
            missing=["Contractual reopenPolicy on ServiceSlaDefinition.raw_metadata"],
        )
    elif sla.reopened_incident_count > 0:
        _add(
            "RULE-SVC-SLA-REOPENED-10",
            status="WARNING",
            category="OPERATIONAL_DELAY",
            explanation=f"{sla.reopened_incident_count} reopened incident(s) evaluated using explicit contractual reopenPolicy.",
        )
    else:
        _add(
            "RULE-SVC-SLA-REOPENED-10",
            status="PASS",
            category="COMPLIANT",
            explanation="No reopened incidents.",
        )
    _add(
        "RULE-SVC-SLA-OVERLAP-11",
        status="WARNING" if sla.overlapping_incident_count > 0 else "PASS",
        category="DATA_QUALITY_ISSUE" if sla.overlapping_incident_count > 0 else "COMPLIANT",
        explanation=f"{sla.overlapping_incident_count} overlapping incident(s) detected; credits deduplicated." if sla.overlapping_incident_count > 0 else "No overlapping incidents.",
    )
    _add(
        "RULE-SVC-SLA-CONFLICT-12",
        status="REVIEW_REQUIRED" if sla.measurement_conflict_count > 0 else "PASS",
        category="DATA_QUALITY_ISSUE" if sla.measurement_conflict_count > 0 else "COMPLIANT",
        explanation=f"{sla.measurement_conflict_count} source SLA measurement(s) conflict with computed metrics." if sla.measurement_conflict_count > 0 else "Source SLA measurements agree with computed metrics.",
    )
    _add(
        "RULE-SVC-SLA-CREDIT-ELIG-13",
        status="WARNING" if sla.total_potential_sla_credit > ZERO else "PASS",
        category="FINANCIAL_DISCREPANCY" if sla.total_potential_sla_credit > ZERO else "COMPLIANT",
        exposure=sla.total_potential_sla_credit,
        explanation=(
            f"Potential SLA credit of {sla.total_potential_sla_credit} {ccy} eligible (not auto-applied)."
            if sla.total_potential_sla_credit > ZERO
            else "No SLA credit eligibility triggered."
        ),
    )
    _add(
        "RULE-SVC-SLA-CREDIT-UNRES-14",
        status="REVIEW_REQUIRED" if sla.credit_unresolved_count > 0 else "PASS",
        category="INSUFFICIENT_EVIDENCE" if sla.credit_unresolved_count > 0 else "COMPLIANT",
        explanation=f"{sla.credit_unresolved_count} SLA credit calculation(s) could not be resolved." if sla.credit_unresolved_count > 0 else "All applicable SLA credits resolved cleanly.",
    )

    # ── E. EVIDENCE & DATA QUALITY ────────────────────────────────────────────
    _add(
        "RULE-SVC-EVID-NO-CONTRACT-01",
        status="INSUFFICIENT_EVIDENCE" if validation.blocks_payable_contract_missing else "PASS",
        category="INSUFFICIENT_EVIDENCE" if validation.blocks_payable_contract_missing else "COMPLIANT",
        exposure=exp.other_unresolved_exposure if validation.blocks_payable_contract_missing else ZERO,
        explanation="No governing contract linked; payable blocked." if validation.blocks_payable_contract_missing else "Governing contract linked.",
    )
    _add(
        "RULE-SVC-EVID-NO-WO-02",
        status="INSUFFICIENT_EVIDENCE" if validation.has_missing_work_order else "PASS",
        category="INSUFFICIENT_EVIDENCE" if validation.has_missing_work_order else "COMPLIANT",
        explanation="No linked work order in evidence chain." if validation.has_missing_work_order else "Work order linked.",
    )
    no_acc = d.accepted_qty == ZERO and d.milestones_accepted == 0
    _add(
        "RULE-SVC-EVID-NO-ACC-03",
        status="INSUFFICIENT_EVIDENCE" if no_acc else "PASS",
        category="INSUFFICIENT_EVIDENCE" if no_acc else "COMPLIANT",
        explanation="No verified accepted service quantity or milestone evidence yet." if no_acc else "Verified service acceptance evidence present.",
    )
    _add(
        "RULE-SVC-EVID-UNVER-CORR-04",
        status="REVIEW_REQUIRED" if validation.has_unverified_ai_correlations else "PASS",
        category="INSUFFICIENT_EVIDENCE" if validation.has_unverified_ai_correlations else "COMPLIANT",
        explanation="Unverified AI_PROPOSED correlation links excluded from authoritative calculations." if validation.has_unverified_ai_correlations else "No unverified AI-proposed correlation links.",
    )
    _add(
        "RULE-SVC-EVID-CONTRA-05",
        status="WARNING" if validation.has_contradictory_evidence else "PASS",
        category="FINANCIAL_DISCREPANCY" if validation.has_contradictory_evidence else "COMPLIANT",
        explanation="Contradictory supplier email or disputed correlation link requires review." if validation.has_contradictory_evidence else "No contradictory evidence detected.",
    )
    _add(
        "RULE-SVC-EVID-QUARANTINE-06",
        status="INSUFFICIENT_EVIDENCE" if validation.has_open_quarantine_dependencies else "PASS",
        category="INTEGRATION_FAILURE" if validation.has_open_quarantine_dependencies else "COMPLIANT",
        explanation="Open quarantined source records exist; resolve and replay before treating omissions as breach." if validation.has_open_quarantine_dependencies else "No open quarantined source records.",
    )
    id_issue = validation.has_unverified_supplier_mapping or validation.blocks_payable_supplier_mismatch
    _add(
        "RULE-SVC-EVID-IDENTITY-07",
        status="REVIEW_REQUIRED" if id_issue else "PASS",
        category="DATA_QUALITY_ISSUE" if id_issue else "COMPLIANT",
        explanation="Supplier lacks verified external mapping or mismatches contract supplier." if id_issue else "Supplier identity mapping verified.",
    )
    _add(
        "RULE-SVC-EVID-PROVENANCE-08",
        status="WARNING" if validation.has_missing_provenance else "PASS",
        category="DATA_QUALITY_ISSUE" if validation.has_missing_provenance else "COMPLIANT",
        explanation="One or more records lack complete source provenance metadata." if validation.has_missing_provenance else "Source provenance metadata present.",
    )

    return results
