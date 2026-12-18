/**
 * Task 2D.3.6 — Exact TypeScript Contracts for the Goods (Financial) Assurance FastAPI Backend.
 *
 * Mirrors:
 * - `backend/app/api/v1/assurance.py` (11 endpoints under `/api/v1/assurance`)
 * - `backend/app/modules/assurance/models.py` (`RULE_ENGINE_VERSION = "2c3.v1"`)
 * - `backend/app/modules/assurance/schemas.py` (`EvaluateAssuranceRequest`)
 * - `backend/app/modules/assurance/rules.py` (`RuleDefinition.to_dict`)
 * - `backend/app/modules/assurance/engine.py` (`evaluate_po_invoices`)
 *
 * Financial integrity invariant:
 * Every monetary, quantity, and percentage field returned by FastAPI is serialized from Python
 * `Decimal` as a string (`DecimalString`). NEVER convert these to JS `number` for calculations.
 */
import type { ApiErrorDetail } from './api'

/** Fixed-precision decimal serialized as a string by Python `Decimal` on FastAPI. */
export type DecimalString = string

export const GOODS_RULE_ENGINE_VERSION = '2c3.v1' as const

export type GoodsEvaluationScope = 'PURCHASE_ORDER' | 'INVOICE' | 'PO_INVOICES'

export type GoodsOverallOutcome =
  | 'COMPLIANT'
  | 'POTENTIAL_DISCREPANCY'
  | 'REVIEW_REQUIRED'
  | 'INSUFFICIENT_EVIDENCE'

export type GoodsEvidenceState =
  | 'VERIFIED'
  | 'UNVERIFIED'
  | 'MISSING'
  | 'CONTRADICTORY'
  | 'UNRESOLVED_MAPPING'
  | 'INVALID'

export type GoodsSeverity = 'INFO' | 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL'

export type GoodsRuleFamily = 'QUANTITY' | 'PRICE' | 'INVOICE' | 'PAYMENT' | 'EVIDENCE'

export type GoodsRuleStatus =
  | 'PASS'
  | 'FAIL'
  | 'WARNING'
  | 'REVIEW_REQUIRED'
  | 'INSUFFICIENT_EVIDENCE'

export type GoodsFindingCategory =
  | 'COMPLIANT'
  | 'SUPPLIER_NON_COMPLIANCE'
  | 'FINANCIAL_DISCREPANCY'
  | 'OPERATIONAL_DELAY'
  | 'DATA_QUALITY_ISSUE'
  | 'INTEGRATION_FAILURE'
  | 'INSUFFICIENT_EVIDENCE'

export type GoodsUnresolvedCategory =
  | 'EVIDENCE'
  | 'CURRENCY'
  | 'CONTRACT'
  | 'QUALITY'
  | 'ALLOCATION'
  | 'IDENTITY'
  | 'PAYMENT'
  | 'CORRELATION'

export type GoodsUnresolvedClassification =
  | 'INSUFFICIENT_EVIDENCE'
  | 'DATA_QUALITY_ISSUE'
  | 'INTEGRATION_FAILURE'
  | 'OPERATIONAL_DELAY'
  | 'FINANCIAL_DISCREPANCY'

export type GoodsPriceBasis =
  | 'CONTRACT_SCHEDULE'
  | 'PO_PRICE_FALLBACK'
  | 'CONFLICTING_CONTRACT_PRICE'

export type GoodsContractPriceStatus =
  | 'RESOLVED'
  | 'UNRESOLVED_FALLBACK_TO_PO'
  | 'CONFLICTING'

export type GoodsInvoiceAllocationStatus =
  | 'MATCHED_PO_LINE'
  | 'HEADER_ALLOCATED'
  | 'UNRESOLVED_ALLOCATION'
  | 'NON_GOODS_CHARGE'

export type GoodsInvoiceDocumentType = 'INVOICE' | 'CREDIT_NOTE' | 'DEBIT_NOTE'

export type GoodsPaymentClassification =
  | 'CONFIRMED_PAID'
  | 'PENDING_SETTLEMENT'
  | 'REVERSED_OR_CANCELLED'
  | 'DUPLICATE_PAYMENT_REF'
  | 'CURRENCY_MISMATCH'
  | 'UNALLOCATED'

