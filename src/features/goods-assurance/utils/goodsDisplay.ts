/**
 * Strictly string-based display, validation, and label helpers for Goods Assurance UI.
 *
 * Financial integrity invariant:
 * NEVER uses floating-point parsing or JavaScript numeric arithmetic on `DecimalString` values.
 * Every monetary, quantity, and percentage digit returned by FastAPI is preserved verbatim.
 */
import type { BadgeProps } from '@/components/ui/badge'
import type {
  DecimalString,
  EvaluateGoodsAssuranceRequest,
  GoodsContractPriceStatus,
  GoodsEvaluationHistoryItem,
  GoodsEvaluationResponse,
  GoodsEvaluationScope,
  GoodsEvidenceState,
  GoodsInvoiceAllocationStatus,
  GoodsOverallOutcome,
  GoodsPaymentClassification,
  GoodsPriceBasis,
  GoodsRuleStatus,
  GoodsSeverity,
} from '@/types/goodsAssurance'
import {
  goodsAssuranceApi,
  type GoodsEvaluateRequestOptions,
} from '@/services/goodsAssuranceApi'

type BadgeVariant = NonNullable<BadgeProps['variant']>

export type GoodsEvaluationTargetType = 'PURCHASE_ORDER' | 'INVOICE' | 'PO_INVOICES'

const UUID_REGEX =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

const DECIMAL_REGEX = /^(-?)(\d+)(?:\.(\d+))?$/

export function isValidUuid(value: string): boolean {
  return UUID_REGEX.test(value.trim())
}

function groupIntegerDigits(intPart: string): string {
  return intPart.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
}

/** Formats a backend `DecimalString` with comma grouping and currency code without rounding. */
export function formatDecimalAmount(
  value: DecimalString | null | undefined,
  currency?: string | null
): string {
  if (value === null || value === undefined || value.trim() === '') {
    return 'Unavailable'
  }
  const trimmed = value.trim()
  const match = DECIMAL_REGEX.exec(trimmed)
  if (!match) {
    return currency ? `${trimmed} ${currency}` : trimmed
  }
  const [, sign, intPart, fracPart] = match
  const grouped = groupIntegerDigits(intPart)
  const formatted = fracPart !== undefined ? `${sign}${grouped}.${fracPart}` : `${sign}${grouped}`
  return currency ? `${formatted} ${currency}` : formatted
}

/** Formats a plain backend `DecimalString` (quantity) with optional UOM, preserving all digits. */
export function formatDecimalPlain(
  value: DecimalString | null | undefined,
  unit?: string | null
): string {
  if (value === null || value === undefined || value.trim() === '') {
    return 'Unavailable'
  }
  const trimmed = value.trim()
  const match = DECIMAL_REGEX.exec(trimmed)
  if (!match) {
    return unit ? `${trimmed} ${unit}` : trimmed
  }
  const [, sign, intPart, fracPart] = match
  const grouped = groupIntegerDigits(intPart)
  const formatted = fracPart !== undefined ? `${sign}${grouped}.${fracPart}` : `${sign}${grouped}`
  return unit ? `${formatted} ${unit}` : formatted
}

export function formatDecimalPercent(value: DecimalString | null | undefined): string {
  if (value === null || value === undefined || value.trim() === '') {
    return 'Unavailable'
  }
  return `${value.trim()}%`
}

export function isDecimalNonZero(value: DecimalString | null | undefined): boolean {
  if (!value) return false
  const trimmed = value.trim()
  if (!DECIMAL_REGEX.test(trimmed)) return false
  return /[1-9]/.test(trimmed)
}

export function isDecimalPositive(value: DecimalString | null | undefined): boolean {
  if (!value) return false
  const trimmed = value.trim()
  return !trimmed.startsWith('-') && isDecimalNonZero(trimmed)
}

export function formatIsoTimestamp(value: string | null | undefined): string {
  if (!value) return 'Unavailable'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toISOString().replace('T', ' ').replace(/\.\d{3}Z$/, ' UTC')
}

export function scopeLabel(scope: GoodsEvaluationScope | string): string {
  switch (scope) {
    case 'PURCHASE_ORDER':
      return 'Purchase Order'
    case 'INVOICE':
      return 'Supplier Invoice'
    case 'PO_INVOICES':
      return 'PO + All Invoices'
    default:
      return scope
  }
}

