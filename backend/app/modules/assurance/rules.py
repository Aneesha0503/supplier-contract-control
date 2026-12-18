"""Versioned Deterministic Assurance Rule Registry & Evaluator (Task 2C.3).

Covers all 5 rule families:
  - QUANTITY: ordered exceeded / over-delivery, invoice qty exceeded, undelivered, quality pending, rejected qty
  - PRICE: contract vs PO price variance, invoice vs authoritative price variance, missing contractual price
  - INVOICE: duplicate invoice, FX mismatch, unresolved allocation, credit/debit adjustment mismatch
  - PAYMENT: unallocated payment, duplicate payment reference, overpayment / outstanding balance
  - EVIDENCE: missing contract, missing GRN, missing inspection, unverified AI correlation,
              contradictory evidence, quarantined source dependency

Critical governance invariant:
Missing records, pending inspections, unresolved identities, or quarantined source events are
NEVER classified as `SUPPLIER_NON_COMPLIANCE` — they explicitly emit `INSUFFICIENT_EVIDENCE`,
`OPERATIONAL_DELAY`, `DATA_QUALITY_ISSUE`, or `INTEGRATION_FAILURE`.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from app.modules.assurance.evidence_loader import LoadedAssuranceEvidence
from app.modules.assurance.evidence_validator import EvidenceValidationReport
from app.modules.assurance.financial_calculator import sum_decimals
from app.modules.assurance.invoice_reconciliation import InvoiceReconciliationOutput
from app.modules.assurance.models import (
    RULE_ENGINE_VERSION,
    ZERO,
    EvidenceRef,
    RuleEvaluationResult,
    UnresolvedCondition,
)
from app.modules.assurance.payment_reconciliation import PaymentReconciliationOutput
from app.modules.assurance.price_reconciliation import PriceReconciliationOutput
from app.modules.assurance.quantity_reconciliation import QuantityReconciliationOutput


@dataclass(frozen=True)
class RuleDefinition:
    rule_id: str
    rule_name: str
    rule_family: str  # QUANTITY | PRICE | INVOICE | PAYMENT | EVIDENCE
    description: str
    default_severity: str  # INFO | LOW | MEDIUM | HIGH | CRITICAL
    applicable_record_types: tuple[str, ...]
    required_evidence: tuple[str, ...]
    explanation_template: str
    rule_version: str = RULE_ENGINE_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "ruleId": self.rule_id,
            "ruleName": self.rule_name,
            "ruleFamily": self.rule_family,
            "description": self.description,
            "defaultSeverity": self.default_severity,
            "applicableRecordTypes": list(self.applicable_record_types),
            "requiredEvidence": list(self.required_evidence),
            "explanationTemplate": self.explanation_template,
            "ruleVersion": self.rule_version,
        }


RULE_REGISTRY: tuple[RuleDefinition, ...] = (
    # QUANTITY FAMILY
    RuleDefinition(
        rule_id="RULE-QTY-OVERDELIV-01",
        rule_name="Over-Delivery Beyond Ordered Quantity",
        rule_family="QUANTITY",
        description="Detects total posted GRN receipts exceeding PO line ordered quantity.",
        default_severity="MEDIUM",
        applicable_record_types=("PO_LINE", "GRN_LINE"),
        required_evidence=("PURCHASE_ORDER", "GOODS_RECEIPT"),
        explanation_template="Received quantity exceeds ordered quantity by {over_qty}; excess held separately.",
    ),
    RuleDefinition(
        rule_id="RULE-QTY-INV-EXCEEDED-02",
        rule_name="Invoice Quantity Exceeds Accepted Quantity",
        rule_family="QUANTITY",
        description="Detects supplier invoice lines billing quantities beyond QMS-accepted goods.",
        default_severity="HIGH",
        applicable_record_types=("PO_LINE", "INVOICE_LINE", "QUALITY_INSPECTION"),
        required_evidence=("PURCHASE_ORDER", "GOODS_RECEIPT", "QUALITY_INSPECTION", "SUPPLIER_INVOICE"),
        explanation_template="Invoiced amount includes unaccepted, rejected, undelivered, or excess units ({hold_amt}).",
    ),
    RuleDefinition(
        rule_id="RULE-QTY-UNDELIVERED-03",
        rule_name="Undelivered PO Quantity",
        rule_family="QUANTITY",
        description="Identifies remaining ordered quantity not yet received on posted GRNs.",
        default_severity="MEDIUM",
        applicable_record_types=("PO_LINE", "GRN_LINE"),
        required_evidence=("PURCHASE_ORDER", "GOODS_RECEIPT"),
        explanation_template="Remaining undelivered quantity is {undelivered_qty} (value {undelivered_val}).",
    ),
    RuleDefinition(
        rule_id="RULE-QTY-QMS-PENDING-04",
        rule_name="Quality Inspection Pending on Received Goods",
        rule_family="QUANTITY",
        description="Identifies received goods awaiting completed QMS inspection (never treated as breach).",
        default_severity="MEDIUM",
        applicable_record_types=("GRN_LINE", "QUALITY_INSPECTION"),
        required_evidence=("GOODS_RECEIPT", "QUALITY_INSPECTION"),
        explanation_template="Quality inspection pending on {pending_qty} units (value {pending_val}).",
    ),
    RuleDefinition(
        rule_id="RULE-QTY-QMS-REJECTED-05",
        rule_name="QMS Rejected Quantity",
        rule_family="QUANTITY",
        description="Identifies delivered goods formally rejected by QMS inspection.",
        default_severity="HIGH",
        applicable_record_types=("GRN_LINE", "QUALITY_INSPECTION", "NCR"),
        required_evidence=("GOODS_RECEIPT", "QUALITY_INSPECTION"),
        explanation_template="QMS rejected {rejected_qty} units (value {rejected_val}).",
    ),
    # PRICE FAMILY
    RuleDefinition(
        rule_id="RULE-PRICE-PO-CONTRACT-01",
        rule_name="PO Unit Price Differs From Contract Schedule",
        rule_family="PRICE",
        description="Detects PO unit price deviating from authoritative contract price schedule beyond tolerance.",
        default_severity="MEDIUM",
        applicable_record_types=("CONTRACT", "PO_LINE"),
        required_evidence=("CONTRACT", "PURCHASE_ORDER"),
        explanation_template="PO unit price differs from contract price schedule; review for approved amendment.",
    ),
    RuleDefinition(
        rule_id="RULE-PRICE-INV-VAR-02",
        rule_name="Invoice Unit Price Exceeds Agreed Price",
        rule_family="PRICE",
        description="Detects supplier invoice billing above authoritative contract/PO unit price.",
        default_severity="HIGH",
        applicable_record_types=("CONTRACT", "PO_LINE", "INVOICE_LINE"),
        required_evidence=("PURCHASE_ORDER", "SUPPLIER_INVOICE"),
        explanation_template="Invoice price variance hold of {price_hold} detected above authoritative unit price.",
    ),
    RuleDefinition(
        rule_id="RULE-PRICE-MISSING-CONTRACT-03",
        rule_name="Missing Contractual Price Evidence",
        rule_family="PRICE",
        description="Flags PO lines lacking a matching SKU entry in contract price_schedule (PO fallback active).",
        default_severity="MEDIUM",
        applicable_record_types=("CONTRACT", "PO_LINE"),
        required_evidence=("CONTRACT",),
        explanation_template="Contract price schedule missing for SKU(s); PO price fallback used pending contract verification.",
    ),
    # INVOICE FAMILY
    RuleDefinition(
        rule_id="RULE-INV-DUPLICATE-01",
        rule_name="Duplicate Supplier Invoice Detected",
        rule_family="INVOICE",
        description="Detects duplicate supplier invoices by fingerprint or natural invoice key.",
        default_severity="CRITICAL",
        applicable_record_types=("SUPPLIER_INVOICE",),
        required_evidence=("SUPPLIER_INVOICE",),
        explanation_template="{dup_count} duplicate invoice(s) detected with exposure {dup_exp}.",
    ),
    RuleDefinition(
        rule_id="RULE-INV-FX-MISMATCH-02",
        rule_name="Invoice Currency Mismatch With Governing Contract",
        rule_family="INVOICE",
        description="Flags valid foreign-currency invoices differing from contract/PO currency without auto-FX.",
        default_severity="HIGH",
        applicable_record_types=("CONTRACT", "SUPPLIER_INVOICE"),
        required_evidence=("CONTRACT", "SUPPLIER_INVOICE"),
        explanation_template="Invoice currency differs from governing currency; payable blocked pending manual FX review.",
    ),
    RuleDefinition(
        rule_id="RULE-INV-ALLOCATION-03",
        rule_name="Unresolved Invoice Line Allocation",
        rule_family="INVOICE",
        description="Flags invoice lines or header-only invoices that cannot be unambiguously mapped to PO lines.",
        default_severity="HIGH",
        applicable_record_types=("SUPPLIER_INVOICE", "INVOICE_LINE", "PO_LINE"),
        required_evidence=("PURCHASE_ORDER", "SUPPLIER_INVOICE"),
        explanation_template="Invoice allocation to PO lines is ambiguous or unsupported.",
    ),
    RuleDefinition(
        rule_id="RULE-INV-MEMO-MISMATCH-04",
        rule_name="Credit/Debit Note Adjustment Mismatch",
        rule_family="INVOICE",
        description="Flags unlinked credit/debit notes or credit notes exceeding parent invoice amount.",
        default_severity="MEDIUM",
        applicable_record_types=("SUPPLIER_INVOICE",),
        required_evidence=("SUPPLIER_INVOICE",),
        explanation_template="Credit or debit note lacks valid parent invoice alignment.",
    ),
    # PAYMENT FAMILY
    RuleDefinition(
        rule_id="RULE-PAY-UNALLOCATED-01",
        rule_name="Unallocated Supplier Payment Reference",
        rule_family="PAYMENT",
        description="Flags supplier payment references without an invoice_id (never auto-subtracted).",
        default_severity="MEDIUM",
        applicable_record_types=("PAYMENT_REFERENCE",),
        required_evidence=("PAYMENT_REFERENCE",),
        explanation_template="Unallocated supplier payments totaling {unalloc_amt} preserved without invoice deduction.",
    ),
    RuleDefinition(
        rule_id="RULE-PAY-DUPLICATE-02",
        rule_name="Duplicate Payment Reference",
        rule_family="PAYMENT",
        description="Detects duplicate payment reference numbers against the same invoice.",
        default_severity="HIGH",
        applicable_record_types=("PAYMENT_REFERENCE",),
        required_evidence=("PAYMENT_REFERENCE",),
        explanation_template="Duplicate payment references totaling {dup_pay_amt} excluded from double subtraction.",
    ),
    RuleDefinition(
        rule_id="RULE-PAY-OVERPAID-03",
        rule_name="Confirmed Payments Exceed Supported Payable",
        rule_family="PAYMENT",
        description="Identifies potential recovery when confirmed PAID amounts exceed evidence-supported payable.",
        default_severity="HIGH",
        applicable_record_types=("PAYMENT_REFERENCE", "SUPPLIER_INVOICE"),
        required_evidence=("SUPPLIER_INVOICE", "PAYMENT_REFERENCE"),
        explanation_template="Confirmed payments exceed supported payable by {recovery_amt}; potential recovery identified.",
    ),
    # EVIDENCE FAMILY
    RuleDefinition(
        rule_id="RULE-EVID-MISSING-CONTRACT-01",
        rule_name="Missing Governing Contract",
        rule_family="EVIDENCE",
        description="Blocks payable release when no governing contract is linked.",
        default_severity="HIGH",
        applicable_record_types=("CONTRACT", "PURCHASE_ORDER"),
        required_evidence=("CONTRACT",),
        explanation_template="No governing contract linked to PO/invoice; insufficient evidence to release payable.",
    ),
    RuleDefinition(
        rule_id="RULE-EVID-MISSING-GRN-02",
        rule_name="Missing Goods Receipt Evidence",
        rule_family="EVIDENCE",
        description="Flags POs with no posted goods receipts yet (operational delay / insufficient evidence).",
        default_severity="MEDIUM",
        applicable_record_types=("PURCHASE_ORDER", "GOODS_RECEIPT"),
        required_evidence=("GOODS_RECEIPT",),
        explanation_template="No posted goods receipts exist for this PO yet.",
    ),
    RuleDefinition(
        rule_id="RULE-EVID-UNVERIFIED-AI-LINK-03",
        rule_name="Unverified AI-Proposed Correlation Link",
        rule_family="EVIDENCE",
        description="Flags AI-proposed links awaiting human verification; excluded from authoritative calculation.",
        default_severity="LOW",
        applicable_record_types=("CORRELATION_LINK",),
        required_evidence=("CORRELATION_LINK",),
        explanation_template="One or more AI_PROPOSED correlation links remain UNVERIFIED and are not treated as verified.",
    ),
    RuleDefinition(
        rule_id="RULE-EVID-CONTRADICTORY-04",
        rule_name="Contradictory Source Evidence",
        rule_family="EVIDENCE",
        description="Flags disputed correlation links or supplier emails contradicting contractual terms.",
        default_severity="MEDIUM",
        applicable_record_types=("EMAIL_MESSAGE", "CORRELATION_LINK"),
        required_evidence=("EMAIL_MESSAGE", "CORRELATION_LINK"),
        explanation_template="Contradictory supplier communication or disputed correlation link requires analyst review.",
    ),
    RuleDefinition(
        rule_id="RULE-EVID-QUARANTINED-SRC-05",
        rule_name="Quarantined Integration Record Dependency",
        rule_family="EVIDENCE",
        description="Flags open quarantined source records affecting this PO/supplier (integration issue, not breach).",
        default_severity="MEDIUM",
        applicable_record_types=("QUARANTINED_RECORD",),
        required_evidence=("QUARANTINED_RECORD",),
        explanation_template="Open quarantined source records exist; resolve and replay before treating omissions as supplier breach.",
    ),
)

RULE_DEF_MAP: dict[str, RuleDefinition] = {r.rule_id: r for r in RULE_REGISTRY}


def evaluate_assurance_rules(
    evidence: LoadedAssuranceEvidence,
    *,
    validation: EvidenceValidationReport,
    qty_out: QuantityReconciliationOutput,
    price_out: PriceReconciliationOutput,
    inv_out: InvoiceReconciliationOutput,
    pay_out: PaymentReconciliationOutput,
    all_unresolved: list[UnresolvedCondition],
    rule_version: str = RULE_ENGINE_VERSION,
) -> list[RuleEvaluationResult]:
    results: list[RuleEvaluationResult] = []
    exp = inv_out.exposure

    total_ordered = sum_decimals((l.ordered_qty for l in qty_out.lines))
    total_over = sum_decimals((l.over_delivered_qty for l in qty_out.lines))
    total_undeliv = sum_decimals((l.undelivered_qty for l in qty_out.lines))
    total_pending = sum_decimals((l.quality_pending_qty for l in qty_out.lines))
    total_rejected = sum_decimals((l.rejected_qty for l in qty_out.lines))

    def _add(
        rule_id: str,
        *,
        status: str,
        finding_category: str,
        exposure: Decimal = ZERO,
        explanation: str,
        refs: list[EvidenceRef] | None = None,
        missing: list[str] | None = None,
        severity_override: str | None = None,
    ) -> None:
        rdef = RULE_DEF_MAP[rule_id]
        results.append(
            RuleEvaluationResult(
                rule_id=rdef.rule_id,
                rule_name=rdef.rule_name,
                rule_family=rdef.rule_family,
                rule_version=rule_version,
                severity=severity_override or rdef.default_severity,
                status=status,
                finding_category=finding_category,
                calculated_exposure=exposure,
                explanation=explanation,
                evidence_refs=refs or [],
                missing_evidence=missing or [],
            )
        )

    # ── QUANTITY RULES ────────────────────────────────────────────────────────
    if total_over > ZERO:
        _add(
            "RULE-QTY-OVERDELIV-01",
            status="WARNING",
            finding_category="FINANCIAL_DISCREPANCY",
            exposure=exp.over_delivery_hold if exp.over_delivery_hold > ZERO else exp.over_delivered_goods_value,
            explanation=(
                f"Over-delivered quantity of {total_over} exceeds PO ordered quantity ({total_ordered}). "
                f"Over-delivery value ({exp.over_delivered_goods_value}) is isolated outside ordered payable capacity."
            ),
            refs=[r for l in qty_out.lines if l.over_delivered_qty > ZERO for r in l.evidence_refs],
        )
    else:
        _add(
            "RULE-QTY-OVERDELIV-01",
            status="PASS",
            finding_category="COMPLIANT",
            explanation="Total received quantity is within PO ordered quantity.",
        )

    qty_inv_hold = sum_decimals(
        (
            exp.quality_pending_hold,
            exp.quality_rejection_hold,
            exp.undelivered_quantity_hold,
            exp.over_delivery_hold,
            exp.excess_quantity_exposure,
        )
    )
    if qty_inv_hold > ZERO:
        _add(
            "RULE-QTY-INV-EXCEEDED-02",
            status="FAIL",
            finding_category="FINANCIAL_DISCREPANCY",
            exposure=qty_inv_hold,
            explanation=(
                f"Supplier invoice bills {qty_inv_hold} {exp.currency} beyond QMS-verified accepted goods "
                f"(pending={exp.quality_pending_hold}, rejected={exp.quality_rejection_hold}, "
                f"undelivered={exp.undelivered_quantity_hold}, overDelivered={exp.over_delivery_hold}, "
                f"excess={exp.excess_quantity_exposure})."
            ),
            refs=[r for ie in inv_out.invoice_evaluations for r in ie.evidence_refs],
        )
    else:
        _add(
            "RULE-QTY-INV-EXCEEDED-02",
            status="PASS",
            finding_category="COMPLIANT",
            explanation="Billed quantities do not exceed QMS-verified accepted quantities.",
        )

    if total_undeliv > ZERO:
        _add(
            "RULE-QTY-UNDELIVERED-03",
            status="WARNING" if exp.undelivered_quantity_hold == ZERO else "FAIL",
            finding_category=(
                "FINANCIAL_DISCREPANCY" if exp.undelivered_quantity_hold > ZERO else "OPERATIONAL_DELAY"
            ),
            exposure=exp.undelivered_quantity_hold if exp.undelivered_quantity_hold > ZERO else exp.undelivered_goods_value,
            explanation=(
                f"Undelivered quantity is {total_undeliv} (PO value {exp.undelivered_goods_value} {exp.currency}; "
                f"billed undelivered hold={exp.undelivered_quantity_hold})."
            ),
            refs=[r for l in qty_out.lines if l.undelivered_qty > ZERO for r in l.evidence_refs],
        )
    else:
        _add(
            "RULE-QTY-UNDELIVERED-03",
            status="PASS",
            finding_category="COMPLIANT",
            explanation="All ordered quantities have been delivered on posted GRNs.",
        )

    if total_pending > ZERO:
        # CRITICAL: Missing/pending QMS inspection is INSUFFICIENT_EVIDENCE, NEVER supplier breach!
        _add(
            "RULE-QTY-QMS-PENDING-04",
            status="INSUFFICIENT_EVIDENCE",
            finding_category="INSUFFICIENT_EVIDENCE",
            exposure=exp.quality_pending_hold if exp.quality_pending_hold > ZERO else exp.quality_pending_value,
            explanation=(
                f"Quality inspection is still pending for {total_pending} delivered units "
                f"(value {exp.quality_pending_value} {exp.currency}). Held pending QMS evidence; "
                "NOT classified as supplier non-compliance."
            ),
            refs=[r for l in qty_out.lines if l.quality_pending_qty > ZERO for r in l.evidence_refs],
            missing=["Completed QMS quality inspection lot for uninspected GRN(s)"],
        )
    else:
        _add(
            "RULE-QTY-QMS-PENDING-04",
            status="PASS",
            finding_category="COMPLIANT",
            explanation="No received goods are awaiting QMS inspection.",
        )

    if total_rejected > ZERO:
        _add(
            "RULE-QTY-QMS-REJECTED-05",
            status="FAIL",
            finding_category="SUPPLIER_NON_COMPLIANCE",
            exposure=exp.quality_rejection_hold if exp.quality_rejection_hold > ZERO else exp.rejected_goods_value,
            explanation=(
                f"QMS formally rejected {total_rejected} units (value {exp.rejected_goods_value} {exp.currency}; "
                f"invoice rejection hold={exp.quality_rejection_hold})."
            ),
            refs=[r for l in qty_out.lines if l.rejected_qty > ZERO for r in l.evidence_refs],
        )
    else:
        _add(
            "RULE-QTY-QMS-REJECTED-05",
            status="PASS",
            finding_category="COMPLIANT",
            explanation="No QMS quality rejections recorded on active inspection lots.",
        )

    # ── PRICE RULES ───────────────────────────────────────────────────────────
    po_contract_drift_lines = [p for p in price_out.lines if p.po_exceeds_contract_tolerance]
    if po_contract_drift_lines:
        _add(
            "RULE-PRICE-PO-CONTRACT-01",
            status="REVIEW_REQUIRED",
            finding_category="FINANCIAL_DISCREPANCY",
            exposure=sum_decimals((abs(p.po_vs_contract_delta or ZERO) for p in po_contract_drift_lines)),
            explanation=(
                f"{len(po_contract_drift_lines)} PO line(s) differ from contract price schedule beyond "
                "configured tolerance. Review for approved contract amendment or PO rate error."
            ),
            refs=[r for p in po_contract_drift_lines for r in p.evidence_refs],
        )
    else:
        _add(
            "RULE-PRICE-PO-CONTRACT-01",
            status="PASS",
            finding_category="COMPLIANT",
            explanation="Resolved PO unit prices align with contract price schedule tolerances.",
        )

    if exp.price_variance_hold > ZERO:
        _add(
            "RULE-PRICE-INV-VAR-02",
            status="FAIL",
            finding_category="FINANCIAL_DISCREPANCY",
            exposure=exp.price_variance_hold,
            explanation=(
                f"Invoice unit prices exceed authoritative contract/PO prices by "
                f"{exp.price_variance_hold} {exp.currency} (max variance {inv_out.max_invoice_price_variance_pct}%)."
            ),
            refs=[r for ie in inv_out.invoice_evaluations for r in ie.evidence_refs],
        )
    else:
        _add(
            "RULE-PRICE-INV-VAR-02",
            status="PASS",
            finding_category="COMPLIANT",
            explanation="Invoiced unit prices do not exceed authoritative unit prices.",
        )

    missing_ctr_price_lines = [
        p for p in price_out.lines if p.contract_price_status != "RESOLVED"
    ]
    if missing_ctr_price_lines:
        _add(
            "RULE-PRICE-MISSING-CONTRACT-03",
            status="REVIEW_REQUIRED" if price_out.has_conflicting_contract_price else "INSUFFICIENT_EVIDENCE",
            finding_category=(
                "DATA_QUALITY_ISSUE" if price_out.has_conflicting_contract_price else "INSUFFICIENT_EVIDENCE"
            ),
            explanation=(
                f"{len(missing_ctr_price_lines)} PO line(s) could not be matched to a unique contract "
                "price schedule entry; explicit PO_PRICE_FALLBACK or conflict hold applied."
            ),
            refs=[r for p in missing_ctr_price_lines for r in p.evidence_refs],
            missing=["Authoritative contract price schedule entry for PO line SKU(s)"],
        )
    else:
        _add(
            "RULE-PRICE-MISSING-CONTRACT-03",
            status="PASS",
            finding_category="COMPLIANT",
            explanation="All PO lines resolved to unique authoritative contract prices.",
        )

    # ── INVOICE RULES ─────────────────────────────────────────────────────────
    if inv_out.duplicate_invoice_count > 0:
        _add(
            "RULE-INV-DUPLICATE-01",
            status="FAIL",
            finding_category="FINANCIAL_DISCREPANCY",
            exposure=exp.duplicate_invoice_exposure,
            explanation=(
                f"{inv_out.duplicate_invoice_count} duplicate supplier invoice(s) detected with "
                f"{exp.duplicate_invoice_exposure} {exp.currency} isolated in duplicate exposure."
            ),
            refs=[r for ie in inv_out.invoice_evaluations if ie.is_duplicate for r in ie.evidence_refs],
        )
    else:
        _add(
            "RULE-INV-DUPLICATE-01",
            status="PASS",
            finding_category="COMPLIANT",
            explanation="No duplicate supplier invoices detected.",
        )

    if validation.blocks_payable_currency_mismatch:
        _add(
            "RULE-INV-FX-MISMATCH-02",
            status="REVIEW_REQUIRED",
            finding_category="FINANCIAL_DISCREPANCY",
            exposure=exp.other_unresolved_exposure,
            explanation=(
                "Currency mismatch or invalid currency detected relative to governing contract/PO currency. "
                "Payable release blocked; no unverified FX conversion performed."
            ),
            refs=[r for c in all_unresolved if c.category == "CURRENCY" for r in c.evidence_refs],
        )
    else:
        _add(
            "RULE-INV-FX-MISMATCH-02",
            status="PASS",
            finding_category="COMPLIANT",
            explanation="All evaluated records share a valid, consistent ISO-4217 currency.",
        )

    if inv_out.has_unresolved_allocation:
        _add(
            "RULE-INV-ALLOCATION-03",
            status="REVIEW_REQUIRED",
            finding_category="DATA_QUALITY_ISSUE",
            exposure=exp.other_unresolved_exposure,
            explanation="One or more invoice lines or header-only invoices could not be unambiguously mapped to PO lines.",
            refs=[r for c in all_unresolved if c.code in ("COND-UNRESOLVED-INVOICE-ALLOCATION", "COND-UNRESOLVED-HEADER-INVOICE") for r in c.evidence_refs],
        )
    else:
        _add(
            "RULE-INV-ALLOCATION-03",
            status="PASS",
            finding_category="COMPLIANT",
            explanation="All evaluated invoice lines resolved unambiguously to PO lines.",
        )

    if inv_out.has_credit_debit_mismatch:
        _add(
            "RULE-INV-MEMO-MISMATCH-04",
            status="WARNING",
            finding_category="DATA_QUALITY_ISSUE",
            explanation="Credit note or debit note lacks valid parent invoice alignment or exceeds parent invoice value.",
            refs=[r for c in all_unresolved if "CREDIT" in c.code or "DEBIT" in c.code for r in c.evidence_refs],
        )
    else:
        _add(
            "RULE-INV-MEMO-MISMATCH-04",
            status="PASS",
            finding_category="COMPLIANT",
            explanation="Credit and debit note adjustments are consistent with parent invoices.",
        )

    # ── PAYMENT RULES ─────────────────────────────────────────────────────────
    if pay_out.summary.unallocated_payment_amount > ZERO:
        _add(
            "RULE-PAY-UNALLOCATED-01",
            status="REVIEW_REQUIRED",
            finding_category="INSUFFICIENT_EVIDENCE",
            exposure=pay_out.summary.unallocated_payment_amount,
            explanation=(
                f"Unallocated supplier payments totaling {pay_out.summary.unallocated_payment_amount} "
                f"{exp.currency} have no invoice_id and were not subtracted from invoice payables."
            ),
            refs=[r for c in pay_out.unresolved_conditions if c.code == "COND-UNALLOCATED-PAYMENT" for r in c.evidence_refs],
        )
    else:
        _add(
            "RULE-PAY-UNALLOCATED-01",
            status="PASS",
            finding_category="COMPLIANT",
            explanation="No unallocated supplier payment references pending review.",
        )

    if pay_out.summary.duplicate_payment_amount > ZERO:
        _add(
            "RULE-PAY-DUPLICATE-02",
            status="FAIL",
            finding_category="FINANCIAL_DISCREPANCY",
            exposure=pay_out.summary.duplicate_payment_amount,
            explanation=(
                f"Duplicate payment references totaling {pay_out.summary.duplicate_payment_amount} "
                f"{exp.currency} were detected and excluded from double subtraction."
            ),
            refs=[r for c in pay_out.unresolved_conditions if c.code == "COND-DUPLICATE-PAYMENT-REF" for r in c.evidence_refs],
        )
    else:
        _add(
            "RULE-PAY-DUPLICATE-02",
            status="PASS",
            finding_category="COMPLIANT",
            explanation="No duplicate payment references detected.",
        )

    if exp.potential_recovery_amount > ZERO:
        _add(
            "RULE-PAY-OVERPAID-03",
            status="FAIL",
            finding_category="FINANCIAL_DISCREPANCY",
            exposure=exp.potential_recovery_amount,
            explanation=(
                f"Confirmed PAID amount ({exp.previously_paid_amount}) exceeds evidence-supported payable "
                f"({exp.supported_payable}) by {exp.potential_recovery_amount} {exp.currency}; potential recovery identified."
            ),
        )
    else:
        _add(
            "RULE-PAY-OVERPAID-03",
            status="PASS",
            finding_category="COMPLIANT",
            explanation="Confirmed payments do not exceed contractually supported payable.",
        )

    # ── EVIDENCE RULES ────────────────────────────────────────────────────────
    if validation.blocks_payable_contract_missing:
        _add(
            "RULE-EVID-MISSING-CONTRACT-01",
            status="INSUFFICIENT_EVIDENCE",
            finding_category="INSUFFICIENT_EVIDENCE",
            exposure=exp.other_unresolved_exposure,
            explanation="No governing contract linked to PO/invoice. Payable release blocked pending contract association.",
            missing=["Governing Contract linked to PurchaseOrder / SupplierInvoice"],
        )
    else:
        _add(
            "RULE-EVID-MISSING-CONTRACT-01",
            status="PASS",
            finding_category="COMPLIANT",
            explanation="Governing contract is linked and verified.",
        )

    if evidence.purchase_order is not None and qty_out.total_posted_grns == 0:
        _add(
            "RULE-EVID-MISSING-GRN-02",
            status="INSUFFICIENT_EVIDENCE",
            finding_category="INSUFFICIENT_EVIDENCE",
            exposure=exp.undelivered_quantity_hold,
            explanation="No posted goods receipts exist for this PO yet (not classified as confirmed breach).",
            missing=["Posted GoodsReceipt (GRN) from ERP/WMS"],
        )
    else:
        _add(
            "RULE-EVID-MISSING-GRN-02",
            status="PASS",
            finding_category="COMPLIANT",
            explanation="Posted goods receipt evidence is present.",
        )

    if validation.has_unverified_ai_correlations:
        _add(
            "RULE-EVID-UNVERIFIED-AI-LINK-03",
            status="REVIEW_REQUIRED",
            finding_category="INSUFFICIENT_EVIDENCE",
            explanation=(
                "Unverified AI_PROPOSED correlation link(s) detected and excluded from authoritative "
                "financial calculations pending human verification (`case:verify_evidence`)."
            ),
            refs=[r for c in validation.unresolved_conditions if c.code == "COND-UNVERIFIED-AI-CORRELATION" for r in c.evidence_refs],
        )
    else:
        _add(
            "RULE-EVID-UNVERIFIED-AI-LINK-03",
            status="PASS",
            finding_category="COMPLIANT",
            explanation="No unverified AI-proposed correlation links pending.",
        )

    if validation.has_contradictory_evidence:
        _add(
            "RULE-EVID-CONTRADICTORY-04",
            status="WARNING",
            finding_category="FINANCIAL_DISCREPANCY",
            explanation="Contradictory supplier communication or disputed correlation link exists.",
            refs=[r for c in validation.unresolved_conditions if "CONTRADICTORY" in c.code for r in c.evidence_refs],
        )
    else:
        _add(
            "RULE-EVID-CONTRADICTORY-04",
            status="PASS",
            finding_category="COMPLIANT",
            explanation="No contradictory supplier communications or disputed correlation links detected.",
        )

    if validation.has_open_quarantine_dependencies:
        _add(
            "RULE-EVID-QUARANTINED-SRC-05",
            status="INSUFFICIENT_EVIDENCE",
            finding_category="INTEGRATION_FAILURE",
            explanation=(
                "Open quarantined source records reference this PO or supplier. Resolve and replay "
                "integration quarantine before treating missing data as supplier non-compliance."
            ),
            refs=[r for c in validation.unresolved_conditions if c.code.startswith("COND-QUARANTINE-") for r in c.evidence_refs],
            missing=["Resolution and replay of open quarantined source records"],
        )
    else:
        _add(
            "RULE-EVID-QUARANTINED-SRC-05",
            status="PASS",
            finding_category="COMPLIANT",
            explanation="No open quarantined source records blocking this evaluation.",
        )

    return results
