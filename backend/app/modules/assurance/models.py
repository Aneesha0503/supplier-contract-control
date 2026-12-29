"""Internal Typed DTOs & Provenance Models for Task 2C.3 Financial Assurance Engine.

All monetary and quantity fields use Python `Decimal` exclusively (NEVER `float`) and serialize
deterministically as fixed-precision decimal strings in API/DB snapshots.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

RULE_ENGINE_VERSION: str = "2c3.v1"
ZERO = Decimal("0.0000")
PCT_ZERO = Decimal("0.00")


def _d(val: Optional[Decimal]) -> Optional[str]:
    return str(val) if val is not None else None


@dataclass(frozen=True)
class EvidenceRef:
    entity_type: str
    entity_id: Optional[str]
    reference_code: str
    source_system_id: Optional[str] = None
    external_record_id: Optional[str] = None
    evidence_state: str = "VERIFIED"  # VERIFIED | UNVERIFIED | MISSING | CONTRADICTORY | UNRESOLVED_MAPPING | INVALID
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "entityType": self.entity_type,
            "entityId": self.entity_id,
            "referenceCode": self.reference_code,
            "sourceSystemId": self.source_system_id,
            "externalRecordId": self.external_record_id,
            "evidenceState": self.evidence_state,
            "note": self.note,
        }


@dataclass(frozen=True)
class CalculationTraceEntry:
    step_id: str
    formula_id: str
    rule_version: str
    inputs: dict[str, Any]
    source_refs: list[dict[str, Any]]
    decimal_precision: str
    rounding_mode: str
    output_amount: Decimal
    currency: str
    timestamp: str
    evaluation_id: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "stepId": self.step_id,
            "formulaId": self.formula_id,
            "ruleVersion": self.rule_version,
            "inputs": self.inputs,
            "sourceRefs": self.source_refs,
            "decimalPrecision": self.decimal_precision,
            "roundingMode": self.rounding_mode,
            "outputAmount": str(self.output_amount),
            "currency": self.currency,
            "timestamp": self.timestamp,
            "evaluationId": self.evaluation_id,
        }


@dataclass(frozen=True)
class UnresolvedCondition:
    code: str
    category: str  # EVIDENCE | CURRENCY | CONTRACT | QUALITY | ALLOCATION | IDENTITY | PAYMENT | CORRELATION
    severity: str  # INFO | LOW | MEDIUM | HIGH | CRITICAL
    classification: str  # INSUFFICIENT_EVIDENCE | DATA_QUALITY_ISSUE | INTEGRATION_FAILURE | OPERATIONAL_DELAY | FINANCIAL_DISCREPANCY
    message: str
    blocks_payable: bool = False
    evidence_refs: list[EvidenceRef] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "category": self.category,
            "severity": self.severity,
            "classification": self.classification,
            "message": self.message,
            "blocksPayable": self.blocks_payable,
            "evidenceRefs": [r.to_dict() for r in self.evidence_refs],
        }


@dataclass
class LineQuantityReconciliation:
    po_line_id: UUID
    line_number: int
    material_sku: str
    uom: str
    ordered_qty: Decimal
    received_qty: Decimal
    # Disjoint partition of ordered_qty: accepted + rejected + quality_pending + undelivered == ordered_qty
    accepted_qty: Decimal
    rejected_qty: Decimal
    quality_pending_qty: Decimal
    undelivered_qty: Decimal
    # Tracked separately from ordered partition (never double-counted into ordered partition)
    over_delivered_qty: Decimal
    # Verbatim QMS-verified quantities across active (non-superseded) inspection lots
    total_qms_accepted_qty: Decimal
    total_qms_rejected_qty: Decimal
    posted_grn_count: int
    inspected_grn_count: int
    superseded_inspection_count: int
    ambiguous_inspection_lineage: bool = False
    uom_mismatch_detected: bool = False
    evidence_refs: list[EvidenceRef] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "poLineId": str(self.po_line_id),
            "lineNumber": self.line_number,
            "materialSku": self.material_sku,
            "uom": self.uom,
            "orderedQty": str(self.ordered_qty),
            "receivedQty": str(self.received_qty),
            "acceptedQty": str(self.accepted_qty),
            "rejectedQty": str(self.rejected_qty),
            "qualityPendingQty": str(self.quality_pending_qty),
            "undeliveredQty": str(self.undelivered_qty),
            "overDeliveredQty": str(self.over_delivered_qty),
            "totalQmsAcceptedQty": str(self.total_qms_accepted_qty),
            "totalQmsRejectedQty": str(self.total_qms_rejected_qty),
            "postedGrnCount": self.posted_grn_count,
            "inspectedGrnCount": self.inspected_grn_count,
            "supersededInspectionCount": self.superseded_inspection_count,
            "ambiguousInspectionLineage": self.ambiguous_inspection_lineage,
            "uomMismatchDetected": self.uom_mismatch_detected,
            "evidenceRefs": [r.to_dict() for r in self.evidence_refs],
        }


@dataclass
class LinePriceReconciliation:
    po_line_id: UUID
    line_number: int
    material_sku: str
    currency: str
    contract_unit_price: Optional[Decimal]
    po_unit_price: Decimal
    authoritative_unit_price: Decimal
    price_basis: str  # CONTRACT_SCHEDULE | PO_PRICE_FALLBACK | CONFLICTING_CONTRACT_PRICE
    contract_price_status: str  # RESOLVED | UNRESOLVED_FALLBACK_TO_PO | CONFLICTING
    po_vs_contract_delta: Optional[Decimal]
    po_vs_contract_variance_pct: Optional[Decimal]
    allowed_variance_pct: Decimal
    po_exceeds_contract_tolerance: bool = False
    evidence_refs: list[EvidenceRef] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "poLineId": str(self.po_line_id),
            "lineNumber": self.line_number,
            "materialSku": self.material_sku,
            "currency": self.currency,
            "contractUnitPrice": _d(self.contract_unit_price),
            "poUnitPrice": str(self.po_unit_price),
            "authoritativeUnitPrice": str(self.authoritative_unit_price),
            "priceBasis": self.price_basis,
            "contractPriceStatus": self.contract_price_status,
            "poVsContractDelta": _d(self.po_vs_contract_delta),
            "poVsContractVariancePct": _d(self.po_vs_contract_variance_pct),
            "allowedVariancePct": str(self.allowed_variance_pct),
            "poExceedsContractTolerance": self.po_exceeds_contract_tolerance,
            "evidenceRefs": [r.to_dict() for r in self.evidence_refs],
        }


@dataclass
class InvoiceLineEvaluation:
    invoice_line_id: Optional[UUID]
    invoice_id: UUID
    line_number: int
    charge_type: str
    material_sku: Optional[str]
    po_line_id: Optional[UUID]
    billed_qty: Decimal
    billed_unit_price: Decimal
    authoritative_unit_price: Optional[Decimal]
    unit_price_variance: Decimal
    price_variance_pct: Decimal
    signed_line_subtotal: Decimal
    signed_tax_amount: Decimal
    signed_line_total: Decimal
    supported_payable: Decimal
    price_variance_hold: Decimal
    quality_pending_hold: Decimal
    quality_rejection_hold: Decimal
    undelivered_hold: Decimal
    over_delivery_hold: Decimal
    excess_quantity_exposure: Decimal
    other_unresolved_exposure: Decimal
    allocation_status: str  # MATCHED_PO_LINE | HEADER_ALLOCATED | UNRESOLVED_ALLOCATION | NON_GOODS_CHARGE
    evidence_refs: list[EvidenceRef] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "invoiceLineId": str(self.invoice_line_id) if self.invoice_line_id else None,
            "invoiceId": str(self.invoice_id),
            "lineNumber": self.line_number,
            "chargeType": self.charge_type,
            "materialSku": self.material_sku,
            "poLineId": str(self.po_line_id) if self.po_line_id else None,
            "billedQty": str(self.billed_qty),
            "billedUnitPrice": str(self.billed_unit_price),
            "authoritativeUnitPrice": _d(self.authoritative_unit_price),
            "unitPriceVariance": str(self.unit_price_variance),
            "priceVariancePct": str(self.price_variance_pct),
            "signedLineSubtotal": str(self.signed_line_subtotal),
            "signedTaxAmount": str(self.signed_tax_amount),
            "signedLineTotal": str(self.signed_line_total),
            "supportedPayable": str(self.supported_payable),
            "priceVarianceHold": str(self.price_variance_hold),
            "qualityPendingHold": str(self.quality_pending_hold),
            "qualityRejectionHold": str(self.quality_rejection_hold),
            "undeliveredHold": str(self.undelivered_hold),
            "overDeliveryHold": str(self.over_delivery_hold),
            "excessQuantityExposure": str(self.excess_quantity_exposure),
            "otherUnresolvedExposure": str(self.other_unresolved_exposure),
            "allocationStatus": self.allocation_status,
            "evidenceRefs": [r.to_dict() for r in self.evidence_refs],
        }


@dataclass
class InvoiceEvaluation:
    invoice_id: UUID
    invoice_number: str
    document_type: str  # INVOICE | CREDIT_NOTE | DEBIT_NOTE
    currency: str
    source_currency: str
    source_invoice_status: str
    related_invoice_id: Optional[UUID]
    is_duplicate: bool
    duplicate_of_invoice_id: Optional[UUID]
    currency_mismatch: bool
    signed_subtotal_amount: Decimal
    signed_tax_amount: Decimal
    rounding_adjustment_amount: Decimal
    signed_total_amount: Decimal
    supported_payable: Decimal
    recommended_hold: Decimal
    price_variance_hold: Decimal
    quality_pending_hold: Decimal
    quality_rejection_hold: Decimal
    undelivered_hold: Decimal
    over_delivery_hold: Decimal
    excess_quantity_exposure: Decimal
    duplicate_invoice_exposure: Decimal
    other_unresolved_exposure: Decimal
    line_evaluations: list[InvoiceLineEvaluation] = field(default_factory=list)
    evidence_refs: list[EvidenceRef] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "invoiceId": str(self.invoice_id),
            "invoiceNumber": self.invoice_number,
            "documentType": self.document_type,
            "currency": self.currency,
            "sourceCurrency": self.source_currency,
            "sourceInvoiceStatus": self.source_invoice_status,
            "relatedInvoiceId": str(self.related_invoice_id) if self.related_invoice_id else None,
            "isDuplicate": self.is_duplicate,
            "duplicateOfInvoiceId": (
                str(self.duplicate_of_invoice_id) if self.duplicate_of_invoice_id else None
            ),
            "currencyMismatch": self.currency_mismatch,
            "signedSubtotalAmount": str(self.signed_subtotal_amount),
            "signedTaxAmount": str(self.signed_tax_amount),
            "roundingAdjustmentAmount": str(self.rounding_adjustment_amount),
            "signedTotalAmount": str(self.signed_total_amount),
            "supportedPayable": str(self.supported_payable),
            "recommendedHold": str(self.recommended_hold),
            "priceVarianceHold": str(self.price_variance_hold),
            "qualityPendingHold": str(self.quality_pending_hold),
            "qualityRejectionHold": str(self.quality_rejection_hold),
            "undeliveredHold": str(self.undelivered_hold),
            "overDeliveryHold": str(self.over_delivery_hold),
            "excessQuantityExposure": str(self.excess_quantity_exposure),
            "duplicateInvoiceExposure": str(self.duplicate_invoice_exposure),
            "otherUnresolvedExposure": str(self.other_unresolved_exposure),
            "lineEvaluations": [le.to_dict() for le in self.line_evaluations],
            "evidenceRefs": [r.to_dict() for r in self.evidence_refs],
        }


@dataclass
class PaymentReconciliationSummary:
    currency: str
    confirmed_paid_amount: Decimal = ZERO
    pending_payment_amount: Decimal = ZERO
    reversed_or_cancelled_amount: Decimal = ZERO
    duplicate_payment_amount: Decimal = ZERO
    unallocated_payment_amount: Decimal = ZERO
    remaining_payable: Decimal = ZERO
    potential_recovery_amount: Decimal = ZERO
    duplicate_payment_ids: list[str] = field(default_factory=list)
    unallocated_payment_ids: list[str] = field(default_factory=list)
    payments: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "currency": self.currency,
            "confirmedPaidAmount": str(self.confirmed_paid_amount),
            "pendingPaymentAmount": str(self.pending_payment_amount),
            "reversedOrCancelledAmount": str(self.reversed_or_cancelled_amount),
            "duplicatePaymentAmount": str(self.duplicate_payment_amount),
            "unallocatedPaymentAmount": str(self.unallocated_payment_amount),
            "remainingPayable": str(self.remaining_payable),
            "potentialRecoveryAmount": str(self.potential_recovery_amount),
            "duplicatePaymentIds": self.duplicate_payment_ids,
            "unallocatedPaymentIds": self.unallocated_payment_ids,
            "payments": self.payments,
        }


@dataclass
class FinancialExposureBreakdown:
    """Strictly disjoint financial exposure categories (zero double counting)."""

    currency: str
    po_ordered_value: Decimal = ZERO
    accepted_goods_value: Decimal = ZERO
    rejected_goods_value: Decimal = ZERO
    quality_pending_value: Decimal = ZERO
    undelivered_goods_value: Decimal = ZERO
    over_delivered_goods_value: Decimal = ZERO

    gross_invoiced_base_amount: Decimal = ZERO
    credit_note_adjustments: Decimal = ZERO  # Signed negative
    debit_note_adjustments: Decimal = ZERO   # Signed positive
    net_invoiced_base_amount: Decimal = ZERO
    invoiced_tax_amount: Decimal = ZERO
    net_invoiced_total_with_tax: Decimal = ZERO

    # Disjoint partition of net_invoiced_base_amount (for positive billed exposure):
    # supported_payable + total_recommended_hold == billed_base_evaluated
    supported_payable: Decimal = ZERO
    price_variance_hold: Decimal = ZERO
    quality_rejection_hold: Decimal = ZERO
    quality_pending_hold: Decimal = ZERO
    undelivered_quantity_hold: Decimal = ZERO
    over_delivery_hold: Decimal = ZERO
    excess_quantity_exposure: Decimal = ZERO
    duplicate_invoice_exposure: Decimal = ZERO
    other_unresolved_exposure: Decimal = ZERO
    total_recommended_hold: Decimal = ZERO

    previously_paid_amount: Decimal = ZERO
    remaining_payable: Decimal = ZERO
    potential_recovery_amount: Decimal = ZERO

    def to_dict(self) -> dict[str, Any]:
        return {
            "currency": self.currency,
            "poOrderedValue": str(self.po_ordered_value),
            "acceptedGoodsValue": str(self.accepted_goods_value),
            "rejectedGoodsValue": str(self.rejected_goods_value),
            "qualityPendingValue": str(self.quality_pending_value),
            "undeliveredGoodsValue": str(self.undelivered_goods_value),
            "overDeliveredGoodsValue": str(self.over_delivered_goods_value),
            "grossInvoicedBaseAmount": str(self.gross_invoiced_base_amount),
            "creditNoteAdjustments": str(self.credit_note_adjustments),
            "debitNoteAdjustments": str(self.debit_note_adjustments),
            "netInvoicedBaseAmount": str(self.net_invoiced_base_amount),
            "invoicedTaxAmount": str(self.invoiced_tax_amount),
            "netInvoicedTotalWithTax": str(self.net_invoiced_total_with_tax),
            "supportedPayable": str(self.supported_payable),
            "priceVarianceHold": str(self.price_variance_hold),
            "qualityRejectionHold": str(self.quality_rejection_hold),
            "qualityPendingHold": str(self.quality_pending_hold),
            "undeliveredQuantityHold": str(self.undelivered_quantity_hold),
            "overDeliveryHold": str(self.over_delivery_hold),
            "excessQuantityExposure": str(self.excess_quantity_exposure),
            "duplicateInvoiceExposure": str(self.duplicate_invoice_exposure),
            "otherUnresolvedExposure": str(self.other_unresolved_exposure),
            "totalRecommendedHold": str(self.total_recommended_hold),
            "previouslyPaidAmount": str(self.previously_paid_amount),
            "remainingPayable": str(self.remaining_payable),
            "potentialRecoveryAmount": str(self.potential_recovery_amount),
        }


@dataclass(frozen=True)
class RuleEvaluationResult:
    rule_id: str
    rule_name: str
    rule_family: str
    rule_version: str
    severity: str  # INFO | LOW | MEDIUM | HIGH | CRITICAL
    status: str  # PASS | FAIL | WARNING | REVIEW_REQUIRED | INSUFFICIENT_EVIDENCE
    finding_category: str  # COMPLIANT | SUPPLIER_NON_COMPLIANCE | FINANCIAL_DISCREPANCY | OPERATIONAL_DELAY | DATA_QUALITY_ISSUE | INTEGRATION_FAILURE | INSUFFICIENT_EVIDENCE
    calculated_exposure: Decimal
    explanation: str
    evidence_refs: list[EvidenceRef] = field(default_factory=list)
    missing_evidence: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ruleId": self.rule_id,
            "ruleName": self.rule_name,
            "ruleFamily": self.rule_family,
            "ruleVersion": self.rule_version,
            "severity": self.severity,
            "status": self.status,
            "findingCategory": self.finding_category,
            "calculatedExposure": str(self.calculated_exposure),
            "explanation": self.explanation,
            "evidenceRefs": [r.to_dict() for r in self.evidence_refs],
            "missingEvidence": self.missing_evidence,
        }


@dataclass
class AssuranceEvaluationResult:
    evaluation_id: UUID
    run_code: str
    organization_id: UUID
    supplier_id: UUID
    contract_id: Optional[UUID]
    purchase_order_id: Optional[UUID]
    invoice_id: Optional[UUID]
    evaluation_scope: str
    rule_version: str
    evidence_fingerprint: str
    overall_outcome: str  # COMPLIANT | POTENTIAL_DISCREPANCY | REVIEW_REQUIRED | INSUFFICIENT_EVIDENCE
    evidence_completeness_pct: Decimal
    currency: str
    summary: str
    executed_at: datetime
    contract_version_id: Optional[UUID] = None
    temporal_authority: Optional[dict[str, Any]] = None
    reused_existing_run: bool = False
    line_quantities: list[LineQuantityReconciliation] = field(default_factory=list)
    line_prices: list[LinePriceReconciliation] = field(default_factory=list)
    invoice_evaluations: list[InvoiceEvaluation] = field(default_factory=list)
    payment_reconciliation: Optional[PaymentReconciliationSummary] = None
    exposure: Optional[FinancialExposureBreakdown] = None
    rule_results: list[RuleEvaluationResult] = field(default_factory=list)
    unresolved_conditions: list[UnresolvedCondition] = field(default_factory=list)
    calculation_trace: list[CalculationTraceEntry] = field(default_factory=list)
    evidence_provenance: list[EvidenceRef] = field(default_factory=list)

    def to_snapshot_dict(self) -> dict[str, Any]:
        """Full structured JSON snapshot stored on `assurance_runs.result_payload`."""
        return {
            "evaluationId": str(self.evaluation_id),
            "runCode": self.run_code,
            "organizationId": str(self.organization_id),
            "supplierId": str(self.supplier_id),
            "contractId": str(self.contract_id) if self.contract_id else None,
            "contractVersionId": str(self.contract_version_id) if self.contract_version_id else None,
            "temporalAuthority": self.temporal_authority,
            "purchaseOrderId": str(self.purchase_order_id) if self.purchase_order_id else None,
            "invoiceId": str(self.invoice_id) if self.invoice_id else None,
            "evaluationScope": self.evaluation_scope,
            "ruleVersion": self.rule_version,
            "evidenceFingerprint": self.evidence_fingerprint,
            "overallOutcome": self.overall_outcome,
            "evidenceCompletenessPct": str(self.evidence_completeness_pct),
            "currency": self.currency,
            "summary": self.summary,
            "executedAt": self.executed_at.isoformat(),
            "reusedExistingRun": self.reused_existing_run,
            "lineQuantities": [lq.to_dict() for lq in self.line_quantities],
            "linePrices": [lp.to_dict() for lp in self.line_prices],
            "invoiceEvaluations": [ie.to_dict() for ie in self.invoice_evaluations],
            "paymentReconciliation": (
                self.payment_reconciliation.to_dict() if self.payment_reconciliation else None
            ),
            "exposure": self.exposure.to_dict() if self.exposure else None,
            "ruleResults": [rr.to_dict() for rr in self.rule_results],
            "unresolvedConditions": [uc.to_dict() for uc in self.unresolved_conditions],
            "calculationTrace": [ct.to_dict() for ct in self.calculation_trace],
            "evidenceProvenance": [ep.to_dict() for ep in self.evidence_provenance],
        }