// ── Shared Provenance & Trace DTOs ───────────────────────────────────────────

export interface GoodsEvidenceRef {
  entityType: string
  entityId: string | null
  referenceCode: string
  sourceSystemId: string | null
  externalRecordId: string | null
  evidenceState: GoodsEvidenceState
  note: string
}

export interface GoodsCalculationTraceEntry {
  stepId: string
  formulaId: string
  ruleVersion: string
  inputs: Record<string, unknown>
  sourceRefs: Record<string, unknown>[]
  decimalPrecision: string
  roundingMode: string
  outputAmount: DecimalString
  currency: string
  timestamp: string
  evaluationId: string
}

export interface GoodsUnresolvedCondition {
  code: string
  category: GoodsUnresolvedCategory
  severity: GoodsSeverity
  classification: GoodsUnresolvedClassification
  message: string
  blocksPayable: boolean
  evidenceRefs: GoodsEvidenceRef[]
}

// ── 4-Stage Reconciliation DTOs ──────────────────────────────────────────────

export interface GoodsLineQuantityReconciliation {
  poLineId: string
  lineNumber: number
  materialSku: string
  uom: string
  orderedQty: DecimalString
  receivedQty: DecimalString
  acceptedQty: DecimalString
  rejectedQty: DecimalString
  qualityPendingQty: DecimalString
  undeliveredQty: DecimalString
  overDeliveredQty: DecimalString
  totalQmsAcceptedQty: DecimalString
  totalQmsRejectedQty: DecimalString
  postedGrnCount: number
  inspectedGrnCount: number
  supersededInspectionCount: number
  ambiguousInspectionLineage: boolean
  uomMismatchDetected: boolean
  evidenceRefs: GoodsEvidenceRef[]
}

export interface GoodsLinePriceReconciliation {
  poLineId: string
  lineNumber: number
  materialSku: string
  currency: string
  contractUnitPrice: DecimalString | null
  poUnitPrice: DecimalString
  authoritativeUnitPrice: DecimalString
  priceBasis: GoodsPriceBasis
  contractPriceStatus: GoodsContractPriceStatus
  poVsContractDelta: DecimalString | null
  poVsContractVariancePct: DecimalString | null
  allowedVariancePct: DecimalString
  poExceedsContractTolerance: boolean
  evidenceRefs: GoodsEvidenceRef[]
}

export interface GoodsInvoiceLineEvaluation {
  invoiceLineId: string | null
  invoiceId: string
  lineNumber: number
  chargeType: string
  materialSku: string | null
  poLineId: string | null
  billedQty: DecimalString
  billedUnitPrice: DecimalString
  authoritativeUnitPrice: DecimalString | null
  unitPriceVariance: DecimalString
  priceVariancePct: DecimalString
  signedLineSubtotal: DecimalString
  signedTaxAmount: DecimalString
  signedLineTotal: DecimalString
  supportedPayable: DecimalString
  priceVarianceHold: DecimalString
  qualityPendingHold: DecimalString
  qualityRejectionHold: DecimalString
  undeliveredHold: DecimalString
  overDeliveryHold: DecimalString
  excessQuantityExposure: DecimalString
  otherUnresolvedExposure: DecimalString
  allocationStatus: GoodsInvoiceAllocationStatus
  evidenceRefs: GoodsEvidenceRef[]
}

export interface GoodsInvoiceEvaluation {
  invoiceId: string
  invoiceNumber: string
  documentType: GoodsInvoiceDocumentType
  currency: string
  sourceCurrency: string
  sourceInvoiceStatus: string
  relatedInvoiceId: string | null
  isDuplicate: boolean
  duplicateOfInvoiceId: string | null
  currencyMismatch: boolean
  signedSubtotalAmount: DecimalString
  signedTaxAmount: DecimalString
  roundingAdjustmentAmount: DecimalString
  signedTotalAmount: DecimalString
  supportedPayable: DecimalString
  recommendedHold: DecimalString
  priceVarianceHold: DecimalString
  qualityPendingHold: DecimalString
  qualityRejectionHold: DecimalString
  undeliveredHold: DecimalString
  overDeliveryHold: DecimalString
  excessQuantityExposure: DecimalString
  duplicateInvoiceExposure: DecimalString
  otherUnresolvedExposure: DecimalString
  lineEvaluations: GoodsInvoiceLineEvaluation[]
  evidenceRefs: GoodsEvidenceRef[]
}

