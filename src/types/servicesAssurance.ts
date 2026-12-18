/**
 * Task 2D.3.1 — Exact TypeScript Contracts for the Services Assurance FastAPI Backend.
 *
 * Mirrors:
 * - `backend/app/api/v1/services_assurance.py`
 * - `backend/app/modules/assurance/services/schemas.py`
 * - `backend/app/modules/assurance/services/rule_registry.py`
 * - `backend/app/modules/assurance/models.py`
 * - `backend/app/main.py` (error envelope)
 *
 * All monetary, quantity, hour, ratio, and percentage values serialized by the backend
 * from Python `Decimal` are represented strictly as `DecimalString` (`string`) — NEVER
 * converted into IEEE-754 numbers for financial arithmetic.
 */
import type { ApiErrorDetail } from './api'

/** Fixed-precision decimal serialized as string by the Python Decimal backend. */
export type DecimalString = string
export type UuidString = string
export type IsoDateString = string
export type IsoDateTimeString = string

export type ServiceEvaluationScope =
  | 'SERVICE_WORK_ORDER'
  | 'SERVICE_ENTRY_SHEET'
  | 'SERVICE_INVOICE'
  | 'SERVICE_PERIOD'

export type ServiceOverallOutcome =
  | 'COMPLIANT'
  | 'POTENTIAL_DISCREPANCY'
  | 'REVIEW_REQUIRED'
  | 'INSUFFICIENT_EVIDENCE'

export type ServiceEvidenceState =
  | 'VERIFIED'
  | 'UNVERIFIED'
  | 'MISSING'
  | 'CONTRADICTORY'
  | 'UNRESOLVED_MAPPING'
  | 'INVALID'

export type ServiceRuleCategory = 'DELIVERY' | 'RATE' | 'INVOICE' | 'SLA' | 'EVIDENCE'

export type ServiceRuleSeverity = 'INFO' | 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL'

export type ServiceRuleStatus =
  | 'PASS'
  | 'FAIL'
  | 'WARNING'
  | 'REVIEW_REQUIRED'
  | 'INSUFFICIENT_EVIDENCE'

export type ServiceFindingCategory =
  | 'COMPLIANT'
  | 'SUPPLIER_NON_COMPLIANCE'
  | 'FINANCIAL_DISCREPANCY'
  | 'OPERATIONAL_DELAY'
  | 'DATA_QUALITY_ISSUE'
  | 'INTEGRATION_FAILURE'
  | 'INSUFFICIENT_EVIDENCE'

export type ServiceFulfillmentStatus =
  | 'FULFILLED'
  | 'WORK_NOT_YET_DUE'
  | 'WORK_IN_PROGRESS'
  | 'OVERDUE_WORK'
  | 'CONTRACTUALLY_MISSED_MILESTONE'
  | 'EXPIRED_SERVICE_COMMITMENT'
  | 'MISSING_CONTRACTUAL_DEADLINE'

export type ServiceRateResolutionStatus =
  | 'RESOLVED_RATE_CARD'
  | 'RESOLVED_PRICE_SCHEDULE'
  | 'CONFLICTING'
  | 'EXPIRED'
  | 'FUTURE_EFFECTIVE'
  | 'MISSING'
  | 'UOM_INCOMPATIBLE'
  | 'MODEL_MISMATCH'

export type ServiceRateBasis =
  | 'SERVICE_RATE_CARD'
  | 'CONTRACT_PRICE_SCHEDULE'
  | 'UNRESOLVED'

export type SlaBreachStatus = 'MET' | 'BREACHED' | 'EXCUSED' | 'WAIVED' | 'UNRESOLVED'

export type SlaReopenPolicyApplied = 'CONTINUOUS' | 'CUMULATIVE_ACTIVE' | 'MISSING_OR_AMBIGUOUS'

export type PaymentAllocationBasis =
  | 'DIRECT_SERVICE_INVOICE'
  | 'EXPLICIT_LINE_LEVEL'
  | 'PROPORTIONAL_ESTIMATED'
  | 'UNRESOLVED_ALLOCATION'