export function outcomeBadgeMeta(outcome: GoodsOverallOutcome): {
  label: string
  variant: BadgeVariant
} {
  switch (outcome) {
    case 'COMPLIANT':
      return { label: 'Compliant', variant: 'emerald' }
    case 'POTENTIAL_DISCREPANCY':
      return { label: 'Potential Discrepancy', variant: 'red' }
    case 'REVIEW_REQUIRED':
      return { label: 'Review Required', variant: 'amber' }
    case 'INSUFFICIENT_EVIDENCE':
      return { label: 'Insufficient Evidence', variant: 'slate' }
  }
}

export function ruleStatusBadgeMeta(status: GoodsRuleStatus): {
  label: string
  variant: BadgeVariant
} {
  switch (status) {
    case 'PASS':
      return { label: 'Pass', variant: 'emerald' }
    case 'FAIL':
      return { label: 'Fail', variant: 'red' }
    case 'WARNING':
      return { label: 'Warning', variant: 'amber' }
    case 'REVIEW_REQUIRED':
      return { label: 'Review Required', variant: 'amber' }
    case 'INSUFFICIENT_EVIDENCE':
      return { label: 'Insufficient Evidence', variant: 'slate' }
  }
}

export function severityBadgeMeta(severity: GoodsSeverity): {
  label: string
  variant: BadgeVariant
} {
  switch (severity) {
    case 'CRITICAL':
    case 'HIGH':
      return { label: severity, variant: 'red' }
    case 'MEDIUM':
      return { label: severity, variant: 'amber' }
    case 'LOW':
      return { label: severity, variant: 'blue' }
    case 'INFO':
      return { label: severity, variant: 'slate' }
  }
}

export function evidenceStateBadgeMeta(state: GoodsEvidenceState): {
  label: string
  variant: BadgeVariant
} {
  switch (state) {
    case 'VERIFIED':
      return { label: 'Verified', variant: 'emerald' }
    case 'UNVERIFIED':
      return { label: 'Unverified', variant: 'amber' }
    case 'MISSING':
      return { label: 'Missing', variant: 'slate' }
    case 'CONTRADICTORY':
      return { label: 'Contradictory', variant: 'red' }
    case 'UNRESOLVED_MAPPING':
      return { label: 'Unresolved Mapping', variant: 'amber' }
    case 'INVALID':
      return { label: 'Invalid', variant: 'red' }
  }
}

export function priceStatusMeta(status: GoodsContractPriceStatus): {
  label: string
  variant: BadgeVariant
} {
  switch (status) {
    case 'RESOLVED':
      return { label: 'Contract Resolved', variant: 'emerald' }
    case 'UNRESOLVED_FALLBACK_TO_PO':
      return { label: 'PO Fallback', variant: 'amber' }
    case 'CONFLICTING':
      return { label: 'Conflicting', variant: 'red' }
  }
}

export function priceBasisLabel(basis: GoodsPriceBasis): string {
  switch (basis) {
    case 'CONTRACT_SCHEDULE':
      return 'Contract Schedule'
    case 'PO_PRICE_FALLBACK':
      return 'PO Price Fallback'
    case 'CONFLICTING_CONTRACT_PRICE':
      return 'Conflicting Contract Price'
  }
}

export function allocationStatusMeta(status: GoodsInvoiceAllocationStatus): {
  label: string
  variant: BadgeVariant
} {
  switch (status) {
    case 'MATCHED_PO_LINE':
      return { label: 'Matched PO Line', variant: 'emerald' }
    case 'HEADER_ALLOCATED':
      return { label: 'Header Allocated', variant: 'blue' }
    case 'NON_GOODS_CHARGE':
      return { label: 'Non-Goods Charge', variant: 'slate' }
    case 'UNRESOLVED_ALLOCATION':
      return { label: 'Unresolved Allocation', variant: 'red' }
  }
}

