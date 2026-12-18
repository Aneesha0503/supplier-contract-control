import fs from 'node:fs'
import path from 'node:path'
import * as React from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '@/types/api'
import type {
  ServiceEvaluationHistoryItem,
  ServiceEvaluationResponse,
} from '@/types/servicesAssurance'
import {
  DEFAULT_LIVE_API_BASE_URL,
  setStoredAuthSession,
  setStoredBackendConnection,
} from '@/services/apiClient'
import { _clearInFlightServiceEvaluations, servicesAssuranceApi } from '@/services/servicesAssuranceApi'
import { ServicesEvaluationHistoryView } from '../ServicesAssurancePage'
import { ServicesReconciliationWorkspace } from '../components/ServicesReconciliationWorkspace'
import {
  dispatchServiceEvaluation,
  extractKnownRecordIds,
  formatDecimalAmount,
  isDecimalNegative,
  isDecimalNonZero,
  isDecimalPositive,
  isValidUuid,
  nextRecommendedAction,
} from '../utils/decimalDisplay'

const SAMPLE_WO_ID = '550e8400-e29b-41d4-a716-446655440000'
const SAMPLE_EVAL_ID = '660e8400-e29b-41d4-a716-446655440001'

const SAMPLE_HISTORY_ITEM: ServiceEvaluationHistoryItem = {
  evaluationId: SAMPLE_EVAL_ID,
  runCode: 'SVC-WOR-1234ABCD',
  organizationId: '10000000-0000-4000-8000-000000000001',
  supplierId: '20000000-0000-4000-8000-000000000001',
  contractId: '30000000-0000-4000-8000-000000000001',
  purchaseOrderId: null,
  workOrderId: SAMPLE_WO_ID,
  serviceEntrySheetId: null,
  invoiceId: null,
  evaluationScope: 'SERVICE_WORK_ORDER',
  businessModule: 'Services Assurance',
  ruleVersion: '2d2b.v1',
  evidenceFingerprint: 'abcdef1234567890abcdef1234567890',
  overallOutcome: 'POTENTIAL_DISCREPANCY',
  currency: 'USD',
  recommendedPayable: '12345678901234.5678',
  recommendedHold: '700.0000',
  calculatedExposure: '700.0000',
  evidenceCompletenessPct: '80.00',
  summary: '[POTENTIAL_DISCREPANCY] SERVICE_WORK_ORDER WO-100',
  initiatedBy: 'Catherine Alvarez',
  executedAt: '2026-12-17T04:00:00Z',
}