// ── Requests & Query Params ───────────────────────────────────────────────────

export interface EvaluateServiceAssuranceRequest {
  ruleVersion?: string
  forceNewRun?: boolean
}

export interface ListServiceRulesParams {
  category?: ServiceRuleCategory | 'ALL'
}

export interface ListServiceEvaluationsParams {
  workOrderId?: UuidString
  serviceEntrySheetId?: UuidString
  invoiceId?: UuidString
  evaluationScope?: ServiceEvaluationScope | 'ALL'
  limit?: number
  offset?: number
}

export interface ListServiceFindingsParams {
  status?: ServiceRuleStatus | 'ALL'
}

// ── Pagination & Error Envelopes ──────────────────────────────────────────────

/**
 * Note: Services Assurance uses offset/limit pagination inside `ApiResponse<T>.data`,
 * differing from the legacy `PaginatedResponse<T>` (`page`/`pageSize`) in `src/types/api.ts`.
 */
export interface ServicesAssurancePaginatedResponse<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}

export interface ServicesAssuranceApiErrorBody {
  code: string
  message: string
  status: number
  endpoint: string
  requestId: string
  details?: ApiErrorDetail[] | null
}

/** Exact JSON envelope emitted by `backend/app/main.py` `api_exception_handler` / `validation_exception_handler`. */
export interface ServicesAssuranceApiErrorResponse {
  error: ServicesAssuranceApiErrorBody
  detail: string
  code: string
  endpoint: string
  details?: ApiErrorDetail[] | null
}

export type ServicesAssuranceErrorKind =
  | 'BAD_REQUEST'
  | 'UNAUTHENTICATED'
  | 'FORBIDDEN'
  | 'NOT_FOUND'
  | 'CONFLICT'
  | 'VALIDATION_ERROR'
  | 'NETWORK_ERROR'
  | 'SERVER_ERROR'
  | 'UNKNOWN'

export interface NormalizedServicesAssuranceError {
  kind: ServicesAssuranceErrorKind
  status: number
  code: string
  message: string
  userMessage: string
  endpoint: string
  details?: ApiErrorDetail[]
}

/** Reusable UI state container for React consumers calling the Services Assurance API. */
export type AsyncRequestState<T> =
  | { status: 'idle'; data: null; error: null }
  | { status: 'loading'; data: T | null; error: null }
  | { status: 'success'; data: T; error: null }
  | { status: 'error'; data: T | null; error: NormalizedServicesAssuranceError }

// ── Evidence & Traceability ───────────────────────────────────────────────────

export interface ServiceEvidenceRef {
  entityType: string
  entityId: UuidString | null
  referenceCode: string
  sourceSystemId: UuidString | null
  externalRecordId: string | null
  evidenceState: ServiceEvidenceState
  note: string
}

export interface ServiceEvidenceItem {
  entityType: string
  entityId: UuidString | null
  referenceCode: string
  evidenceState: ServiceEvidenceState
  sourceSystemId: UuidString | null
  externalRecordId: string | null
  evidenceTimestamp: IsoDateTimeString | IsoDateString | null
  correlationRef: UuidString | null
  note: string
}

export interface ServiceCalculationTraceEntry {
  stepId: string
  formulaId: string
  ruleVersion: string
  inputs: Record<string, unknown>
  sourceRefs: ServiceEvidenceRef[]
  decimalPrecision: string
  roundingMode: string
  outputAmount: DecimalString
  currency: string
  timestamp: IsoDateTimeString
  evaluationId: UuidString
}

export interface ServiceUnresolvedCondition {
  code: string
  category: string
  severity: ServiceRuleSeverity
  classification: ServiceFindingCategory
  message: string
  blocksPayable: boolean
  evidenceRefs: ServiceEvidenceRef[]
}

// ── Rules & Findings ──────────────────────────────────────────────────────────

