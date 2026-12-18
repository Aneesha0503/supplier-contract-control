import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '@/types/api'
import {
  _clearInFlightGoodsEvaluations,
  GOODS_ASSURANCE_ENDPOINTS,
  goodsAssuranceApi,
  normalizeGoodsAssuranceError,
} from '@/services/goodsAssuranceApi'
import type {
  GoodsEvaluationHistoryItem,
  GoodsEvaluationResponse,
  GoodsPoInvoicesEvaluationResponse,
} from '@/types/goodsAssurance'

const PO_ID = '11111111-1111-4111-8111-111111111111'
const INV_ID = '22222222-2222-4222-8222-222222222222'
const EVAL_ID = '33333333-3333-4333-8333-333333333333'

function makeJsonResponse(data: unknown, status = 200): Response {
  return new Response(
    JSON.stringify(
      status >= 400
        ? data
        : {
            data,
            meta: { requestId: 'req_test', timestamp: '2026-12-17T06:00:00Z', source: 'fastapi' },
          }
    ),
    { status, headers: { 'Content-Type': 'application/json' } }
  )
}

const SAMPLE_EVAL: GoodsEvaluationResponse = {
  evaluationId: EVAL_ID,
  runCode: 'ASR-PO-12345678',
  organizationId: '10000000-0000-4000-8000-000000000001',
  supplierId: '44444444-4444-4444-8444-444444444444',
  contractId: null,
  purchaseOrderId: PO_ID,
  invoiceId: null,
  evaluationScope: 'PURCHASE_ORDER',
  ruleVersion: '2c3.v1',
  evidenceFingerprint: 'abc123def456',
  overallOutcome: 'POTENTIAL_DISCREPANCY',
  evidenceCompletenessPct: '85.00',
  currency: 'USD',
  summary: 'Sample summary',
  executedAt: '2026-12-17T06:00:00Z',
  exposure: {
    currency: 'USD',
    poOrderedValue: '412000.0000',
    acceptedGoodsValue: '230720.0000',
    rejectedGoodsValue: '16480.0000',
    qualityPendingValue: '123600.0000',
    undeliveredGoodsValue: '41200.0000',
    overDeliveredGoodsValue: '0.0000',
    grossInvoicedBaseAmount: '450000.0000',
    creditNoteAdjustments: '0.0000',
    debitNoteAdjustments: '0.0000',
    netInvoicedBaseAmount: '450000.0000',
    invoicedTaxAmount: '0.0000',
    netInvoicedTotalWithTax: '450000.0000',
    supportedPayable: '230720.0000',
    priceVarianceHold: '38000.0000',
    qualityRejectionHold: '16480.0000',
    qualityPendingHold: '123600.0000',
    undeliveredQuantityHold: '41200.0000',
    overDeliveryHold: '0.0000',
    excessQuantityExposure: '0.0000',
    duplicateInvoiceExposure: '0.0000',
    otherUnresolvedExposure: '0.0000',
    totalRecommendedHold: '219280.0000',
    previouslyPaidAmount: '0.0000',
    remainingPayable: '230720.0000',
    potentialRecoveryAmount: '0.0000',
  },
}