const SAMPLE_EVALUATION: ServiceEvaluationResponse = {
  ...SAMPLE_HISTORY_ITEM,
  reusedExistingRun: false,
  delivery: {
    isQuantityBased: true,
    billingModel: 'TIME_AND_MATERIALS',
    uom: 'HR',
    authorizedQty: '10.0000',
    submittedQty: '10.0000',
    acceptedQty: '6.0000',
    rejectedQty: '2.0000',
    pendingQty: '2.0000',
    remainingAuthorizedQty: '4.0000',
    excessSubmittedQty: '0.0000',
    completionPct: '60.00',
    activeSesCount: 1,
    supersededSesCount: 0,
    reversedSesCount: 0,
    duplicateSesCount: 0,
    duplicateSesLineCount: 0,
    milestonesTotal: 0,
    milestonesAccepted: 0,
    milestonesPending: 0,
    milestonesRejected: 0,
    milestonesWithoutEvidence: 0,
    timesheetSubmittedHours: '10.0000',
    timesheetApprovedHours: '10.0000',
    timesheetUnapprovedCount: 0,
    timesheetOvertimeHours: '0.0000',
    timesheetHolidayHours: '0.0000',
    timesheetMismatchHours: '0.0000',
    missingCompletionEvidenceCount: 1,
    servicePeriodMismatchCount: 0,
    commitmentUnestablished: false,
    fulfillmentStatus: 'MISSING_CONTRACTUAL_DEADLINE',
    dueDateUsed: null,
    overdueMilestoneCount: 0,
    lines: [],
    milestoneDetails: [],
  },
  rateResolutions: [],
  invoiceEvaluations: [],
  mixedInvoiceAllocations: [
    {
      invoiceId: '770e8400-e29b-41d4-a716-446655440002',
      invoiceNumber: 'INV-MIX-001',
      invoiceDomain: 'MIXED',
      currency: 'USD',
      headerSignedSubtotal: '300.0000',
      headerSignedTax: '0.0000',
      headerRoundingAdjustment: '0.0000',
      headerSignedTotal: '300.0000',
      serviceLinesSubtotal: '100.0000',
      serviceLinesTax: '0.0000',
      goodsLinesSubtotal: '100.0000',
      goodsLinesTax: '0.0000',
      otherLinesSubtotal: '100.0000',
      otherLinesTax: '0.0000',
      reconciliationDelta: '0.0000',
      isBalanced: true,
      serviceShareRatio: '0.3333',
    },
  ],
  slaMeasurements: [
    {
      incidentRef: 'INC-101',
      incidentId: '880e8400-e29b-41d4-a716-446655440003',
      slaDefinitionRef: 'SLA-RES-P1',
      slaDefinitionId: '990e8400-e29b-41d4-a716-446655440004',
      measurementType: 'RESOLUTION_TIME_HOURS',
      timeBasis: 'CALENDAR_HOURS',
      timezoneUsed: 'UTC',
      startTimestamp: '2026-06-01T08:00:00Z',
      endTimestamp: '2026-06-01T20:00:00Z',
      elapsedHours: null,
      pausedHours: '0.0000',
      unapprovedPausedHours: '0.0000',
      netElapsedHours: null,
      measuredValue: null,
      measurementUnit: 'HOURS',
      applicableThreshold: '6.0000',
      comparisonOperator: 'LTE',
      breachStatus: 'UNRESOLVED',
      breachDuration: '0.0000',
      potentialCreditAmount: '0.0000',
      creditCurrency: 'USD',
      creditDeduplicated: false,
      creditUnresolved: true,
      isReopened: true,
      isOverlapping: false,
      hasInvalidPause: false,
      hasUnapprovedExclusion: false,
      hasMeasurementConflict: false,
      sourceMeasurementValue: null,
      reopenPolicyApplied: 'MISSING_OR_AMBIGUOUS',
      reopenIntervals: [],
      ruleVersion: '2d2b.v1',
      explanation: 'Missing contractual reopenPolicy.',
      evidenceRefs: [],
      traceStepIds: [],
    },
  ],
  paymentReconciliation: {
    currency: 'USD',
    confirmedPaidAmount: '20.0000',
    pendingPaymentAmount: '0.0000',
    reversedOrCancelledAmount: '0.0000',
    duplicatePaymentAmount: '0.0000',
    unallocatedPaymentAmount: '75.0000',
    remainingPayable: '70.0000',
    potentialRecoveryAmount: '0.0000',
    duplicatePaymentIds: [],
    unallocatedPaymentIds: ['p-unalloc'],
    payments: [
      {
        paymentId: 'p-1',
        invoiceId: '770e8400-e29b-41d4-a716-446655440002',
        paymentRef: 'WIRE-EXP-01',
        sourcePaidAmount: '30.0000',
        sourceCurrency: 'USD',
        currency: 'USD',
        paidAmount: '30.0000',
        allocationBasis: 'EXPLICIT_LINE_LEVEL',
        isEstimated: false,
        allocatedServiceAmount: '20.0000',
        allocatedGoodsAmount: '10.0000',
        allocatedOtherAmount: '0.0000',
        roundingRemainderApplied: '0.0000',
        allocationReconciliationDelta: '0.0000',
        status: 'PAID',
      },
      {
        paymentId: 'p-2',
        invoiceId: '770e8400-e29b-41d4-a716-446655440002',
        paymentRef: 'WIRE-PROP-02',
        sourcePaidAmount: '100.0000',
        sourceCurrency: 'USD',
        currency: 'USD',
        paidAmount: '100.0000',
        allocationBasis: 'PROPORTIONAL_ESTIMATED',
        isEstimated: true,
        allocatedServiceAmount: '33.3333',
        allocatedGoodsAmount: '33.3334',
        allocatedOtherAmount: '33.3333',
        roundingRemainderApplied: '0.0001',
        allocationReconciliationDelta: '0.0000',
        status: 'PAID',
      },
    ],
  },
  exposure: {
    currency: 'USD',
    contractualServiceValue: '12345678901234.5678',
    authorizedServiceCommitment: '2000.0000',
    submittedServiceValue: '1000.0000',
    acceptedServiceValue: '600.0000',
    rejectedServiceValue: '200.0000',
    pendingServiceValue: '200.0000',
    unsupportedOrExcessServiceValue: '300.0000',
    excessQuantityHold: '300.0000',
    unsupportedLineHold: '0.0000',
    invoiceAmount: '1300.0000',
    grossServiceInvoiceAmount: '1300.0000',
    creditNoteAdjustments: '0.0000',
    debitNoteAdjustments: '0.0000',
    serviceTaxAmount: '0.0000',
    supportedInvoiceAmount: '600.0000',
    priceDiscrepancy: '0.0000',
    rejectedServiceHold: '200.0000',
    pendingAcceptanceHold: '200.0000',
    duplicateInvoiceExposure: '0.0000',
    otherUnresolvedExposure: '0.0000',
    totalRecommendedHold: '700.0000',
    potentialSlaCredit: '250.0000',
    confirmedPayments: '20.0000',
    estimatedServicePaymentAmount: '33.3333',
    remainingPayableExposure: '580.0000',
    estimatedRemainingPayableAfterEstimates: '546.6667',
    potentialRecoveryExposure: '0.0000',
  },
  ruleResults: [
    {
      ruleId: 'RULE-SVC-INV-QTY-EXCEED-03',
      ruleName: 'Invoice Quantity Exceeds Supported Service Quantity',
      ruleFamily: 'INVOICE',
      ruleVersion: '2d2b.v1',
      severity: 'HIGH',
      status: 'FAIL',
      findingCategory: 'FINANCIAL_DISCREPANCY',
      calculatedExposure: '300.0000',
      explanation: 'Excess qty hold of 300.0000 USD.',
      evidenceRefs: [],
      missingEvidence: [],
    },
    {
      ruleId: 'RULE-SVC-DEL-PENDING-ACC-06',
      ruleName: 'Pending Service Acceptance',
      ruleFamily: 'DELIVERY',
      ruleVersion: '2d2b.v1',
      severity: 'MEDIUM',
      status: 'INSUFFICIENT_EVIDENCE',
      findingCategory: 'INSUFFICIENT_EVIDENCE',
      calculatedExposure: '200.0000',
      explanation: 'Pending acceptance.',
      evidenceRefs: [],
      missingEvidence: ['Buyer acceptance for pending SES'],
    },
  ],
  unresolvedConditions: [
    {
      code: 'COND-SVC-ESTIMATED-PAYMENT-ALLOCATION',
      category: 'PAYMENT',
      severity: 'LOW',
      classification: 'INSUFFICIENT_EVIDENCE',
      message: '33.3333 USD is an ESTIMATED proportional split.',
      blocksPayable: false,
      evidenceRefs: [],
    },
  ],
  calculationTrace: [
    {
      stepId: 'CALC-0001',
      formulaId: 'SVC_INVOICE_WATERFALL',
      ruleVersion: '2d2b.v1',
      inputs: {},
      sourceRefs: [],
      decimalPrecision: 'NUMERIC(18,4)',
      roundingMode: 'ROUND_HALF_UP',
      outputAmount: '600.0000',
      currency: 'USD',
      timestamp: '2026-12-17T04:00:00Z',
      evaluationId: SAMPLE_EVAL_ID,
    },
  ],
  evidenceItems: [
    {
      entityType: 'SERVICE_WORK_ORDER',
      entityId: SAMPLE_WO_ID,
      referenceCode: 'WO-100',
      evidenceState: 'VERIFIED',
      sourceSystemId: 'src-1',
      externalRecordId: 'WO-EXT-100',
      evidenceTimestamp: '2026-06-10T08:00:00Z',
      correlationRef: null,
      note: 'PREVENTIVE',
    },
  ],
}