/** Returned by `GET /api/v1/assurance/services/rules`. Includes backend alias keys verbatim. */
export interface ServiceRuleDefinition {
  ruleId: string
  ruleVersion: string
  name: string
  ruleName: string
  category: ServiceRuleCategory
  ruleFamily: ServiceRuleCategory
  description: string
  severity: ServiceRuleSeverity
  defaultSeverity: ServiceRuleSeverity
  evaluationLogic: string
  requiredEvidence: string[]
  applicableRecordTypes: string[]
}

/** Stored inside `ServiceEvaluationResponse.ruleResults` (`RuleEvaluationResult.to_dict()`). */
export interface ServiceRuleEvaluationResult {
  ruleId: string
  ruleName: string
  ruleFamily: ServiceRuleCategory
  ruleVersion: string
  severity: ServiceRuleSeverity
  status: ServiceRuleStatus
  findingCategory: ServiceFindingCategory
  calculatedExposure: DecimalString
  explanation: string
  evidenceRefs: ServiceEvidenceRef[]
  missingEvidence: string[]
}

/**
 * Returned by `GET /api/v1/assurance/services/evaluations/{evaluation_id}/findings`
 * (serialized directly from persisted `AssuranceCheck` rows).
 */
export interface ServiceRuleFinding {
  id: UuidString
  ruleId: string
  ruleVersion: string
  severity: ServiceRuleSeverity
  status: ServiceRuleStatus
  calculatedExposure: DecimalString
  explanation: string
  evidenceRefs: ServiceEvidenceRef[]
  missingEvidence: string[]
}

// ── Delivery & Acceptance ─────────────────────────────────────────────────────

export interface ServiceLineAcceptance {
  serviceEntrySheetId: UuidString
  serviceEntryLineId: UuidString
  sesNumber: string
  lineNumber: number
  serviceCode: string
  roleOrSkillTier: string | null
  uom: string
  sourceUom: string
  submittedQty: DecimalString
  acceptedQty: DecimalString
  rejectedQty: DecimalString
  pendingQty: DecimalString
  sourceUnitRate: DecimalString
  normalizedLineAmount: DecimalString
  currency: string
  purchaseOrderLineId: UuidString | null
  milestoneId: UuidString | null
  rateCardId: UuidString | null
  servicePeriodStart: IsoDateString | null
  servicePeriodEnd: IsoDateString | null
  isDuplicate: boolean
  duplicateOfId: UuidString | null
  evidenceRefs: ServiceEvidenceRef[]
}

export interface ServiceMilestoneDetail {
  milestoneId: UuidString
  milestoneCode: string
  title: string
  plannedAmount: DecimalString
  currency: string
  milestoneStatus: string
  acceptanceStatus: string
  acceptedAt: IsoDateTimeString | null
  hasDeliverableEvidence: boolean
}

export interface ServiceDeliverySummary {
  isQuantityBased: boolean
  billingModel: string
  uom: string | null
  authorizedQty: DecimalString | null
  submittedQty: DecimalString
  acceptedQty: DecimalString
  rejectedQty: DecimalString
  pendingQty: DecimalString
  remainingAuthorizedQty: DecimalString | null
  excessSubmittedQty: DecimalString
  completionPct: DecimalString | null
  activeSesCount: number
  supersededSesCount: number
  reversedSesCount: number
  duplicateSesCount: number
  duplicateSesLineCount: number
  milestonesTotal: number
  milestonesAccepted: number
  milestonesPending: number
  milestonesRejected: number
  milestonesWithoutEvidence: number
  timesheetSubmittedHours: DecimalString
  timesheetApprovedHours: DecimalString
  timesheetUnapprovedCount: number
  timesheetOvertimeHours: DecimalString
  timesheetHolidayHours: DecimalString
  timesheetMismatchHours: DecimalString
  missingCompletionEvidenceCount: number
  servicePeriodMismatchCount: number
  commitmentUnestablished: boolean
  fulfillmentStatus: ServiceFulfillmentStatus
  dueDateUsed: IsoDateString | null
  overdueMilestoneCount: number
  lines: ServiceLineAcceptance[]
  milestoneDetails: ServiceMilestoneDetail[]
}

