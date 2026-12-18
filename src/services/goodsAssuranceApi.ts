/**
 * Task 2D.3.6 — Authenticated API Client for the Goods (Financial) Assurance FastAPI Backend.
 *
 * Mirrors the architecture of `servicesAssuranceApi.ts` while respecting the exact contract of
 * `backend/app/api/v1/assurance.py` (11 endpoints under `/api/v1/assurance`):
 * - Uses `apiRequest` from `./apiClient` exclusively (JWT Bearer, `Idempotency-Key`, tenant scope).
 * - Never swallows backend errors or converts HTTP 404 into an empty successful result.
 * - Never falls back to `mockRepository.ts` or localStorage business data.
 * - Coalesces identical concurrent in-flight evaluation POSTs to prevent double-submissions.
 */
import { ApiError, type ApiResponse } from '@/types/api'
import type {
  EvaluateGoodsAssuranceRequest,
  GoodsAssuranceErrorKind,
  GoodsEvaluationExposureResponse,
  GoodsEvaluationHistoryItem,
  GoodsEvaluationLinesResponse,
  GoodsEvaluationResponse,
  GoodsEvaluationTraceResponse,
  GoodsEvaluationUnresolvedResponse,
  GoodsPersistedRuleCheck,
  GoodsPoInvoicesEvaluationResponse,
  GoodsRuleDefinition,
  ListGoodsEvaluationsParams,
  NormalizedGoodsAssuranceError,
} from '@/types/goodsAssurance'
import { apiRequest } from './apiClient'

export const GOODS_ASSURANCE_BASE_PATH = '/assurance'

export const GOODS_ASSURANCE_ENDPOINTS = {
  rules: `${GOODS_ASSURANCE_BASE_PATH}/rules`,
  evaluatePurchaseOrder: (poId: string) =>
    `${GOODS_ASSURANCE_BASE_PATH}/evaluate/purchase-orders/${encodeURIComponent(poId)}`,
  evaluateInvoice: (invoiceId: string) =>
    `${GOODS_ASSURANCE_BASE_PATH}/evaluate/invoices/${encodeURIComponent(invoiceId)}`,
  evaluatePoInvoices: (poId: string) =>
    `${GOODS_ASSURANCE_BASE_PATH}/evaluate/purchase-orders/${encodeURIComponent(poId)}/invoices`,
  evaluations: `${GOODS_ASSURANCE_BASE_PATH}/evaluations`,
  evaluationDetail: (evaluationId: string) =>
    `${GOODS_ASSURANCE_BASE_PATH}/evaluations/${encodeURIComponent(evaluationId)}`,
  evaluationLines: (evaluationId: string) =>
    `${GOODS_ASSURANCE_BASE_PATH}/evaluations/${encodeURIComponent(evaluationId)}/lines`,
  evaluationExposure: (evaluationId: string) =>
    `${GOODS_ASSURANCE_BASE_PATH}/evaluations/${encodeURIComponent(evaluationId)}/exposure`,
  evaluationTrace: (evaluationId: string) =>
    `${GOODS_ASSURANCE_BASE_PATH}/evaluations/${encodeURIComponent(evaluationId)}/trace`,
  evaluationRules: (evaluationId: string) =>
    `${GOODS_ASSURANCE_BASE_PATH}/evaluations/${encodeURIComponent(evaluationId)}/rules`,
  evaluationUnresolved: (evaluationId: string) =>
    `${GOODS_ASSURANCE_BASE_PATH}/evaluations/${encodeURIComponent(evaluationId)}/unresolved`,
} as const

export interface GoodsRequestOptions {
  signal?: AbortSignal
}

export interface GoodsEvaluateRequestOptions extends GoodsRequestOptions {
  idempotencyKey?: string
  /** Coalesce identical concurrent in-flight evaluation submissions. Defaults to `true`. */
  deduplicateInFlight?: boolean
}

const inFlightEvaluations = new Map<string, Promise<ApiResponse<unknown>>>()

/** Clears the in-flight evaluation coalescing map (primarily for unit tests). */
export function _clearInFlightGoodsEvaluations(): void {
  inFlightEvaluations.clear()
}

function buildEvaluateKey(
  endpoint: string,
  payload?: EvaluateGoodsAssuranceRequest,
  idempotencyKey?: string
): string {
  const version = payload?.ruleVersion ?? ''
  const force = payload?.forceNewRun ? '1' : '0'
  const idem = idempotencyKey ?? ''
  return `${endpoint}|v=${version}|f=${force}|k=${idem}`
}