const noop = () => {}

describe('Task 2D.3.2 — Services Assurance UI migration', () => {
  const fetchMock = vi.fn<typeof fetch>()

  beforeEach(() => {
    window.localStorage.clear()
    _clearInFlightServiceEvaluations()
    fetchMock.mockReset()
    Object.assign(window, {
      setTimeout: globalThis.setTimeout.bind(globalThis),
      clearTimeout: globalThis.clearTimeout.bind(globalThis),
      dispatchEvent: vi.fn(),
    })
    vi.stubGlobal('fetch', fetchMock)
    setStoredBackendConnection({ apiBaseUrl: DEFAULT_LIVE_API_BASE_URL, useMockData: false })
    setStoredAuthSession({
      accessToken: 'tok-test',
      tokenType: 'bearer',
      expiresIn: 3600,
      issuedAt: '2026-12-17T04:00:00Z',
      user: {
        id: 'u-1',
        name: 'Catherine Alvarez',
        initials: 'CA',
        title: 'VP',
        email: 'c@example.com',
        role: 'VP_PROCUREMENT',
        roleLabel: 'VP Procurement',
        organizationId: '10000000-0000-4000-8000-000000000001',
        permissions: ['investigation:run_on_demand'],
      },
    })
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('renders loading, empty, error, and populated states for ServicesEvaluationHistoryView', () => {
    const baseProps = {
      items: [],
      total: 0,
      offset: 0,
      limit: 20,
      isLoading: false,
      error: null,
      search: '',
      scopeFilter: 'ALL' as const,
      onSearchChange: noop,
      onScopeChange: noop,
      onResetFilters: noop,
      onRetry: noop,
      onSelectEvaluation: noop,
      onOpenRunDialog: noop,
      onPrevPage: noop,
      onNextPage: noop,
    }

    // Loading state
    const loadingHtml = renderToStaticMarkup(
      React.createElement(ServicesEvaluationHistoryView, { ...baseProps, isLoading: true })
    )
    expect(loadingHtml).toContain('animate-pulse')

    // Empty state
    const emptyHtml = renderToStaticMarkup(
      React.createElement(ServicesEvaluationHistoryView, baseProps)
    )
    expect(emptyHtml).toContain('No Services Assurance evaluations yet')

    // Backend error state (not swallowed!)
    const errHtml = renderToStaticMarkup(
      React.createElement(ServicesEvaluationHistoryView, {
        ...baseProps,
        error: new ApiError({
          message: 'Backend offline',
          status: 503,
          code: 'BACKEND_UNREACHABLE',
          endpoint: '/assurance/services/evaluations',
        }),
      })
    )
    expect(errHtml).toContain('Unable to load compliance data')
    expect(errHtml).toContain('BACKEND_UNREACHABLE (503)')
    expect(errHtml).toContain('Backend offline')

    // Populated state preserving exact DecimalString digits
    const dataHtml = renderToStaticMarkup(
      React.createElement(ServicesEvaluationHistoryView, {
        ...baseProps,
        items: [SAMPLE_HISTORY_ITEM],
        total: 1,
      })
    )
    expect(dataHtml).toContain('SVC-WOR-1234ABCD')
    expect(dataHtml).toContain('12,345,678,901,234.5678 USD')
    expect(dataHtml).toContain('700.0000 USD')
    expect(dataHtml).toContain('80.00%')
    expect(dataHtml).toContain('Showing 1–1 of 1 persisted evaluation(s)')
  })

  it('renders ServicesReconciliationWorkspace distinguishing confirmed vs estimated payments, missing evidence, and exact decimals', () => {
    // Loading, error, empty
    expect(
      renderToStaticMarkup(
        React.createElement(ServicesReconciliationWorkspace, {
          evaluation: null,
          isLoading: true,
          error: null,
        })
      )
    ).toContain('animate-pulse')

    expect(
      renderToStaticMarkup(
        React.createElement(ServicesReconciliationWorkspace, {
          evaluation: null,
          isLoading: false,
          error: new Error('Detail load failed'),
        })
      )
    ).toContain('Detail load failed')

    expect(
      renderToStaticMarkup(
        React.createElement(ServicesReconciliationWorkspace, {
          evaluation: null,
          isLoading: false,
          error: null,
        })
      )
    ).toContain('No evaluation selected')

    // Populated workspace (exposure tab is default active)
    const html = renderToStaticMarkup(
      React.createElement(ServicesReconciliationWorkspace, {
        evaluation: SAMPLE_EVALUATION,
        isLoading: false,
        error: null,
      })
    )
    expect(html).toContain('12,345,678,901,234.5678 USD')
    expect(html).toContain('Confirmed Verified Payments')
    expect(html).toContain('20.0000 USD')
    expect(html).toContain('Estimated Service Payment Allocation')
    expect(html).toContain('33.3333 USD')
    expect(html).toContain('Confirmed — Explicit Line-Level')
    expect(html).toContain('Estimated — Proportional')
    expect(html).toContain('Excess Quantity Hold')
    expect(html).toContain('300.0000 USD')
    expect(html).toContain('Unsupported Line Hold')
    expect(html).toContain('Pending Acceptance Hold')
    expect(html).toContain('Rejected Service Hold')
    expect(html).toContain('NOT auto-deducted as an approved credit note')

    // Verify nextRecommendedAction communicates missing/estimated guidance
    const action = nextRecommendedAction(SAMPLE_EVALUATION)
    expect(action).toContain('hold')
    expect(action).toContain('SLA credit')
    expect(action).toContain('estimated')

    const insuffAction = nextRecommendedAction({
      ...SAMPLE_EVALUATION,
      overallOutcome: 'INSUFFICIENT_EVIDENCE',
    })
    expect(insuffAction).toContain('missing supporting evidence')
  })

  it('validates DecimalString helpers and UUID dispatch without float conversion, and coalesces duplicates', async () => {
    expect(formatDecimalAmount('12345678901234.5678', 'USD')).toBe('12,345,678,901,234.5678 USD')
    expect(formatDecimalAmount('-100.0000', 'EUR')).toBe('-100.0000 EUR')
    expect(formatDecimalAmount(null, 'USD')).toBe('Unavailable')
    expect(isDecimalNonZero('0.0000')).toBe(false)
    expect(isDecimalNonZero('0.0001')).toBe(true)
    expect(isDecimalNegative('-0.0001')).toBe(true)
    expect(isDecimalPositive('0.0001')).toBe(true)

    expect(isValidUuid(SAMPLE_WO_ID)).toBe(true)
    expect(isValidUuid('not-a-uuid')).toBe(false)
    await expect(dispatchServiceEvaluation('WORK_ORDER', 'bad-id')).rejects.toThrow('valid UUID')

    expect(extractKnownRecordIds([SAMPLE_HISTORY_ITEM, SAMPLE_HISTORY_ITEM], 'WORK_ORDER')).toHaveLength(1)

    // Coalesce duplicate in-flight submission + refresh listEvaluations afterward
    let resolvePost!: (r: Response) => void
    fetchMock.mockReturnValueOnce(
      new Promise<Response>((res) => {
        resolvePost = res
      })
    )
    const p1 = dispatchServiceEvaluation('WORK_ORDER', SAMPLE_WO_ID)
    const p2 = dispatchServiceEvaluation('WORK_ORDER', SAMPLE_WO_ID)
    expect(p1).toBe(p2)
    expect(fetchMock).toHaveBeenCalledTimes(1)

    resolvePost({
      ok: true,
      status: 200,
      json: async () => ({
        data: SAMPLE_EVALUATION,
        meta: { requestId: 'r1', timestamp: '2026-12-17T04:00:00Z', source: 'fastapi' },
      }),
    } as Response)
    const res = await p1
    expect(res.data.evaluationId).toBe(SAMPLE_EVAL_ID)

    // Subsequent history refresh calls real GET /evaluations
    fetchMock.mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => ({
        data: { items: [SAMPLE_HISTORY_ITEM], total: 1, limit: 20, offset: 0 },
        meta: { requestId: 'r2', timestamp: '2026-12-17T04:00:01Z', source: 'fastapi' },
      }),
    } as Response)
    const refreshed = await servicesAssuranceApi.listEvaluations({ limit: 20, offset: 0 })
    expect(refreshed.data.total).toBe(1)
    expect(fetchMock).toHaveBeenCalledTimes(2)
  })

  it('contains zero legacy API calls, zero parseFloat/Number() calls, and zero localStorage usage in migrated screens', () => {
    const dir = path.resolve(__dirname, '..')
    const filesToCheck = [
      path.join(dir, 'ServicesAssurancePage.tsx'),
      path.join(dir, 'components', 'ServicesReconciliationWorkspace.tsx'),
      path.join(dir, 'components', 'RunServiceEvaluationDialog.tsx'),
      path.join(dir, 'utils', 'decimalDisplay.ts'),
    ]
    for (const file of filesToCheck) {
      const content = fs.readFileSync(file, 'utf-8')
      expect(content, `${file} must not call getServicesAssurance`).not.toContain('getServicesAssurance')
      expect(content, `${file} must not call listServiceReconciliations`).not.toContain(
        'listServiceReconciliations'
      )
      expect(content, `${file} must not reference /reconciliation/services`).not.toContain(
        '/reconciliation/services'
      )
      expect(content, `${file} must not use parseFloat`).not.toMatch(/\bparseFloat\s*\(/)
      expect(content, `${file} must not use Number()`).not.toMatch(/\bNumber\s*\(/)
      expect(content, `${file} must not access localStorage`).not.toContain('localStorage')
    }
  })
})