// ── Rates & Pricing ───────────────────────────────────────────────────────────

export interface ServiceRateResolution {
  targetKey: string
  serviceCode: string
  serviceDate: IsoDateString | null
  billingUnit: string
  billingModel: string
  plantId: UuidString | null
  currency: string
  resolutionStatus: ServiceRateResolutionStatus
  rateBasis: ServiceRateBasis
  authoritativeRate: DecimalString | null
  overtimeMultiplier: DecimalString
  weekendHolidayMultiplier: DecimalString
  maxTolerancePct: DecimalString
  nteCapAmount: DecimalString | null
  matchedRateCardId: UuidString | null
  matchedRateCardCode: string | null
  uomConversionFactor: DecimalString
  poUnitRate: DecimalString | null
  poVsContractDelta: DecimalString | null
  sourceUnitRate: DecimalString | null
  sourceVsContractDelta: DecimalString | null
  blocksPayable: boolean
  isTiered: boolean
  tierApplied: Record<string, unknown> | null
  locationSpecific: boolean
  notes: string[]
  evidenceRefs: ServiceEvidenceRef[]
}

// ── SLA & Credit Eligibility ──────────────────────────────────────────────────

export interface SlaReopenInterval {
  startAt: IsoDateTimeString
  endAt: IsoDateTimeString
  grossHours?: DecimalString
  approvedPausedHours?: DecimalString
}

export interface SlaMeasurementResult {
  incidentRef: string | null
  incidentId: UuidString | null
  slaDefinitionRef: string | null
  slaDefinitionId: UuidString | null
  measurementType: string
  timeBasis: string
  timezoneUsed: string
  startTimestamp: IsoDateTimeString | null
  endTimestamp: IsoDateTimeString | null
  elapsedHours: DecimalString | null
  pausedHours: DecimalString
  unapprovedPausedHours: DecimalString
  netElapsedHours: DecimalString | null
  measuredValue: DecimalString | null
  measurementUnit: string
  applicableThreshold: DecimalString | null
  comparisonOperator: string
  breachStatus: SlaBreachStatus
  breachDuration: DecimalString
  potentialCreditAmount: DecimalString
  creditCurrency: string
  creditDeduplicated: boolean
  creditUnresolved: boolean
  isReopened: boolean
  isOverlapping: boolean
  hasInvalidPause: boolean
  hasUnapprovedExclusion: boolean
  hasMeasurementConflict: boolean
  sourceMeasurementValue: DecimalString | null
  reopenPolicyApplied: SlaReopenPolicyApplied | null
  reopenIntervals: SlaReopenInterval[]
  ruleVersion: string
  explanation: string
  evidenceRefs: ServiceEvidenceRef[]
  traceStepIds: string[]
}

/** Explicit projection of SLA credit eligibility fields from a measurement result. */
export type ServiceSlaCreditEligibility = Pick<
  SlaMeasurementResult,
  | 'incidentRef'
  | 'slaDefinitionRef'
  | 'breachStatus'
  | 'potentialCreditAmount'
  | 'creditCurrency'
  | 'creditDeduplicated'
  | 'creditUnresolved'
>

// ── Invoices, Mixed Allocation & Payments ─────────────────────────────────────

export interface MixedInvoiceAllocation {
  invoiceId: UuidString
  invoiceNumber: string
  invoiceDomain: 'GOODS' | 'SERVICE' | 'MIXED'
  currency: string
  headerSignedSubtotal: DecimalString
  headerSignedTax: DecimalString
  headerRoundingAdjustment: DecimalString
  headerSignedTotal: DecimalString
  serviceLinesSubtotal: DecimalString
  serviceLinesTax: DecimalString
  goodsLinesSubtotal: DecimalString
  goodsLinesTax: DecimalString
  otherLinesSubtotal: DecimalString
  otherLinesTax: DecimalString
  reconciliationDelta: DecimalString
  isBalanced: boolean
  serviceShareRatio: DecimalString
}