export interface GoodsPaymentEntry {
  paymentId: string
  paymentRef: string
  invoiceId: string | null
  currency: string
  paidAmount: DecimalString
  paymentStatus: string
  classification: GoodsPaymentClassification
}

export interface GoodsPaymentReconciliationSummary {
  currency: string
  confirmedPaidAmount: DecimalString
  pendingPaymentAmount: DecimalString
  reversedOrCancelledAmount: DecimalString
  duplicatePaymentAmount: DecimalString
  unallocatedPaymentAmount: DecimalString
  remainingPayable: DecimalString
  potentialRecoveryAmount: DecimalString
  duplicatePaymentIds: string[]
  unallocatedPaymentIds: string[]
  payments: GoodsPaymentEntry[]
}

export interface GoodsFinancialExposureBreakdown {
  currency: string
  poOrderedValue: DecimalString
  acceptedGoodsValue: DecimalString
  rejectedGoodsValue: DecimalString
  qualityPendingValue: DecimalString
  undeliveredGoodsValue: DecimalString
  overDeliveredGoodsValue: DecimalString
  grossInvoicedBaseAmount: DecimalString
  creditNoteAdjustments: DecimalString
  debitNoteAdjustments: DecimalString
  netInvoicedBaseAmount: DecimalString
  invoicedTaxAmount: DecimalString
  netInvoicedTotalWithTax: DecimalString
  supportedPayable: DecimalString
  priceVarianceHold: DecimalString
  qualityRejectionHold: DecimalString
  qualityPendingHold: DecimalString
  undeliveredQuantityHold: DecimalString
  overDeliveryHold: DecimalString
  excessQuantityExposure: DecimalString
  duplicateInvoiceExposure: DecimalString
  otherUnresolvedExposure: DecimalString
  totalRecommendedHold: DecimalString
  previouslyPaidAmount: DecimalString
  remainingPayable: DecimalString
  potentialRecoveryAmount: DecimalString
}

// ── Rules & Findings ─────────────────────────────────────────────────────────

export interface GoodsRuleDefinition {
  ruleId: string
  ruleName: string
  ruleFamily: GoodsRuleFamily
  description: string
  defaultSeverity: GoodsSeverity
  applicableRecordTypes: string[]
  requiredEvidence: string[]
  explanationTemplate: string
  ruleVersion: string
}

export interface GoodsRuleEvaluationResult {
  ruleId: string
  ruleName: string
  ruleFamily: GoodsRuleFamily
  ruleVersion: string
  severity: GoodsSeverity
  status: GoodsRuleStatus
  findingCategory: GoodsFindingCategory
  calculatedExposure: DecimalString
  explanation: string
  evidenceRefs: GoodsEvidenceRef[]
  missingEvidence: string[]
}

/** Shape returned by `GET /api/v1/assurance/evaluations/{id}/rules` (from `AssuranceCheck`). */
export interface GoodsPersistedRuleCheck {
  id: string
  ruleId: string
  ruleVersion: string
  severity: GoodsSeverity
  status: GoodsRuleStatus
  calculatedExposure: DecimalString
  explanation: string
  evidenceRefs: GoodsEvidenceRef[]
  missingEvidence: string[]
}

// ── Request & Response Envelopes ─────────────────────────────────────────────

export interface EvaluateGoodsAssuranceRequest {
  ruleVersion?: string
  forceNewRun?: boolean
}

/**
 * Query parameters for `GET /api/v1/assurance/evaluations`.
 * Note: Backend returns a flat array capped by `limit` (1–200, default 50); `offset` and
 * `total` are NOT currently supported by `backend/app/api/v1/assurance.py`.
 */
export interface ListGoodsEvaluationsParams {
  purchaseOrderId?: string
  invoiceId?: string
  evaluationScope?: GoodsEvaluationScope | 'ALL'
  limit?: number
}