function postEvaluation<T>(
  endpoint: string,
  payload?: EvaluateGoodsAssuranceRequest,
  options: GoodsEvaluateRequestOptions = {}
): Promise<ApiResponse<T>> {
  const { signal, idempotencyKey, deduplicateInFlight = true } = options
  const key = buildEvaluateKey(endpoint, payload, idempotencyKey)

  if (deduplicateInFlight) {
    const existing = inFlightEvaluations.get(key) as Promise<ApiResponse<T>> | undefined
    if (existing) {
      return existing
    }
  }

  const reqPromise = apiRequest<T>(endpoint, {
    method: 'POST',
    body: payload,
    signal,
    idempotencyKey,
  }).finally(() => {
    if (inFlightEvaluations.get(key) === reqPromise) {
      inFlightEvaluations.delete(key)
    }
  })

  if (deduplicateInFlight) {
    inFlightEvaluations.set(key, reqPromise as Promise<ApiResponse<unknown>>)
  }
  return reqPromise
}

function classifyErrorStatus(status: number, code: string): GoodsAssuranceErrorKind {
  if (status === 401) return 'UNAUTHENTICATED'
  if (status === 403) return 'FORBIDDEN'
  if (status === 404) return 'NOT_FOUND'
  if (status === 409) return 'CONFLICT'
  if (status === 422) return 'VALIDATION_ERROR'
  if (status === 400) return 'BAD_REQUEST'
  if (
    status === 503 ||
    status === 504 ||
    code === 'BACKEND_UNREACHABLE' ||
    code === 'NETWORK_TIMEOUT'
  ) {
    return 'NETWORK_ERROR'
  }
  if (status >= 500) return 'SERVER_ERROR'
  return 'UNKNOWN'
}

export function normalizeGoodsAssuranceError(err: unknown): NormalizedGoodsAssuranceError {
  if (err instanceof ApiError) {
    const kind = classifyErrorStatus(err.status, err.code)
    let userMessage = err.message
    if (kind === 'UNAUTHENTICATED') {
      userMessage = 'Your session has expired or you are signed out. Please sign in again.'
    } else if (kind === 'FORBIDDEN') {
      userMessage =
        err.message || 'You do not have permission to perform this Goods Assurance action.'
    } else if (kind === 'NOT_FOUND') {
      userMessage =
        err.message || 'The requested Goods Assurance record was not found in your organization.'
    } else if (kind === 'CONFLICT') {
      userMessage =
        err.message || 'This request conflicts with the current server state. Refresh and retry.'
    } else if (kind === 'VALIDATION_ERROR') {
      userMessage = err.message || 'One or more request parameters failed validation.'
    } else if (kind === 'NETWORK_ERROR') {
      userMessage =
        err.message || 'Unable to reach the Goods Assurance backend. Please retry shortly.'
    }
    return {
      kind,
      status: err.status,
      code: err.code,
      message: err.message,
      userMessage,
      endpoint: err.endpoint,
      details: err.details,
    }
  }
  const fallbackMsg = err instanceof Error ? err.message : 'Unexpected Goods Assurance error.'
  return {
    kind: 'UNKNOWN',
    status: 0,
    code: 'UNKNOWN_ERROR',
    message: fallbackMsg,
    userMessage: fallbackMsg,
    endpoint: GOODS_ASSURANCE_BASE_PATH,
  }
}

// ── 11 Endpoint Functions ────────────────────────────────────────────────────

export function listGoodsRules(
  options?: GoodsRequestOptions
): Promise<ApiResponse<GoodsRuleDefinition[]>> {
  return apiRequest<GoodsRuleDefinition[]>(GOODS_ASSURANCE_ENDPOINTS.rules, {
    method: 'GET',
    signal: options?.signal,
  })
}

export function evaluatePurchaseOrder(
  poId: string,
  payload?: EvaluateGoodsAssuranceRequest,
  options?: GoodsEvaluateRequestOptions
): Promise<ApiResponse<GoodsEvaluationResponse>> {
  return postEvaluation<GoodsEvaluationResponse>(
    GOODS_ASSURANCE_ENDPOINTS.evaluatePurchaseOrder(poId),
    payload,
    options
  )
}

export function evaluateGoodsInvoice(
  invoiceId: string,
  payload?: EvaluateGoodsAssuranceRequest,
  options?: GoodsEvaluateRequestOptions
): Promise<ApiResponse<GoodsEvaluationResponse>> {
  return postEvaluation<GoodsEvaluationResponse>(
    GOODS_ASSURANCE_ENDPOINTS.evaluateInvoice(invoiceId),
    payload,
    options
  )
}