export interface ServiceInvoiceLineEvaluation {
  invoiceLineId: UuidString | null
  invoiceId: UuidString
  lineNumber: number
  chargeType: string
  serviceCode: string | null
  serviceEntryLineId: UuidString | null
  milestoneId: UuidString | null
  purchaseOrderLineId: UuidString | null
  billedQty: DecimalString
  billedUnitPrice: DecimalString
  authoritativeUnitRate: DecimalString | null
  signedLineSubtotal: DecimalString
  signedTaxAmount: DecimalString
  signedLineTotal: DecimalString
  supportedAmount: DecimalString
  priceDiscrepancyHold: DecimalString
  rejectedServiceHold: DecimalString
  pendingAcceptanceHold: DecimalString
  excessOrUnsupportedHold: DecimalString
  duplicateLineExposure: DecimalString
  taxDiscrepancy: DecimalString
  isDuplicateLine: boolean
  allocationStatus: string
  evidenceRefs: ServiceEvidenceRef[]
}

export interface ServiceInvoiceEvaluation {
  invoiceId: UuidString
  invoiceNumber: string
  documentType: 'INVOICE' | 'CREDIT_NOTE' | 'DEBIT_NOTE'
  invoiceDomain: 'GOODS' | 'SERVICE' | 'MIXED'
  currency: string
  sourceCurrency: string
  sourceInvoiceStatus: string
  relatedInvoiceId: UuidString | null
  isDuplicate: boolean
  duplicateOfInvoiceId: UuidString | null
  currencyMismatch: boolean
  serviceBilledBase: DecimalString
  serviceBilledTax: DecimalString
  supportedInvoiceAmount: DecimalString
  recommendedHold: DecimalString
  duplicateInvoiceExposure: DecimalString
  mixedAllocation: MixedInvoiceAllocation | null
  lineEvaluations: ServiceInvoiceLineEvaluation[]
  evidenceRefs: ServiceEvidenceRef[]
}

export interface ServicePaymentAllocationEntry {
  paymentId: UuidString
  invoiceId: UuidString
  paymentRef: string
  sourcePaidAmount: DecimalString
  sourceCurrency: string
  currency: string
  paidAmount: DecimalString
  allocationBasis: PaymentAllocationBasis
  isEstimated: boolean
  allocatedServiceAmount: DecimalString
  allocatedGoodsAmount: DecimalString
  allocatedOtherAmount: DecimalString
  roundingRemainderApplied: DecimalString
  allocationReconciliationDelta: DecimalString
  status: string
}

export interface ServicePaymentReconciliationSummary {
  currency: string
  confirmedPaidAmount: DecimalString
  pendingPaymentAmount: DecimalString
  reversedOrCancelledAmount: DecimalString
  duplicatePaymentAmount: DecimalString
  unallocatedPaymentAmount: DecimalString
  remainingPayable: DecimalString
  potentialRecoveryAmount: DecimalString
  duplicatePaymentIds: UuidString[]
  unallocatedPaymentIds: UuidString[]
  payments: ServicePaymentAllocationEntry[]
}

// ── Exposure Breakdown ────────────────────────────────────────────────────────

export interface ServiceExposureBreakdown {
  currency: string
  contractualServiceValue: DecimalString
  authorizedServiceCommitment: DecimalString
  submittedServiceValue: DecimalString
  acceptedServiceValue: DecimalString
  rejectedServiceValue: DecimalString
  pendingServiceValue: DecimalString
  unsupportedOrExcessServiceValue: DecimalString
  excessQuantityHold: DecimalString
  unsupportedLineHold: DecimalString
  invoiceAmount: DecimalString
  grossServiceInvoiceAmount: DecimalString
  creditNoteAdjustments: DecimalString
  debitNoteAdjustments: DecimalString
  serviceTaxAmount: DecimalString
  supportedInvoiceAmount: DecimalString
  priceDiscrepancy: DecimalString
  rejectedServiceHold: DecimalString
  pendingAcceptanceHold: DecimalString
  duplicateInvoiceExposure: DecimalString
  otherUnresolvedExposure: DecimalString
  totalRecommendedHold: DecimalString
  potentialSlaCredit: DecimalString
  confirmedPayments: DecimalString
  estimatedServicePaymentAmount: DecimalString
  remainingPayableExposure: DecimalString
  estimatedRemainingPayableAfterEstimates: DecimalString
  potentialRecoveryExposure: DecimalString
}

