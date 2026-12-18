import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '@/types/api'
import {
  DEFAULT_LIVE_API_BASE_URL,
  getStoredAuthSession,
  setStoredAuthSession,
  setStoredBackendConnection,
} from '@/services/apiClient'
import {
  _clearInFlightServiceEvaluations,
  normalizeServicesAssuranceError,
  servicesAssuranceApi,
} from '@/services/servicesAssuranceApi'

const TEST_META = {
  requestId: 'req_test12345',
  timestamp: '2026-12-17T04:45:00Z',
  source: 'fastapi' as const,
}

function mockJsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as Response
}

function seedSession(token = 'jwt-secret-token-xyz'): void {
  setStoredBackendConnection({
    apiBaseUrl: DEFAULT_LIVE_API_BASE_URL,
    useMockData: false,
  })
  setStoredAuthSession({
    accessToken: token,
    tokenType: 'bearer',
    expiresIn: 3600,
    issuedAt: '2026-12-17T04:00:00Z',
    user: {
      id: 'u-1',
      name: 'Catherine Alvarez',
      initials: 'CA',
      title: 'VP Global Procurement',
      email: 'c.alvarez@apex-manufacturing.com',
      role: 'VP_PROCUREMENT',
      roleLabel: 'VP Procurement',
      organizationId: '10000000-0000-4000-8000-000000000001',
      permissions: ['investigation:run_on_demand'],
    },
  })
}