export function evaluatePoInvoices(
  poId: string,
  payload?: EvaluateGoodsAssuranceRequest,
  options?: GoodsEvaluateRequestOptions
): Promise<ApiResponse<GoodsPoInvoicesEvaluationResponse>> {
  return postEvaluation<GoodsPoInvoicesEvaluationResponse>(
    GOODS_ASSURANCE_ENDPOINTS.evaluatePoInvoices(poId),
    payload,
    options
  )
}

export function listGoodsEvaluations(
  params?: ListGoodsEvaluationsParams,
  options?: GoodsRequestOptions
): Promise<ApiResponse<GoodsEvaluationHistoryItem[]>> {
  return apiRequest<GoodsEvaluationHistoryItem[]>(GOODS_ASSURANCE_ENDPOINTS.evaluations, {
    method: 'GET',
    query: {
      purchase_order_id: params?.purchaseOrderId,
      invoice_id: params?.invoiceId,
      evaluation_scope: params?.evaluationScope === 'ALL' ? undefined : params?.evaluationScope,
      limit: params?.limit,
    },
    signal: options?.signal,
  })
}

export function getGoodsEvaluation(
  evaluationId: string,
  options?: GoodsRequestOptions
): Promise<ApiResponse<GoodsEvaluationResponse>> {
  return apiRequest<GoodsEvaluationResponse>(
    GOODS_ASSURANCE_ENDPOINTS.evaluationDetail(evaluationId),
    {
      method: 'GET',
      signal: options?.signal,
    }
  )
}

export function getGoodsEvaluationLines(
  evaluationId: string,
  options?: GoodsRequestOptions
): Promise<ApiResponse<GoodsEvaluationLinesResponse>> {
  return apiRequest<GoodsEvaluationLinesResponse>(
    GOODS_ASSURANCE_ENDPOINTS.evaluationLines(evaluationId),
    {
      method: 'GET',
      signal: options?.signal,
    }
  )
}

export function getGoodsEvaluationExposure(
  evaluationId: string,
  options?: GoodsRequestOptions
): Promise<ApiResponse<GoodsEvaluationExposureResponse>> {
  return apiRequest<GoodsEvaluationExposureResponse>(
    GOODS_ASSURANCE_ENDPOINTS.evaluationExposure(evaluationId),
    {
      method: 'GET',
      signal: options?.signal,
    }
  )
}

export function getGoodsEvaluationTrace(
  evaluationId: string,
  options?: GoodsRequestOptions
): Promise<ApiResponse<GoodsEvaluationTraceResponse>> {
  return apiRequest<GoodsEvaluationTraceResponse>(
    GOODS_ASSURANCE_ENDPOINTS.evaluationTrace(evaluationId),
    {
      method: 'GET',
      signal: options?.signal,
    }
  )
}

export function getGoodsEvaluationRules(
  evaluationId: string,
  options?: GoodsRequestOptions
): Promise<ApiResponse<GoodsPersistedRuleCheck[]>> {
  return apiRequest<GoodsPersistedRuleCheck[]>(
    GOODS_ASSURANCE_ENDPOINTS.evaluationRules(evaluationId),
    {
      method: 'GET',
      signal: options?.signal,
    }
  )
}

export function getGoodsEvaluationUnresolved(
  evaluationId: string,
  options?: GoodsRequestOptions
): Promise<ApiResponse<GoodsEvaluationUnresolvedResponse>> {
  return apiRequest<GoodsEvaluationUnresolvedResponse>(
    GOODS_ASSURANCE_ENDPOINTS.evaluationUnresolved(evaluationId),
    {
      method: 'GET',
      signal: options?.signal,
    }
  )
}

export const goodsAssuranceApi = {
  listRules: listGoodsRules,
  evaluatePurchaseOrder,
  evaluateInvoice: evaluateGoodsInvoice,
  evaluatePoInvoices,
  listEvaluations: listGoodsEvaluations,
  getEvaluation: getGoodsEvaluation,
  getEvaluationLines: getGoodsEvaluationLines,
  getEvaluationExposure: getGoodsEvaluationExposure,
  getEvaluationTrace: getGoodsEvaluationTrace,
  getEvaluationRules: getGoodsEvaluationRules,
  getEvaluationUnresolved: getGoodsEvaluationUnresolved,
} as const