// ── Evaluation Summary, History & Sub-Resource Responses ──────────────────────

/** Returned in `GET /api/v1/assurance/services/evaluations` (`_ser_service_run_summary`). */
export interface ServiceEvaluationSummary {
  evaluationId: UuidString
  runCode: string
  organizationId: UuidString
  supplierId: UuidString
  contractId: UuidString | null
  purchaseOrderId: UuidString | null
  workOrderId: UuidString | null
  serviceEntrySheetId: UuidString | null
  invoiceId: UuidString | null
  evaluationScope: ServiceEvaluationScope
  businessModule: string
  ruleVersion: string
  evidenceFingerprint: string
  overallOutcome: ServiceOverallOutcome
  currency: string
  recommendedPayable: DecimalString
  recommendedHold: DecimalString
  calculatedExposure: DecimalString
  evidenceCompletenessPct: DecimalString
  summary: string
  initiatedBy: string
  executedAt: IsoDateTimeString
}

export type ServiceEvaluationHistoryItem = ServiceEvaluationSummary

/** Returned by `POST /evaluate/*` and `GET /evaluations/{evaluation_id}` (when `result_payload` is populated). */
export interface ServiceEvaluationResponse {
  evaluationId: UuidString
  runCode: string
  organizationId: UuidString
  supplierId: UuidString
  contractId: UuidString | null
  purchaseOrderId: UuidString | null
  workOrderId: UuidString | null
  serviceEntrySheetId: UuidString | null
  invoiceId: UuidString | null
  evaluationScope: ServiceEvaluationScope
  businessModule: string
  ruleVersion: string
  evidenceFingerprint: string
  overallOutcome: ServiceOverallOutcome
  evidenceCompletenessPct: DecimalString
  currency: string
  summary: string
  executedAt: IsoDateTimeString
  reusedExistingRun: boolean
  delivery: ServiceDeliverySummary | null
  rateResolutions: ServiceRateResolution[]
  invoiceEvaluations: ServiceInvoiceEvaluation[]
  mixedInvoiceAllocations: MixedInvoiceAllocation[]
  slaMeasurements: SlaMeasurementResult[]
  paymentReconciliation: ServicePaymentReconciliationSummary | null
  exposure: ServiceExposureBreakdown | null
  ruleResults: ServiceRuleEvaluationResult[]
  unresolvedConditions: ServiceUnresolvedCondition[]
  calculationTrace: ServiceCalculationTraceEntry[]
  evidenceItems: ServiceEvidenceItem[]
}

export interface ServiceEvaluationExposureResponse {
  evaluationId: UuidString
  overallOutcome: ServiceOverallOutcome
  evidenceCompletenessPct: DecimalString
  exposure: ServiceExposureBreakdown | null
  mixedInvoiceAllocations: MixedInvoiceAllocation[]
  paymentReconciliation: ServicePaymentReconciliationSummary | null
}

export interface ServiceEvaluationSlaResponse {
  evaluationId: UuidString
  ruleVersion: string
  slaMeasurements: SlaMeasurementResult[]
  potentialSlaCredit: DecimalString
}

export interface ServiceEvaluationTraceResponse {
  evaluationId: UuidString
  ruleVersion: string
  evidenceFingerprint: string
  calculationTrace: ServiceCalculationTraceEntry[]
}

export interface ServiceEvaluationEvidenceResponse {
  evaluationId: UuidString
  evidenceItems: ServiceEvidenceItem[]
  unresolvedConditions: ServiceUnresolvedCondition[]
}