describe('goodsAssuranceApi', () => {
  beforeEach(() => {
    window.localStorage.clear()
    _clearInFlightGoodsEvaluations()
    vi.restoreAllMocks()
    Object.assign(window, {
      setTimeout: globalThis.setTimeout.bind(globalThis),
      clearTimeout: globalThis.clearTimeout.bind(globalThis),
      dispatchEvent: vi.fn(),
    })
  })

  afterEach(() => {
    _clearInFlightGoodsEvaluations()
  })

  it('exposes exact endpoint paths for all 11 backend routes', () => {
    expect(GOODS_ASSURANCE_ENDPOINTS.rules).toBe('/assurance/rules')
    expect(GOODS_ASSURANCE_ENDPOINTS.evaluatePurchaseOrder(PO_ID)).toBe(
      `/assurance/evaluate/purchase-orders/${PO_ID}`
    )
    expect(GOODS_ASSURANCE_ENDPOINTS.evaluateInvoice(INV_ID)).toBe(
      `/assurance/evaluate/invoices/${INV_ID}`
    )
    expect(GOODS_ASSURANCE_ENDPOINTS.evaluatePoInvoices(PO_ID)).toBe(
      `/assurance/evaluate/purchase-orders/${PO_ID}/invoices`
    )
    expect(GOODS_ASSURANCE_ENDPOINTS.evaluations).toBe('/assurance/evaluations')
    expect(GOODS_ASSURANCE_ENDPOINTS.evaluationDetail(EVAL_ID)).toBe(
      `/assurance/evaluations/${EVAL_ID}`
    )
    expect(GOODS_ASSURANCE_ENDPOINTS.evaluationLines(EVAL_ID)).toBe(
      `/assurance/evaluations/${EVAL_ID}/lines`
    )
    expect(GOODS_ASSURANCE_ENDPOINTS.evaluationExposure(EVAL_ID)).toBe(
      `/assurance/evaluations/${EVAL_ID}/exposure`
    )
    expect(GOODS_ASSURANCE_ENDPOINTS.evaluationTrace(EVAL_ID)).toBe(
      `/assurance/evaluations/${EVAL_ID}/trace`
    )
    expect(GOODS_ASSURANCE_ENDPOINTS.evaluationRules(EVAL_ID)).toBe(
      `/assurance/evaluations/${EVAL_ID}/rules`
    )
    expect(GOODS_ASSURANCE_ENDPOINTS.evaluationUnresolved(EVAL_ID)).toBe(
      `/assurance/evaluations/${EVAL_ID}/unresolved`
    )
  })

  it('calls all 8 GET endpoints with correct query parameters and preserves DecimalStrings', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input)
      if (url.endsWith('/assurance/rules')) return makeJsonResponse([{ ruleId: 'RULE-QTY-01' }])
      if (url.includes('/assurance/evaluations?')) {
        const item: GoodsEvaluationHistoryItem = {
          evaluationId: EVAL_ID,
          runCode: 'ASR-PO-12345678',
          organizationId: '10000000-0000-4000-8000-000000000001',
          supplierId: '44444444-4444-4444-8444-444444444444',
          contractId: null,
          purchaseOrderId: PO_ID,
          invoiceId: null,
          evaluationScope: 'PURCHASE_ORDER',
          ruleVersion: '2c3.v1',
          evidenceFingerprint: 'abc',
          overallOutcome: 'COMPLIANT',
          currency: 'USD',
          recommendedPayable: '999999999999.9876',
          recommendedHold: '0.0000',
          calculatedExposure: '0.0000',
          evidenceCompletenessPct: '100.00',
          summary: 'OK',
          initiatedBy: 'test',
          executedAt: '2026-12-17T06:00:00Z',
        }
        return makeJsonResponse([item])
      }
      if (url.endsWith(`/evaluations/${EVAL_ID}`)) return makeJsonResponse(SAMPLE_EVAL)
      if (url.endsWith('/lines'))
        return makeJsonResponse({ evaluationId: EVAL_ID, lineQuantities: [], linePrices: [], invoiceEvaluations: [] })
      if (url.endsWith('/exposure'))
        return makeJsonResponse({ evaluationId: EVAL_ID, overallOutcome: 'COMPLIANT', evidenceCompletenessPct: '100.00', exposure: null, paymentReconciliation: null })
      if (url.endsWith('/trace'))
        return makeJsonResponse({ evaluationId: EVAL_ID, ruleVersion: '2c3.v1', evidenceFingerprint: 'abc', calculationTrace: [], evidenceProvenance: [] })
      if (url.endsWith('/rules')) return makeJsonResponse([])
      if (url.endsWith('/unresolved'))
        return makeJsonResponse({ evaluationId: EVAL_ID, unresolvedConditions: [] })
      return makeJsonResponse({ detail: 'unexpected' }, 500)
    })

    const rules = await goodsAssuranceApi.listRules()
    expect(rules.data).toHaveLength(1)

    const list = await goodsAssuranceApi.listEvaluations({
      purchaseOrderId: PO_ID,
      evaluationScope: 'PURCHASE_ORDER',
      limit: 25,
    })
    expect(list.data[0].recommendedPayable).toBe('999999999999.9876')
    expect(typeof list.data[0].recommendedPayable).toBe('string')
    const listUrl = String(fetchSpy.mock.calls[1][0])
    expect(listUrl).toContain(`purchase_order_id=${PO_ID}`)
    expect(listUrl).toContain('evaluation_scope=PURCHASE_ORDER')
    expect(listUrl).toContain('limit=25')

    const detail = await goodsAssuranceApi.getEvaluation(EVAL_ID)
    expect(detail.data.exposure?.supportedPayable).toBe('230720.0000')

    await goodsAssuranceApi.getEvaluationLines(EVAL_ID)
    await goodsAssuranceApi.getEvaluationExposure(EVAL_ID)
    await goodsAssuranceApi.getEvaluationTrace(EVAL_ID)
    await goodsAssuranceApi.getEvaluationRules(EVAL_ID)
    await goodsAssuranceApi.getEvaluationUnresolved(EVAL_ID)

    expect(fetchSpy).toHaveBeenCalledTimes(8)
  })

  it('coalesces identical in-flight POST evaluations and separates forceNewRun', async () => {
    let resolveFirst!: (r: Response) => void
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(() => {
      if (fetchSpy.mock.calls.length === 1) {
        return new Promise<Response>((res) => {
          resolveFirst = res
        })
      }
      return Promise.resolve(makeJsonResponse(SAMPLE_EVAL))
    })

    const p1 = goodsAssuranceApi.evaluatePurchaseOrder(PO_ID, { forceNewRun: false })
    const p2 = goodsAssuranceApi.evaluatePurchaseOrder(PO_ID, { forceNewRun: false })
    expect(p1).toBe(p2)
    expect(fetchSpy).toHaveBeenCalledTimes(1)

    const p3 = goodsAssuranceApi.evaluatePurchaseOrder(PO_ID, { forceNewRun: true })
    expect(p3).not.toBe(p1)
    expect(fetchSpy).toHaveBeenCalledTimes(2)

    resolveFirst(makeJsonResponse(SAMPLE_EVAL))
    const [r1, r2, r3] = await Promise.all([p1, p2, p3])
    expect(r1.data.runCode).toBe('ASR-PO-12345678')
    expect(r2.data.runCode).toBe('ASR-PO-12345678')
    expect(r3.data.runCode).toBe('ASR-PO-12345678')
  })

  it('supports evaluatePoInvoices compound response and evaluateInvoice', async () => {
    const compound: GoodsPoInvoicesEvaluationResponse = {
      purchaseOrderEvaluation: SAMPLE_EVAL,
      invoiceEvaluations: [SAMPLE_EVAL],
      evaluatedInvoiceCount: 1,
    }
    vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(makeJsonResponse(compound))
      .mockResolvedValueOnce(makeJsonResponse(SAMPLE_EVAL))

    const resCompound = await goodsAssuranceApi.evaluatePoInvoices(PO_ID)
    expect(resCompound.data.evaluatedInvoiceCount).toBe(1)
    expect(resCompound.data.purchaseOrderEvaluation.runCode).toBe('ASR-PO-12345678')

    const resInv = await goodsAssuranceApi.evaluateInvoice(INV_ID)
    expect(resInv.data.evaluationId).toBe(EVAL_ID)
  })

  it('never swallows 404 or falls back to mocks, and normalizes all HTTP/network statuses', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      makeJsonResponse({ detail: 'Evaluation not found', code: 'ASSURANCE_EVALUATION_NOT_FOUND' }, 404)
    )
    await expect(goodsAssuranceApi.getEvaluation(EVAL_ID)).rejects.toBeInstanceOf(ApiError)

    const cases: Array<[number, string, string]> = [
      [401, 'HTTP_401', 'UNAUTHENTICATED'],
      [403, 'FORBIDDEN_RBAC', 'FORBIDDEN'],
      [404, 'NOT_FOUND', 'NOT_FOUND'],
      [409, 'CONFLICT', 'CONFLICT'],
      [422, 'VALIDATION_ERROR', 'VALIDATION_ERROR'],
      [503, 'BACKEND_UNREACHABLE', 'NETWORK_ERROR'],
      [504, 'NETWORK_TIMEOUT', 'NETWORK_ERROR'],
      [500, 'HTTP_500', 'SERVER_ERROR'],
    ]
    for (const [status, code, expectedKind] of cases) {
      const norm = normalizeGoodsAssuranceError(
        new ApiError({ message: 'err', status, code, endpoint: '/assurance/evaluations' })
      )
      expect(norm.kind).toBe(expectedKind)
      expect(norm.status).toBe(status)
    }
  })
})
