/**
 * Strictly string-based display, validation, and label helpers for Services Assurance UI.
 *
 * Financial integrity invariant:
 * NEVER uses floating-point parsing or JavaScript numeric arithmetic on `DecimalString` values.
 * Every monetary, quantity, hour, and percentage digit returned by FastAPI is preserved verbatim.
 */
import type { ApiResponse } from '@/types/api'
import type { BadgeProps } from '@/components/ui/badge'
import type {
  DecimalString,
  EvaluateServiceAssuranceRequest,
  PaymentAllocationBasis,
  ServiceEvaluationHistoryItem,
  ServiceEvaluationResponse,
  ServiceEvaluationScope,
  ServiceEvidenceState,
  ServiceFulfillmentStatus,
  ServiceOverallOutcome,
  ServiceRuleStatus,
  SlaBreachStatus,
} from '@/types/servicesAssurance'
import {
  servicesAssuranceApi,
  type EvaluateRequestOptions,
} from '@/services/servicesAssuranceApi'

type BadgeVariant = NonNullable<BadgeProps['variant']>

export type EvaluationTargetType = 'WORK_ORDER' | 'ENTRY_SHEET' | 'INVOICE'

const UUID_REGEX =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

const DECIMAL_REGEX = /^(-?)(\d+)(?:\.(\d+))?$/

export function isValidUuid(value: string): boolean {
  return UUID_REGEX.test(value.trim())
}

function groupIntegerDigits(intPart: string): string {
  return intPart.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
}

/** Formats a backend `DecimalString` with comma grouping and currency code without rounding or float conversion. */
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

/** Formats a plain backend `DecimalString` (quantity/hours) with optional unit, preserving all digits. */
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