/** Item returned by `GET /api/v1/assurance/evaluations` (`_ser_run_summary`). */
export interface GoodsEvaluationHistoryItem {
  evaluationId: string
  runCode: string
  organizationId: string
  supplierId: string
  contractId: string | null
  purchaseOrderId: string | null
  invoiceId: string | null
  evaluationScope: GoodsEvaluationScope
  ruleVersion: string
  evidenceFingerprint: string
  overallOutcome: GoodsOverallOutcome
  currency: string
  recommendedPayable: DecimalString
  recommendedHold: DecimalString
  calculatedExposure: DecimalString
  evidenceCompletenessPct: DecimalString
  summary: string
  initiatedBy: string
  executedAt: string
}

/** Full snapshot returned by `GET /evaluations/{id}` and `POST /evaluate/{purchase-orders,invoices}/{id}`. */
export interface GoodsEvaluationResponse {
  evaluationId: string
  runCode: string
  organizationId: string
  supplierId: string
  contractId: string | null
  purchaseOrderId: string | null
  invoiceId: string | null
  evaluationScope: GoodsEvaluationScope
  ruleVersion: string
  evidenceFingerprint: string
  overallOutcome: GoodsOverallOutcome
  evidenceCompletenessPct: DecimalString
  currency: string
  summary: string
  executedAt: string
  reusedExistingRun?: boolean
  lineQuantities?: GoodsLineQuantityReconciliation[]
  linePrices?: GoodsLinePriceReconciliation[]
  invoiceEvaluations?: GoodsInvoiceEvaluation[]
  paymentReconciliation?: GoodsPaymentReconciliationSummary | null
  exposure?: GoodsFinancialExposureBreakdown | null
  ruleResults?: GoodsRuleEvaluationResult[]
  unresolvedConditions?: GoodsUnresolvedCondition[]
  calculationTrace?: GoodsCalculationTraceEntry[]
  evidenceProvenance?: GoodsEvidenceRef[]
  /** Present only if backend fell back to `_ser_run_summary` when `result_payload` is null. */
  recommendedPayable?: DecimalString
  recommendedHold?: DecimalString
  calculatedExposure?: DecimalString
}

/** Response returned by `POST /api/v1/assurance/evaluate/purchase-orders/{po_id}/invoices`. */
export interface GoodsPoInvoicesEvaluationResponse {
  purchaseOrderEvaluation: GoodsEvaluationResponse
  invoiceEvaluations: GoodsEvaluationResponse[]
  evaluatedInvoiceCount: number
}

export interface GoodsEvaluationLinesResponse {
  evaluationId: string
  lineQuantities: GoodsLineQuantityReconciliation[]
  linePrices: GoodsLinePriceReconciliation[]
  invoiceEvaluations: GoodsInvoiceEvaluation[]
}

export interface GoodsEvaluationExposureResponse {
  evaluationId: string
  overallOutcome: GoodsOverallOutcome
  evidenceCompletenessPct: DecimalString
  exposure: GoodsFinancialExposureBreakdown | null
  paymentReconciliation: GoodsPaymentReconciliationSummary | null
}

export interface GoodsEvaluationTraceResponse {
  evaluationId: string
  ruleVersion: string
  evidenceFingerprint: string
  calculationTrace: GoodsCalculationTraceEntry[]
  evidenceProvenance: GoodsEvidenceRef[]
}

export interface GoodsEvaluationUnresolvedResponse {
  evaluationId: string
  unresolvedConditions: GoodsUnresolvedCondition[]
}

// ── Normalized Errors ────────────────────────────────────────────────────────

export type GoodsAssuranceErrorKind =
  | 'UNAUTHENTICATED'
  | 'FORBIDDEN'
  | 'NOT_FOUND'
  | 'CONFLICT'
  | 'VALIDATION_ERROR'
  | 'BAD_REQUEST'
  | 'NETWORK_ERROR'
  | 'SERVER_ERROR'
  | 'UNKNOWN'

export interface NormalizedGoodsAssuranceError {
  kind: GoodsAssuranceErrorKind
  status: number
  code: string
  message: string
  userMessage: string
  endpoint: string
  details?: ApiErrorDetail[]
}