export function paymentClassificationMeta(classification: GoodsPaymentClassification): {
  label: string
  variant: BadgeVariant
} {
  switch (classification) {
    case 'CONFIRMED_PAID':
      return { label: 'Confirmed Paid', variant: 'emerald' }
    case 'PENDING_SETTLEMENT':
      return { label: 'Pending Settlement', variant: 'blue' }
    case 'REVERSED_OR_CANCELLED':
      return { label: 'Reversed / Cancelled', variant: 'slate' }
    case 'DUPLICATE_PAYMENT_REF':
      return { label: 'Duplicate Ref', variant: 'red' }
    case 'CURRENCY_MISMATCH':
      return { label: 'Currency Mismatch', variant: 'amber' }
    case 'UNALLOCATED':
      return { label: 'Unallocated', variant: 'amber' }
  }
}

export function nextRecommendedAction(evaluation: GoodsEvaluationResponse): string {
  const exp = evaluation.exposure
  const hasHold = exp ? isDecimalPositive(exp.totalRecommendedHold) : false
  const hasPendingQty = exp ? isDecimalPositive(exp.qualityPendingHold) : false
  const hasRecovery = exp ? isDecimalPositive(exp.potentialRecoveryAmount) : false

  if (evaluation.overallOutcome === 'COMPLIANT') {
    return 'No discrepancies detected. Authorized reviewers may proceed through standard AP settlement workflows.'
  }
  if (evaluation.overallOutcome === 'INSUFFICIENT_EVIDENCE') {
    return hasPendingQty
      ? 'Quality-pending quantities remain awaiting QMS inspection. Collect verified GRN/QMS evidence and re-run before releasing held amounts.'
      : 'Collect and ingest missing supporting evidence (e.g., GRN, QMS inspection, or contract price schedule), then re-run evaluation.'
  }
  if (evaluation.overallOutcome === 'REVIEW_REQUIRED') {
    return 'Resolve blocking contractual, currency, mapping, or lineage conditions before releasing payment.'
  }
  const parts: string[] = []
  if (hasHold) parts.push('inspect disjoint recommended hold categories')
  if (hasRecovery) parts.push('review potential overpayment recovery claim')
  return parts.length > 0
    ? `Potential discrepancy flagged: ${parts.join(' and ')}, then open an Assurance Case if confirmed by a reviewer.`
    : 'Review flagged rule findings and unresolved conditions with procurement, quality, and finance owners.'
}

export interface KnownGoodsRecordOption {
  id: string
  label: string
}

export function extractKnownGoodsRecordIds(
  items: GoodsEvaluationHistoryItem[],
  targetType: GoodsEvaluationTargetType
): KnownGoodsRecordOption[] {
  const seen = new Set<string>()
  const options: KnownGoodsRecordOption[] = []
  for (const item of items) {
    const id = targetType === 'INVOICE' ? item.invoiceId : item.purchaseOrderId
    if (!id || seen.has(id)) continue
    seen.add(id)
    options.push({ id, label: `${item.runCode} • ${id.slice(0, 8)}…` })
  }
  return options
}

export interface DispatchedGoodsEvaluation {
  primaryEvaluation: GoodsEvaluationResponse
  evaluatedInvoiceCount?: number
}

export async function dispatchGoodsEvaluation(
  targetType: GoodsEvaluationTargetType,
  recordId: string,
  payload?: EvaluateGoodsAssuranceRequest,
  options?: GoodsEvaluateRequestOptions
): Promise<DispatchedGoodsEvaluation> {
  const trimmed = recordId.trim()
  if (!isValidUuid(trimmed)) {
    throw new Error(
      'Please enter a valid UUID (e.g. 550e8400-e29b-41d4-a716-446655440000).'
    )
  }
  if (targetType === 'PURCHASE_ORDER') {
    const res = await goodsAssuranceApi.evaluatePurchaseOrder(trimmed, payload, options)
    return { primaryEvaluation: res.data }
  }
  if (targetType === 'INVOICE') {
    const res = await goodsAssuranceApi.evaluateInvoice(trimmed, payload, options)
    return { primaryEvaluation: res.data }
  }
  const res = await goodsAssuranceApi.evaluatePoInvoices(trimmed, payload, options)
  return {
    primaryEvaluation: res.data.purchaseOrderEvaluation,
    evaluatedInvoiceCount: res.data.evaluatedInvoiceCount,
  }
}