export function isDecimalNegative(value: DecimalString | null | undefined): boolean {
  if (!value) return false
  const trimmed = value.trim()
  return trimmed.startsWith('-') && isDecimalNonZero(trimmed)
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

export function scopeLabel(scope: ServiceEvaluationScope): string {
  switch (scope) {
    case 'SERVICE_WORK_ORDER':
      return 'Work Order'
    case 'SERVICE_ENTRY_SHEET':
      return 'Entry Sheet'
    case 'SERVICE_INVOICE':
      return 'Service Invoice'
    case 'SERVICE_PERIOD':
      return 'Service Period'
    default:
      return scope
  }
}

export function outcomeBadgeMeta(outcome: ServiceOverallOutcome): {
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

export function ruleStatusBadgeMeta(status: ServiceRuleStatus): {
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

export function slaStatusBadgeMeta(status: SlaBreachStatus): {
  label: string
  variant: BadgeVariant
} {
  switch (status) {
    case 'MET':
      return { label: 'Met', variant: 'emerald' }
    case 'BREACHED':
      return { label: 'Breached', variant: 'red' }
    case 'EXCUSED':
      return { label: 'Excused', variant: 'blue' }
    case 'WAIVED':
      return { label: 'Waived', variant: 'blue' }
    case 'UNRESOLVED':
      return { label: 'Unresolved', variant: 'amber' }
  }
}

export function evidenceStateBadgeMeta(state: ServiceEvidenceState): {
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

export function fulfillmentStatusMeta(status: ServiceFulfillmentStatus): {
  label: string
  variant: BadgeVariant
} {
  switch (status) {
    case 'FULFILLED':
      return { label: 'Fulfilled', variant: 'emerald' }
    case 'WORK_IN_PROGRESS':
      return { label: 'Work in Progress', variant: 'blue' }
    case 'WORK_NOT_YET_DUE':
      return { label: 'Not Yet Due', variant: 'slate' }
    case 'OVERDUE_WORK':
      return { label: 'Overdue Work', variant: 'amber' }
    case 'CONTRACTUALLY_MISSED_MILESTONE':
      return { label: 'Missed Milestone', variant: 'red' }
    case 'EXPIRED_SERVICE_COMMITMENT':
      return { label: 'Expired Commitment', variant: 'red' }
    case 'MISSING_CONTRACTUAL_DEADLINE':
      return { label: 'Missing Deadline', variant: 'slate' }
  }
}

export function allocationBasisMeta(basis: PaymentAllocationBasis): {
  label: string
  variant: BadgeVariant
} {
  switch (basis) {
    case 'DIRECT_SERVICE_INVOICE':
      return { label: 'Confirmed — Direct Service', variant: 'emerald' }
    case 'EXPLICIT_LINE_LEVEL':
      return { label: 'Confirmed — Explicit Line-Level', variant: 'emerald' }
    case 'PROPORTIONAL_ESTIMATED':
      return { label: 'Estimated — Proportional', variant: 'amber' }
    case 'UNRESOLVED_ALLOCATION':
      return { label: 'Unresolved Allocation', variant: 'red' }
  }
}

export function nextRecommendedAction(evaluation: ServiceEvaluationResponse): string {
  const exp = evaluation.exposure
  const hasEstimated = exp ? isDecimalPositive(exp.estimatedServicePaymentAmount) : false
  const hasHold = exp ? isDecimalPositive(exp.totalRecommendedHold) : false
  const hasSlaCredit = exp ? isDecimalPositive(exp.potentialSlaCredit) : false

  if (evaluation.overallOutcome === 'COMPLIANT') {
    return hasEstimated
      ? 'No discrepancies detected. Confirm line-level payment allocation before treating the estimated mixed-invoice payment as verified settlement.'
      : 'No discrepancies detected. Authorized reviewers may proceed through standard AP settlement workflows.'
  }
  if (evaluation.overallOutcome === 'INSUFFICIENT_EVIDENCE') {
    return 'Collect and ingest missing supporting evidence (e.g., pending SES acceptance, completion certificate, or contractual deadline), then re-run evaluation.'
  }
  if (evaluation.overallOutcome === 'REVIEW_REQUIRED') {
    return 'Resolve blocking contractual/evidence conditions (such as missing contract, currency mismatch, rate conflict, or missing SLA reopen policy) before releasing payment.'
  }
  const parts: string[] = []
  if (hasHold) parts.push('inspect recommended hold components and findings')
  if (hasSlaCredit) parts.push('review potential SLA credit eligibility (not auto-applied)')
  if (hasEstimated) parts.push('verify estimated mixed-invoice payment allocation')
  return parts.length > 0
    ? `Potential discrepancy flagged: ${parts.join(', ')}, and escalate to an Assurance Case if confirmed.`
    : 'Review flagged findings and unresolved conditions with procurement and finance owners.'
}

export interface KnownRecordOption {
  id: string
  label: string
}

export function extractKnownRecordIds(
  items: ServiceEvaluationHistoryItem[],
  targetType: EvaluationTargetType
): KnownRecordOption[] {
  const seen = new Set<string>()
  const options: KnownRecordOption[] = []
  for (const item of items) {
    const id =
      targetType === 'WORK_ORDER'
        ? item.workOrderId
        : targetType === 'ENTRY_SHEET'
          ? item.serviceEntrySheetId
          : item.invoiceId
    if (!id || seen.has(id)) continue
    seen.add(id)
    options.push({ id, label: `${item.runCode} • ${id.slice(0, 8)}…` })
  }
  return options
}

export function dispatchServiceEvaluation(
  targetType: EvaluationTargetType,
  recordId: string,
  payload?: EvaluateServiceAssuranceRequest,
  options?: EvaluateRequestOptions
): Promise<ApiResponse<ServiceEvaluationResponse>> {
  const trimmed = recordId.trim()
  if (!isValidUuid(trimmed)) {
    return Promise.reject(new Error('Please enter a valid UUID (e.g. 123e4567-e89b-12d3-a456-426614174000).'))
  }
  if (targetType === 'WORK_ORDER') {
    return servicesAssuranceApi.evaluateWorkOrder(trimmed, payload, options)
  }
  if (targetType === 'ENTRY_SHEET') {
    return servicesAssuranceApi.evaluateEntrySheet(trimmed, payload, options)
  }
  return servicesAssuranceApi.evaluateInvoice(trimmed, payload, options)
}