describe('servicesAssuranceApi — Task 2D.3.1 typed backend client', () => {
  const fetchMock = vi.fn<typeof fetch>()
  const dispatchEventMock = vi.fn()

  beforeEach(() => {
    window.localStorage.clear()
    _clearInFlightServiceEvaluations()
    fetchMock.mockReset()
    dispatchEventMock.mockReset()

    Object.assign(window, {
      setTimeout: globalThis.setTimeout.bind(globalThis),
      clearTimeout: globalThis.clearTimeout.bind(globalThis),
      dispatchEvent: dispatchEventMock,
    })
    vi.stubGlobal('fetch', fetchMock)
    seedSession()
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('retrieves rules and forwards category filter while omitting ALL', async () => {
    fetchMock.mockResolvedValueOnce(
      mockJsonResponse({
        data: [
          {
            ruleId: 'RULE-SVC-SLA-RESP-BREACH-01',
            ruleVersion: '2d2b.v1',
            name: 'Response SLA Breach',
            ruleName: 'Response SLA Breach',
            category: 'SLA',
            ruleFamily: 'SLA',
            description: 'Flags response SLA breaches.',
            severity: 'HIGH',
            defaultSeverity: 'HIGH',
            evaluationLogic: 'breach_status == BREACHED',
            requiredEvidence: ['SERVICE_INCIDENT'],
            applicableRecordTypes: ['SERVICE_INCIDENT'],
          },
        ],
        meta: TEST_META,
      })
    )

    const res = await servicesAssuranceApi.listRules({ category: 'SLA' })
    expect(res.data).toHaveLength(1)
    expect(res.data[0].ruleId).toBe('RULE-SVC-SLA-RESP-BREACH-01')

    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe(`${DEFAULT_LIVE_API_BASE_URL}/assurance/services/rules?category=SLA`)
    expect(init?.method).toBe('GET')
    expect((init?.headers as Record<string, string>)['Authorization']).toBe(
      'Bearer jwt-secret-token-xyz'
    )

    fetchMock.mockResolvedValueOnce(mockJsonResponse({ data: [], meta: TEST_META }))
    await servicesAssuranceApi.listRules({ category: 'ALL' })
    expect(fetchMock.mock.calls[1][0]).toBe(`${DEFAULT_LIVE_API_BASE_URL}/assurance/services/rules`)
  })

  it('evaluates work order, entry sheet, and invoice with POST body and Idempotency-Key', async () => {
    const sampleEval = { evaluationId: 'eval-1', reusedExistingRun: false }
    fetchMock.mockResolvedValue(mockJsonResponse({ data: sampleEval, meta: TEST_META }))

    await servicesAssuranceApi.evaluateWorkOrder('wo-123', {
      ruleVersion: '2d2b.v1',
      forceNewRun: true,
    })
    await servicesAssuranceApi.evaluateEntrySheet('ses-456')
    await servicesAssuranceApi.evaluateInvoice('inv-789', undefined, { idempotencyKey: 'idem-custom' })

    const [u1, i1] = fetchMock.mock.calls[0]
    expect(u1).toBe(`${DEFAULT_LIVE_API_BASE_URL}/assurance/services/evaluate/work-orders/wo-123`)
    expect(i1?.method).toBe('POST')
    expect(i1?.body).toBe(JSON.stringify({ ruleVersion: '2d2b.v1', forceNewRun: true }))
    expect((i1?.headers as Record<string, string>)['Idempotency-Key']).toBeTruthy()

    const [u2, i2] = fetchMock.mock.calls[1]
    expect(u2).toBe(`${DEFAULT_LIVE_API_BASE_URL}/assurance/services/evaluate/entry-sheets/ses-456`)
    expect(i2?.method).toBe('POST')

    const [u3, i3] = fetchMock.mock.calls[2]
    expect(u3).toBe(`${DEFAULT_LIVE_API_BASE_URL}/assurance/services/evaluate/invoices/inv-789`)
    expect((i3?.headers as Record<string, string>)['Idempotency-Key']).toBe('idem-custom')
  })

  it('lists evaluations with limit/offset pagination and filter query params', async () => {
    fetchMock.mockResolvedValueOnce(
      mockJsonResponse({
        data: {
          items: [{ evaluationId: 'eval-1', runCode: 'SVC-WOR-1' }],
          total: 12,
          limit: 5,
          offset: 0,
        },
        meta: TEST_META,
      })
    )

    const res = await servicesAssuranceApi.listEvaluations({
      workOrderId: 'wo-1',
      evaluationScope: 'SERVICE_WORK_ORDER',
      limit: 5,
      offset: 0,
    })
    expect(res.data.total).toBe(12)
    expect(res.data.limit).toBe(5)
    expect(res.data.offset).toBe(0)
    expect(res.data.items).toHaveLength(1)

    const calledUrl = new URL(String(fetchMock.mock.calls[0][0]))
    expect(calledUrl.pathname).toBe('/api/v1/assurance/services/evaluations')
    expect(calledUrl.searchParams.get('work_order_id')).toBe('wo-1')
    expect(calledUrl.searchParams.get('evaluation_scope')).toBe('SERVICE_WORK_ORDER')
    expect(calledUrl.searchParams.get('limit')).toBe('5')
    expect(calledUrl.searchParams.get('offset')).toBe('0')
  })

  it('retrieves evaluation detail, findings, exposure, sla, trace, and evidence', async () => {
    fetchMock
      .mockResolvedValueOnce(mockJsonResponse({ data: { evaluationId: 'e-1' }, meta: TEST_META }))
      .mockResolvedValueOnce(mockJsonResponse({ data: [{ id: 'c-1', ruleId: 'R1' }], meta: TEST_META }))
      .mockResolvedValueOnce(mockJsonResponse({ data: { evaluationId: 'e-1', exposure: null }, meta: TEST_META }))
      .mockResolvedValueOnce(mockJsonResponse({ data: { evaluationId: 'e-1', slaMeasurements: [], potentialSlaCredit: '0.0000' }, meta: TEST_META }))
      .mockResolvedValueOnce(mockJsonResponse({ data: { evaluationId: 'e-1', calculationTrace: [] }, meta: TEST_META }))
      .mockResolvedValueOnce(mockJsonResponse({ data: { evaluationId: 'e-1', evidenceItems: [], unresolvedConditions: [] }, meta: TEST_META }))

    await servicesAssuranceApi.getEvaluation('e-1')
    await servicesAssuranceApi.getEvaluationFindings('e-1', { status: 'FAIL' })
    await servicesAssuranceApi.getEvaluationExposure('e-1')
    await servicesAssuranceApi.getEvaluationSla('e-1')
    await servicesAssuranceApi.getEvaluationTrace('e-1')
    await servicesAssuranceApi.getEvaluationEvidence('e-1')

    expect(fetchMock.mock.calls.map((c) => c[0])).toEqual([
      `${DEFAULT_LIVE_API_BASE_URL}/assurance/services/evaluations/e-1`,
      `${DEFAULT_LIVE_API_BASE_URL}/assurance/services/evaluations/e-1/findings?status=FAIL`,
      `${DEFAULT_LIVE_API_BASE_URL}/assurance/services/evaluations/e-1/exposure`,
      `${DEFAULT_LIVE_API_BASE_URL}/assurance/services/evaluations/e-1/sla`,
      `${DEFAULT_LIVE_API_BASE_URL}/assurance/services/evaluations/e-1/trace`,
      `${DEFAULT_LIVE_API_BASE_URL}/assurance/services/evaluations/e-1/evidence`,
    ])
  })

  it('preserves high-precision decimal strings verbatim without floating-point coercion', async () => {
    fetchMock.mockResolvedValueOnce(
      mockJsonResponse({
        data: {
          evaluationId: 'e-dec',
          overallOutcome: 'POTENTIAL_DISCREPANCY',
          evidenceCompletenessPct: '80.00',
          exposure: {
            currency: 'USD',
            contractualServiceValue: '12345678901234.5678',
            supportedInvoiceAmount: '0.1000',
            estimatedServicePaymentAmount: '33.3333',
            remainingPayableExposure: '0.2000',
            potentialSlaCredit: '250.0005',
          },
          mixedInvoiceAllocations: [],
          paymentReconciliation: null,
        },
        meta: TEST_META,
      })
    )

    const res = await servicesAssuranceApi.getEvaluationExposure('e-dec')
    expect(typeof res.data.exposure?.contractualServiceValue).toBe('string')
    expect(res.data.exposure?.contractualServiceValue).toBe('12345678901234.5678')
    expect(res.data.exposure?.supportedInvoiceAmount).toBe('0.1000')
    expect(res.data.exposure?.estimatedServicePaymentAmount).toBe('33.3333')
    expect(res.data.exposure?.potentialSlaCredit).toBe('250.0005')
  })

  it('handles 401, 403, 404, 409, 422, and network failures without mock fallback', async () => {
    // 401 -> clears session & dispatches scc:auth-expired
    fetchMock.mockResolvedValueOnce(
      mockJsonResponse({ detail: 'Token expired', code: 'TOKEN_EXPIRED' }, 401)
    )
    await expect(servicesAssuranceApi.listRules()).rejects.toThrow(ApiError)
    expect(getStoredAuthSession()).toBeNull()
    expect(dispatchEventMock).toHaveBeenCalledTimes(1)

    // 403
    seedSession()
    fetchMock.mockResolvedValueOnce(
      mockJsonResponse({ detail: 'Missing permission investigation:run_on_demand', code: 'FORBIDDEN' }, 403)
    )
    try {
      await servicesAssuranceApi.evaluateWorkOrder('wo-1')
      expect.unreachable('Expected 403 error')
    } catch (err) {
      const norm = normalizeServicesAssuranceError(err)
      expect(norm.kind).toBe('FORBIDDEN')
      expect(norm.status).toBe(403)
      expect(norm.code).toBe('FORBIDDEN')
      expect(norm.message).toContain('investigation:run_on_demand')
    }

    // 404 (never silently swallowed)
    fetchMock.mockResolvedValueOnce(
      mockJsonResponse({ detail: 'Evaluation not found', code: 'SERVICE_ASSURANCE_EVALUATION_NOT_FOUND' }, 404)
    )
    try {
      await servicesAssuranceApi.getEvaluation('missing-id')
      expect.unreachable('Expected 404 error')
    } catch (err) {
      const norm = normalizeServicesAssuranceError(err)
      expect(norm.kind).toBe('NOT_FOUND')
      expect(norm.code).toBe('SERVICE_ASSURANCE_EVALUATION_NOT_FOUND')
    }

    // 409 conflict
    fetchMock.mockResolvedValueOnce(
      mockJsonResponse({ detail: 'Idempotency conflict', code: 'IDEMPOTENCY_KEY_CONFLICT' }, 409)
    )
    try {
      await servicesAssuranceApi.evaluateWorkOrder('wo-1')
      expect.unreachable('Expected 409 error')
    } catch (err) {
      expect(normalizeServicesAssuranceError(err).kind).toBe('CONFLICT')
    }

    // 422 validation error preserving details
    fetchMock.mockResolvedValueOnce(
      mockJsonResponse(
        {
          detail: 'Request validation failed.',
          code: 'VALIDATION_ERROR',
          details: [{ field: 'body.ruleVersion', message: 'String should have at least 2 characters' }],
        },
        422
      )
    )
    try {
      await servicesAssuranceApi.evaluateWorkOrder('wo-1', { ruleVersion: 'x' })
      expect.unreachable('Expected 422 error')
    } catch (err) {
      const norm = normalizeServicesAssuranceError(err)
      expect(norm.kind).toBe('VALIDATION_ERROR')
      expect(norm.details?.[0].field).toBe('body.ruleVersion')
    }

    // Network unreachable
    fetchMock.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    try {
      await servicesAssuranceApi.listRules()
      expect.unreachable('Expected network error')
    } catch (err) {
      const norm = normalizeServicesAssuranceError(err)
      expect(norm.kind).toBe('NETWORK_ERROR')
      expect(norm.code).toBe('BACKEND_UNREACHABLE')
      expect(norm.userMessage).not.toContain('jwt-secret-token-xyz')
    }

    // Timeout (AbortError)
    fetchMock.mockRejectedValueOnce(new DOMException('The operation was aborted.', 'AbortError'))
    try {
      await servicesAssuranceApi.listRules()
      expect.unreachable('Expected timeout error')
    } catch (err) {
      const norm = normalizeServicesAssuranceError(err)
      expect(norm.kind).toBe('NETWORK_ERROR')
      expect(norm.code).toBe('NETWORK_TIMEOUT')
    }
  })

  it('coalesces identical concurrent in-flight evaluation submissions and allows subsequent/distinct calls', async () => {
    let resolveFirst!: (val: Response) => void
    const deferred = new Promise<Response>((resolve) => {
      resolveFirst = resolve
    })
    fetchMock.mockReturnValueOnce(deferred)

    const p1 = servicesAssuranceApi.evaluateWorkOrder('wo-dup', { ruleVersion: '2d2b.v1' })
    const p2 = servicesAssuranceApi.evaluateWorkOrder('wo-dup', { ruleVersion: '2d2b.v1' })
    expect(p1).toBe(p2)
    expect(fetchMock).toHaveBeenCalledTimes(1)

    // Distinct payload (forceNewRun: true) must NOT coalesce into the same request
    fetchMock.mockResolvedValueOnce(
      mockJsonResponse({ data: { evaluationId: 'eval-forced' }, meta: TEST_META })
    )
    const p3 = servicesAssuranceApi.evaluateWorkOrder('wo-dup', {
      ruleVersion: '2d2b.v1',
      forceNewRun: true,
    })
    expect(p3).not.toBe(p1)
    expect(fetchMock).toHaveBeenCalledTimes(2)

    resolveFirst(mockJsonResponse({ data: { evaluationId: 'eval-first' }, meta: TEST_META }))
    const [r1, r2, r3] = await Promise.all([p1, p2, p3])
    expect(r1.data.evaluationId).toBe('eval-first')
    expect(r2.data.evaluationId).toBe('eval-first')
    expect(r3.data.evaluationId).toBe('eval-forced')

    // After completion, a subsequent call fires a fresh HTTP request
    fetchMock.mockResolvedValueOnce(
      mockJsonResponse({ data: { evaluationId: 'eval-first', reusedExistingRun: true }, meta: TEST_META })
    )
    await servicesAssuranceApi.evaluateWorkOrder('wo-dup', { ruleVersion: '2d2b.v1' })
    expect(fetchMock).toHaveBeenCalledTimes(3)

    // Opting out of in-flight deduplication sends both requests immediately
    fetchMock
      .mockResolvedValueOnce(mockJsonResponse({ data: { evaluationId: 'a' }, meta: TEST_META }))
      .mockResolvedValueOnce(mockJsonResponse({ data: { evaluationId: 'b' }, meta: TEST_META }))
    await Promise.all([
      servicesAssuranceApi.evaluateWorkOrder('wo-opt', undefined, { deduplicateInFlight: false }),
      servicesAssuranceApi.evaluateWorkOrder('wo-opt', undefined, { deduplicateInFlight: false }),
    ])
    expect(fetchMock).toHaveBeenCalledTimes(5)
  })
})
