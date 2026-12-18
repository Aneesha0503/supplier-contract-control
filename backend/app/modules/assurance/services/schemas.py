"""Typed Pydantic Request Schemas & Internal DTOs for Task 2D.2b Services Assurance Engine.

All monetary and quantity fields use Python `Decimal` exclusively (NEVER `float`) and serialize
deterministically as fixed-precision decimal strings in API/DB snapshots.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

from pydantic import Field

from app.core.schemas import ApiModel
from app.modules.assurance.models import (
    PCT_ZERO,
    ZERO,
    CalculationTraceEntry,
    EvidenceRef,
    PaymentReconciliationSummary,
    RuleEvaluationResult,
    UnresolvedCondition,
)

SERVICE_RULE_ENGINE_VERSION: str = "2d2b.v1"
SUPPORTED_SERVICE_RULE_VERSIONS: tuple[str, ...] = (SERVICE_RULE_ENGINE_VERSION,)


def _d(val: Optional[Decimal]) -> Optional[str]:
    return str(val) if val is not None else None


def _dt(val: Optional[datetime]) -> Optional[str]:
    return val.isoformat() if val is not None else None


def _date(val: Optional[date]) -> Optional[str]:
    return val.isoformat() if val is not None else None


class EvaluateServiceAssuranceRequest(ApiModel):
    rule_version: str = Field(default=SERVICE_RULE_ENGINE_VERSION, min_length=2, max_length=32)
    force_new_run: bool = False


@dataclass(frozen=True)
class ServiceEvidenceItem:
    """Enriched provenance item with canonical reference, source system, timestamp & correlation."""

    entity_type: str
    entity_id: Optional[str]
    reference_code: str
    evidence_state: str  # VERIFIED | UNVERIFIED | MISSING | CONTRADICTORY | UNRESOLVED_MAPPING | INVALID
    source_system_id: Optional[str] = None
    external_record_id: Optional[str] = None
    evidence_timestamp: Optional[str] = None
    correlation_ref: Optional[str] = None
    note: str = ""

    def to_evidence_ref(self) -> EvidenceRef:
        return EvidenceRef(
            entity_type=self.entity_type,
            entity_id=self.entity_id,
            reference_code=self.reference_code,
            source_system_id=self.source_system_id,
            external_record_id=self.external_record_id,
            evidence_state=self.evidence_state,
            note=self.note,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "entityType": self.entity_type,
            "entityId": self.entity_id,
            "referenceCode": self.reference_code,
            "evidenceState": self.evidence_state,
            "sourceSystemId": self.source_system_id,
            "externalRecordId": self.external_record_id,
            "evidenceTimestamp": self.evidence_timestamp,
            "correlationRef": self.correlation_ref,
            "note": self.note,
        }


@dataclass
class ServiceLineAcceptance:
    service_entry_sheet_id: UUID
    service_entry_line_id: UUID
    ses_number: str
    line_number: int
    service_code: str
    role_or_skill_tier: Optional[str]
    uom: str
    source_uom: str
    submitted_qty: Decimal
    accepted_qty: Decimal
    rejected_qty: Decimal
    pending_qty: Decimal
    source_unit_rate: Decimal
    normalized_line_amount: Decimal
    currency: str
    purchase_order_line_id: Optional[UUID]
    milestone_id: Optional[UUID]
    rate_card_id: Optional[UUID]
    service_period_start: date
    service_period_end: date
    is_duplicate: bool = False
    duplicate_of_id: Optional[UUID] = None
    evidence_refs: list[EvidenceRef] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "serviceEntrySheetId": str(self.service_entry_sheet_id),
            "serviceEntryLineId": str(self.service_entry_line_id),
            "sesNumber": self.ses_number,
            "lineNumber": self.line_number,
            "serviceCode": self.service_code,
            "roleOrSkillTier": self.role_or_skill_tier,
            "uom": self.uom,
            "sourceUom": self.source_uom,
            "submittedQty": str(self.submitted_qty),
            "acceptedQty": str(self.accepted_qty),
            "rejectedQty": str(self.rejected_qty),
            "pendingQty": str(self.pending_qty),
            "sourceUnitRate": str(self.source_unit_rate),
            "normalizedLineAmount": str(self.normalized_line_amount),
            "currency": self.currency,
            "purchaseOrderLineId": str(self.purchase_order_line_id) if self.purchase_order_line_id else None,
            "milestoneId": str(self.milestone_id) if self.milestone_id else None,
            "rateCardId": str(self.rate_card_id) if self.rate_card_id else None,
            "servicePeriodStart": _date(self.service_period_start),
            "servicePeriodEnd": _date(self.service_period_end),
            "isDuplicate": self.is_duplicate,
            "duplicateOfId": str(self.duplicate_of_id) if self.duplicate_of_id else None,
            "evidenceRefs": [r.to_dict() for r in self.evidence_refs],
        }


@dataclass
class ServiceDeliverySummary:
    """Deterministic delivery & acceptance summary. Fixed-fee/milestone services keep qty fields optional."""

    is_quantity_based: bool
    billing_model: str
    uom: Optional[str] = None
    authorized_qty: Optional[Decimal] = None
    submitted_qty: Decimal = ZERO
    accepted_qty: Decimal = ZERO
    rejected_qty: Decimal = ZERO
    pending_qty: Decimal = ZERO
    remaining_authorized_qty: Optional[Decimal] = None
    excess_submitted_qty: Decimal = ZERO
    completion_pct: Optional[Decimal] = None
    active_ses_count: int = 0
    superseded_ses_count: int = 0
    reversed_ses_count: int = 0
    duplicate_ses_count: int = 0
    duplicate_ses_line_count: int = 0
    milestones_total: int = 0
    milestones_accepted: int = 0
    milestones_pending: int = 0
    milestones_rejected: int = 0
    milestones_without_evidence: int = 0
    timesheet_submitted_hours: Decimal = ZERO
    timesheet_approved_hours: Decimal = ZERO
    timesheet_unapproved_count: int = 0
    timesheet_overtime_hours: Decimal = ZERO
    timesheet_holiday_hours: Decimal = ZERO
    timesheet_mismatch_hours: Decimal = ZERO
    missing_completion_evidence_count: int = 0
    service_period_mismatch_count: int = 0
    commitment_unestablished: bool = False
    # F1: Source-backed fulfillment classification
    fulfillment_status: str = "FULFILLED"  # FULFILLED | WORK_NOT_YET_DUE | WORK_IN_PROGRESS | OVERDUE_WORK | CONTRACTUALLY_MISSED_MILESTONE | EXPIRED_SERVICE_COMMITMENT | MISSING_CONTRACTUAL_DEADLINE
    due_date_used: Optional[date] = None
    overdue_milestone_count: int = 0
    lines: list[ServiceLineAcceptance] = field(default_factory=list)
    milestone_details: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "isQuantityBased": self.is_quantity_based,
            "billingModel": self.billing_model,
            "uom": self.uom,
            "authorizedQty": _d(self.authorized_qty),
            "submittedQty": str(self.submitted_qty),
            "acceptedQty": str(self.accepted_qty),
            "rejectedQty": str(self.rejected_qty),
            "pendingQty": str(self.pending_qty),
            "remainingAuthorizedQty": _d(self.remaining_authorized_qty),
            "excessSubmittedQty": str(self.excess_submitted_qty),
            "completionPct": _d(self.completion_pct),
            "activeSesCount": self.active_ses_count,
            "supersededSesCount": self.superseded_ses_count,
            "reversedSesCount": self.reversed_ses_count,
            "duplicateSesCount": self.duplicate_ses_count,
            "duplicateSesLineCount": self.duplicate_ses_line_count,
            "milestonesTotal": self.milestones_total,
            "milestonesAccepted": self.milestones_accepted,
            "milestonesPending": self.milestones_pending,
            "milestonesRejected": self.milestones_rejected,
            "milestonesWithoutEvidence": self.milestones_without_evidence,
            "timesheetSubmittedHours": str(self.timesheet_submitted_hours),
            "timesheetApprovedHours": str(self.timesheet_approved_hours),
            "timesheetUnapprovedCount": self.timesheet_unapproved_count,
            "timesheetOvertimeHours": str(self.timesheet_overtime_hours),
            "timesheetHolidayHours": str(self.timesheet_holiday_hours),
            "timesheetMismatchHours": str(self.timesheet_mismatch_hours),
            "missingCompletionEvidenceCount": self.missing_completion_evidence_count,
            "servicePeriodMismatchCount": self.service_period_mismatch_count,
            "commitmentUnestablished": self.commitment_unestablished,
            "fulfillmentStatus": self.fulfillment_status,
            "dueDateUsed": _date(self.due_date_used),
            "overdueMilestoneCount": self.overdue_milestone_count,
            "lines": [l.to_dict() for l in self.lines],
            "milestoneDetails": self.milestone_details,
        }


@dataclass
class ServiceRateResolution:
    target_key: str
    service_code: str
    service_date: Optional[date]
    billing_unit: str
    billing_model: str
    plant_id: Optional[UUID]
    currency: str
    resolution_status: str  # RESOLVED_RATE_CARD | RESOLVED_PRICE_SCHEDULE | CONFLICTING | EXPIRED | FUTURE_EFFECTIVE | MISSING | UOM_INCOMPATIBLE | MODEL_MISMATCH
    rate_basis: str  # SERVICE_RATE_CARD | CONTRACT_PRICE_SCHEDULE | UNRESOLVED
    authoritative_rate: Optional[Decimal]
    overtime_multiplier: Decimal = Decimal("1.0000")
    weekend_holiday_multiplier: Decimal = Decimal("1.0000")
    max_tolerance_pct: Decimal = PCT_ZERO
    nte_cap_amount: Optional[Decimal] = None
    matched_rate_card_id: Optional[UUID] = None
    matched_rate_card_code: Optional[str] = None
    uom_conversion_factor: Decimal = Decimal("1.000000")
    po_unit_rate: Optional[Decimal] = None
    po_vs_contract_delta: Optional[Decimal] = None
    source_unit_rate: Optional[Decimal] = None
    source_vs_contract_delta: Optional[Decimal] = None
    blocks_payable: bool = False
    is_tiered: bool = False
    tier_applied: Optional[dict[str, Any]] = None
    location_specific: bool = False
    notes: list[str] = field(default_factory=list)
    evidence_refs: list[EvidenceRef] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "targetKey": self.target_key,
            "serviceCode": self.service_code,
            "serviceDate": _date(self.service_date),
            "billingUnit": self.billing_unit,
            "billingModel": self.billing_model,
            "plantId": str(self.plant_id) if self.plant_id else None,
            "currency": self.currency,
            "resolutionStatus": self.resolution_status,
            "rateBasis": self.rate_basis,
            "authoritativeRate": _d(self.authoritative_rate),
            "overtimeMultiplier": str(self.overtime_multiplier),
            "weekendHolidayMultiplier": str(self.weekend_holiday_multiplier),
            "maxTolerancePct": str(self.max_tolerance_pct),
            "nteCapAmount": _d(self.nte_cap_amount),
            "matchedRateCardId": str(self.matched_rate_card_id) if self.matched_rate_card_id else None,
            "matchedRateCardCode": self.matched_rate_card_code,
            "uomConversionFactor": str(self.uom_conversion_factor),
            "poUnitRate": _d(self.po_unit_rate),
            "poVsContractDelta": _d(self.po_vs_contract_delta),
            "sourceUnitRate": _d(self.source_unit_rate),
            "sourceVsContractDelta": _d(self.source_vs_contract_delta),
            "blocksPayable": self.blocks_payable,
            "isTiered": self.is_tiered,
            "tierApplied": self.tier_applied,
            "locationSpecific": self.location_specific,
            "notes": self.notes,
            "evidenceRefs": [r.to_dict() for r in self.evidence_refs],
        }


@dataclass
class SlaMeasurementResult:
    """Single deterministic SLA evaluation output (response, resolution, or periodic)."""

    incident_ref: Optional[str]
    incident_id: Optional[UUID]
    sla_definition_ref: Optional[str]
    sla_definition_id: Optional[UUID]
    measurement_type: str  # RESPONSE_TIME_HOURS | RESOLUTION_TIME_HOURS | AVAILABILITY_PCT | ...
    time_basis: str  # CALENDAR_HOURS | BUSINESS_HOURS | COUNT | PERCENTAGE
    timezone_used: str
    start_timestamp: Optional[datetime]
    end_timestamp: Optional[datetime]
    elapsed_hours: Optional[Decimal]
    paused_hours: Decimal
    unapproved_paused_hours: Decimal
    net_elapsed_hours: Optional[Decimal]
    measured_value: Optional[Decimal]
    measurement_unit: str
    applicable_threshold: Optional[Decimal]
    comparison_operator: str
    breach_status: str  # MET | BREACHED | EXCUSED | WAIVED | UNRESOLVED
    breach_duration: Decimal
    potential_credit_amount: Decimal
    credit_currency: str
    credit_deduplicated: bool = False
    credit_unresolved: bool = False
    is_reopened: bool = False
    is_overlapping: bool = False
    has_invalid_pause: bool = False
    has_unapproved_exclusion: bool = False
    has_measurement_conflict: bool = False
    source_measurement_value: Optional[Decimal] = None
    # F3: Reopened incident contractual policy & preserved interval history
    reopen_policy_applied: Optional[str] = None  # CONTINUOUS | CUMULATIVE_ACTIVE | MISSING_OR_AMBIGUOUS
    reopen_intervals: list[dict[str, Any]] = field(default_factory=list)
    rule_version: str = SERVICE_RULE_ENGINE_VERSION
    explanation: str = ""
    evidence_refs: list[EvidenceRef] = field(default_factory=list)
    trace_step_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "incidentRef": self.incident_ref,
            "incidentId": str(self.incident_id) if self.incident_id else None,
            "slaDefinitionRef": self.sla_definition_ref,
            "slaDefinitionId": str(self.sla_definition_id) if self.sla_definition_id else None,
            "measurementType": self.measurement_type,
            "timeBasis": self.time_basis,
            "timezoneUsed": self.timezone_used,
            "startTimestamp": _dt(self.start_timestamp),
            "endTimestamp": _dt(self.end_timestamp),
            "elapsedHours": _d(self.elapsed_hours),
            "pausedHours": str(self.paused_hours),
            "unapprovedPausedHours": str(self.unapproved_paused_hours),
            "netElapsedHours": _d(self.net_elapsed_hours),
            "measuredValue": _d(self.measured_value),
            "measurementUnit": self.measurement_unit,
            "applicableThreshold": _d(self.applicable_threshold),
            "comparisonOperator": self.comparison_operator,
            "breachStatus": self.breach_status,
            "breachDuration": str(self.breach_duration),
            "potentialCreditAmount": str(self.potential_credit_amount),
            "creditCurrency": self.credit_currency,
            "creditDeduplicated": self.credit_deduplicated,
            "creditUnresolved": self.credit_unresolved,
            "isReopened": self.is_reopened,
            "isOverlapping": self.is_overlapping,
            "hasInvalidPause": self.has_invalid_pause,
            "hasUnapprovedExclusion": self.has_unapproved_exclusion,
            "hasMeasurementConflict": self.has_measurement_conflict,
            "sourceMeasurementValue": _d(self.source_measurement_value),
            "reopenPolicyApplied": self.reopen_policy_applied,
            "reopenIntervals": self.reopen_intervals,
            "ruleVersion": self.rule_version,
            "explanation": self.explanation,
            "evidenceRefs": [r.to_dict() for r in self.evidence_refs],
            "traceStepIds": self.trace_step_ids,
        }


@dataclass
class MixedInvoiceAllocation:
    """Line-level domain boundary proving Goods + Services + Other == original invoice header."""

    invoice_id: UUID
    invoice_number: str
    invoice_domain: str
    currency: str
    header_signed_subtotal: Decimal
    header_signed_tax: Decimal
    header_rounding_adjustment: Decimal
    header_signed_total: Decimal
    service_lines_subtotal: Decimal
    service_lines_tax: Decimal
    goods_lines_subtotal: Decimal
    goods_lines_tax: Decimal
    other_lines_subtotal: Decimal
    other_lines_tax: Decimal
    reconciliation_delta: Decimal
    is_balanced: bool
    service_share_ratio: Decimal  # Exact ratio in [0, 1] for bounded payment attribution

    def to_dict(self) -> dict[str, Any]:
        return {
            "invoiceId": str(self.invoice_id),
            "invoiceNumber": self.invoice_number,
            "invoiceDomain": self.invoice_domain,
            "currency": self.currency,
            "headerSignedSubtotal": str(self.header_signed_subtotal),
            "headerSignedTax": str(self.header_signed_tax),
            "headerRoundingAdjustment": str(self.header_rounding_adjustment),
            "headerSignedTotal": str(self.header_signed_total),
            "serviceLinesSubtotal": str(self.service_lines_subtotal),
            "serviceLinesTax": str(self.service_lines_tax),
            "goodsLinesSubtotal": str(self.goods_lines_subtotal),
            "goodsLinesTax": str(self.goods_lines_tax),
            "otherLinesSubtotal": str(self.other_lines_subtotal),
            "otherLinesTax": str(self.other_lines_tax),
            "reconciliationDelta": str(self.reconciliation_delta),
            "isBalanced": self.is_balanced,
            "serviceShareRatio": str(self.service_share_ratio),
        }


@dataclass
class ServiceInvoiceLineEvaluation:
    invoice_line_id: Optional[UUID]
    invoice_id: UUID
    line_number: int
    charge_type: str
    service_code: Optional[str]
    service_entry_line_id: Optional[UUID]
    milestone_id: Optional[UUID]
    purchase_order_line_id: Optional[UUID]
    billed_qty: Decimal
    billed_unit_price: Decimal
    authoritative_unit_rate: Optional[Decimal]
    signed_line_subtotal: Decimal
    signed_tax_amount: Decimal
    signed_line_total: Decimal
    supported_amount: Decimal
    price_discrepancy_hold: Decimal
    rejected_service_hold: Decimal
    pending_acceptance_hold: Decimal
    excess_or_unsupported_hold: Decimal
    duplicate_line_exposure: Decimal
    tax_discrepancy: Decimal
    is_duplicate_line: bool = False
    allocation_status: str = "UNRESOLVED"
    evidence_refs: list[EvidenceRef] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "invoiceLineId": str(self.invoice_line_id) if self.invoice_line_id else None,
            "invoiceId": str(self.invoice_id),
            "lineNumber": self.line_number,
            "chargeType": self.charge_type,
            "serviceCode": self.service_code,
            "serviceEntryLineId": str(self.service_entry_line_id) if self.service_entry_line_id else None,
            "milestoneId": str(self.milestone_id) if self.milestone_id else None,
            "purchaseOrderLineId": str(self.purchase_order_line_id) if self.purchase_order_line_id else None,
            "billedQty": str(self.billed_qty),
            "billedUnitPrice": str(self.billed_unit_price),
            "authoritativeUnitRate": _d(self.authoritative_unit_rate),
            "signedLineSubtotal": str(self.signed_line_subtotal),
            "signedTaxAmount": str(self.signed_tax_amount),
            "signedLineTotal": str(self.signed_line_total),
            "supportedAmount": str(self.supported_amount),
            "priceDiscrepancyHold": str(self.price_discrepancy_hold),
            "rejectedServiceHold": str(self.rejected_service_hold),
            "pendingAcceptanceHold": str(self.pending_acceptance_hold),
            "excessOrUnsupportedHold": str(self.excess_or_unsupported_hold),
            "duplicateLineExposure": str(self.duplicate_line_exposure),
            "taxDiscrepancy": str(self.tax_discrepancy),
            "isDuplicateLine": self.is_duplicate_line,
            "allocationStatus": self.allocation_status,
            "evidenceRefs": [r.to_dict() for r in self.evidence_refs],
        }


@dataclass
class ServiceInvoiceEvaluation:
    invoice_id: UUID
    invoice_number: str
    document_type: str
    invoice_domain: str
    currency: str
    source_currency: str
    source_invoice_status: str
    related_invoice_id: Optional[UUID]
    is_duplicate: bool
    duplicate_of_invoice_id: Optional[UUID]
    currency_mismatch: bool
    service_billed_base: Decimal
    service_billed_tax: Decimal
    supported_invoice_amount: Decimal
    recommended_hold: Decimal
    duplicate_invoice_exposure: Decimal
    mixed_allocation: Optional[MixedInvoiceAllocation] = None
    line_evaluations: list[ServiceInvoiceLineEvaluation] = field(default_factory=list)
    evidence_refs: list[EvidenceRef] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "invoiceId": str(self.invoice_id),
            "invoiceNumber": self.invoice_number,
            "documentType": self.document_type,
            "invoiceDomain": self.invoice_domain,
            "currency": self.currency,
            "sourceCurrency": self.source_currency,
            "sourceInvoiceStatus": self.source_invoice_status,
            "relatedInvoiceId": str(self.related_invoice_id) if self.related_invoice_id else None,
            "isDuplicate": self.is_duplicate,
            "duplicateOfInvoiceId": str(self.duplicate_of_invoice_id) if self.duplicate_of_invoice_id else None,
            "currencyMismatch": self.currency_mismatch,
            "serviceBilledBase": str(self.service_billed_base),
            "serviceBilledTax": str(self.service_billed_tax),
            "supportedInvoiceAmount": str(self.supported_invoice_amount),
            "recommendedHold": str(self.recommended_hold),
            "duplicateInvoiceExposure": str(self.duplicate_invoice_exposure),
            "mixedAllocation": self.mixed_allocation.to_dict() if self.mixed_allocation else None,
            "lineEvaluations": [l.to_dict() for l in self.line_evaluations],
            "evidenceRefs": [r.to_dict() for r in self.evidence_refs],
        }


@dataclass
class ServiceExposureBreakdown:
    """All 14 separate mandatory financial categories from Task 2D.2b Section 9 (zero double counting)."""

    currency: str
    # 1. Contractual service value
    contractual_service_value: Decimal = ZERO
    # 2. Authorized service commitment
    authorized_service_commitment: Decimal = ZERO
    # 3. Submitted service value
    submitted_service_value: Decimal = ZERO
    # 4. Accepted service value
    accepted_service_value: Decimal = ZERO
    # 5. Rejected service value
    rejected_service_value: Decimal = ZERO
    # 6. Pending service value
    pending_service_value: Decimal = ZERO
    # 7. Unsupported or excess service value (kept as sum of excess_quantity_hold + unsupported_line_hold for F2 clarity)
    unsupported_or_excess_service_value: Decimal = ZERO
    excess_quantity_hold: Decimal = ZERO
    unsupported_line_hold: Decimal = ZERO
    # 8. Invoice amount (net service-domain base)
    invoice_amount: Decimal = ZERO
    gross_service_invoice_amount: Decimal = ZERO
    credit_note_adjustments: Decimal = ZERO
    debit_note_adjustments: Decimal = ZERO
    service_tax_amount: Decimal = ZERO
    # 9. Supported invoice amount
    supported_invoice_amount: Decimal = ZERO
    # 10. Price discrepancy
    price_discrepancy: Decimal = ZERO
    # Additional explicit disjoint hold components (never double-counted)
    rejected_service_hold: Decimal = ZERO
    pending_acceptance_hold: Decimal = ZERO
    duplicate_invoice_exposure: Decimal = ZERO
    other_unresolved_exposure: Decimal = ZERO
    total_recommended_hold: Decimal = ZERO
    # 11. Potential SLA credit (NEVER auto-deducted as approved credit note!)
    potential_sla_credit: Decimal = ZERO
    # 12. Confirmed payments (verified service settlement only; estimated mixed allocations tracked separately!)
    confirmed_payments: Decimal = ZERO
    estimated_service_payment_amount: Decimal = ZERO
    # 13. Remaining payable exposure
    remaining_payable_exposure: Decimal = ZERO
    estimated_remaining_payable_after_estimates: Decimal = ZERO
    # 14. Potential recovery exposure
    potential_recovery_exposure: Decimal = ZERO

    def to_dict(self) -> dict[str, Any]:
        return {
            "currency": self.currency,
            "contractualServiceValue": str(self.contractual_service_value),
            "authorizedServiceCommitment": str(self.authorized_service_commitment),
            "submittedServiceValue": str(self.submitted_service_value),
            "acceptedServiceValue": str(self.accepted_service_value),
            "rejectedServiceValue": str(self.rejected_service_value),
            "pendingServiceValue": str(self.pending_service_value),
            "unsupportedOrExcessServiceValue": str(self.unsupported_or_excess_service_value),
            "excessQuantityHold": str(self.excess_quantity_hold),
            "unsupportedLineHold": str(self.unsupported_line_hold),
            "invoiceAmount": str(self.invoice_amount),
            "grossServiceInvoiceAmount": str(self.gross_service_invoice_amount),
            "creditNoteAdjustments": str(self.credit_note_adjustments),
            "debitNoteAdjustments": str(self.debit_note_adjustments),
            "serviceTaxAmount": str(self.service_tax_amount),
            "supportedInvoiceAmount": str(self.supported_invoice_amount),
            "priceDiscrepancy": str(self.price_discrepancy),
            "rejectedServiceHold": str(self.rejected_service_hold),
            "pendingAcceptanceHold": str(self.pending_acceptance_hold),
            "duplicateInvoiceExposure": str(self.duplicate_invoice_exposure),
            "otherUnresolvedExposure": str(self.other_unresolved_exposure),
            "totalRecommendedHold": str(self.total_recommended_hold),
            "potentialSlaCredit": str(self.potential_sla_credit),
            "confirmedPayments": str(self.confirmed_payments),
            "estimatedServicePaymentAmount": str(self.estimated_service_payment_amount),
            "remainingPayableExposure": str(self.remaining_payable_exposure),
            "estimatedRemainingPayableAfterEstimates": str(self.estimated_remaining_payable_after_estimates),
            "potentialRecoveryExposure": str(self.potential_recovery_exposure),
        }


@dataclass
class ServiceAssuranceEvaluationResult:
    evaluation_id: UUID
    run_code: str
    organization_id: UUID
    supplier_id: UUID
    contract_id: Optional[UUID]
    purchase_order_id: Optional[UUID]
    work_order_id: Optional[UUID]
    service_entry_sheet_id: Optional[UUID]
    invoice_id: Optional[UUID]
    evaluation_scope: str  # SERVICE_WORK_ORDER | SERVICE_ENTRY_SHEET | SERVICE_INVOICE
    rule_version: str
    evidence_fingerprint: str
    overall_outcome: str  # COMPLIANT | POTENTIAL_DISCREPANCY | REVIEW_REQUIRED | INSUFFICIENT_EVIDENCE
    evidence_completeness_pct: Decimal
    currency: str
    summary: str
    executed_at: datetime
    reused_existing_run: bool = False
    delivery: Optional[ServiceDeliverySummary] = None
    rate_resolutions: list[ServiceRateResolution] = field(default_factory=list)
    invoice_evaluations: list[ServiceInvoiceEvaluation] = field(default_factory=list)
    mixed_invoice_allocations: list[MixedInvoiceAllocation] = field(default_factory=list)
    sla_measurements: list[SlaMeasurementResult] = field(default_factory=list)
    payment_reconciliation: Optional[PaymentReconciliationSummary] = None
    exposure: Optional[ServiceExposureBreakdown] = None
    rule_results: list[RuleEvaluationResult] = field(default_factory=list)
    unresolved_conditions: list[UnresolvedCondition] = field(default_factory=list)
    calculation_trace: list[CalculationTraceEntry] = field(default_factory=list)
    evidence_items: list[ServiceEvidenceItem] = field(default_factory=list)

    def to_snapshot_dict(self) -> dict[str, Any]:
        return {
            "evaluationId": str(self.evaluation_id),
            "runCode": self.run_code,
            "organizationId": str(self.organization_id),
            "supplierId": str(self.supplier_id),
            "contractId": str(self.contract_id) if self.contract_id else None,
            "purchaseOrderId": str(self.purchase_order_id) if self.purchase_order_id else None,
            "workOrderId": str(self.work_order_id) if self.work_order_id else None,
            "serviceEntrySheetId": str(self.service_entry_sheet_id) if self.service_entry_sheet_id else None,
            "invoiceId": str(self.invoice_id) if self.invoice_id else None,
            "evaluationScope": self.evaluation_scope,
            "businessModule": "Services Assurance",
            "ruleVersion": self.rule_version,
            "evidenceFingerprint": self.evidence_fingerprint,
            "overallOutcome": self.overall_outcome,
            "evidenceCompletenessPct": str(self.evidence_completeness_pct),
            "currency": self.currency,
            "summary": self.summary,
            "executedAt": self.executed_at.isoformat(),
            "reusedExistingRun": self.reused_existing_run,
            "delivery": self.delivery.to_dict() if self.delivery else None,
            "rateResolutions": [r.to_dict() for r in self.rate_resolutions],
            "invoiceEvaluations": [ie.to_dict() for ie in self.invoice_evaluations],
            "mixedInvoiceAllocations": [m.to_dict() for m in self.mixed_invoice_allocations],
            "slaMeasurements": [s.to_dict() for s in self.sla_measurements],
            "paymentReconciliation": (
                self.payment_reconciliation.to_dict() if self.payment_reconciliation else None
            ),
            "exposure": self.exposure.to_dict() if self.exposure else None,
            "ruleResults": [rr.to_dict() for rr in self.rule_results],
            "unresolvedConditions": [uc.to_dict() for uc in self.unresolved_conditions],
            "calculationTrace": [ct.to_dict() for ct in self.calculation_trace],
            "evidenceItems": [ei.to_dict() for ei in self.evidence_items],
        }
