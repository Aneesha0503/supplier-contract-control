/**
 * Task 2D.3.1 — Authenticated API Client for the Services Assurance FastAPI Backend.
 *
 * Reuses `apiRequest` from `./apiClient` exclusively:
 * - Preserves JWT Bearer auth, tenant scope (bound to JWT on FastAPI), and base URL config.
 * - Never creates a second auth mechanism.
 * - Never silently substitutes mock responses or swallows HTTP 404s.
 * - Never logs credentials, tokens, or raw Authorization headers.
 * - Deduplicates identical concurrent in-flight evaluation POSTs to prevent accidental
 *   double-submissions from rapid UI clicks.
 */
import { ApiError, type ApiResponse } from '@/types/api'
import type {
  EvaluateServiceAssuranceRequest,
  ListServiceEvaluationsParams,
  ListServiceFindingsParams,
  ListServiceRulesParams,
  NormalizedServicesAssuranceError,
  ServiceEvaluationEvidenceResponse,
  ServiceEvaluationExposureResponse,
  ServiceEvaluationHistoryItem,
  ServiceEvaluationResponse,
  ServiceEvaluationSlaResponse,
  ServiceEvaluationTraceResponse,
  ServiceRuleDefinition,
  ServiceRuleFinding,
  ServicesAssuranceErrorKind,
  ServicesAssurancePaginatedResponse,
} from '@/types/servicesAssurance'
import { apiRequest } from './apiClient'

export const SERVICES_ASSURANCE_BASE_PATH = '/assurance/services'

export const SERVICES_ASSURANCE_ENDPOINTS = {
  rules: `${SERVICES_ASSURANCE_BASE_PATH}/rules`,
  evaluateWorkOrder: (workOrderId: string) =>
    `${SERVICES_ASSURANCE_BASE_PATH}/evaluate/work-orders/${encodeURIComponent(workOrderId)}`,
  evaluateEntrySheet: (entrySheetId: string) =>
    `${SERVICES_ASSURANCE_BASE_PATH}/evaluate/entry-sheets/${encodeURIComponent(entrySheetId)}`,
  evaluateInvoice: (invoiceId: string) =>
    `${SERVICES_ASSURANCE_BASE_PATH}/evaluate/invoices/${encodeURIComponent(invoiceId)}`,
  evaluations: `${SERVICES_ASSURANCE_BASE_PATH}/evaluations`,
  evaluationDetail: (evaluationId: string) =>
    `${SERVICES_ASSURANCE_BASE_PATH}/evaluations/${encodeURIComponent(evaluationId)}`,
  evaluationFindings: (evaluationId: string) =>
    `${SERVICES_ASSURANCE_BASE_PATH}/evaluations/${encodeURIComponent(evaluationId)}/findings`,
  evaluationExposure: (evaluationId: string) =>
    `${SERVICES_ASSURANCE_BASE_PATH}/evaluations/${encodeURIComponent(evaluationId)}/exposure`,
  evaluationSla: (evaluationId: string) =>
    `${SERVICES_ASSURANCE_BASE_PATH}/evaluations/${encodeURIComponent(evaluationId)}/sla`,
  evaluationTrace: (evaluationId: string) =>
    `${SERVICES_ASSURANCE_BASE_PATH}/evaluations/${encodeURIComponent(evaluationId)}/trace`,
  evaluationEvidence: (evaluationId: string) =>
    `${SERVICES_ASSURANCE_BASE_PATH}/evaluations/${encodeURIComponent(evaluationId)}/evidence`,
} as const

export interface ServiceRequestOptions {
  signal?: AbortSignal
}

export interface EvaluateRequestOptions extends ServiceRequestOptions {
  idempotencyKey?: string
  /** Coalesce identical concurrent in-flight evaluation submissions. Defaults to `true`. */
  deduplicateInFlight?: boolean
}

const inFlightEvaluations = new Map<string, Promise<ApiResponse<ServiceEvaluationResponse>>>()

/** Clears the in-flight evaluation coalescing map (primarily for unit tests). */
export function _clearInFlightServiceEvaluations(): void {
  inFlightEvaluations.clear()
}

function buildEvaluateKey(
  endpoint: string,
  payload?: EvaluateServiceAssuranceRequest,
  idempotencyKey?: string
): string {
  const version = payload?.ruleVersion ?? ''
  const force = payload?.forceNewRun ? '1' : '0'
  const idem = idempotencyKey ?? ''
  return `${endpoint}|v=${version}|f=${force}|k=${idem}`
}

function postEvaluation(
  endpoint: string,
  payload?: EvaluateServiceAssuranceRequest,
  options: EvaluateRequestOptions = {}
): Promise<ApiResponse<ServiceEvaluationResponse>> {
  const { signal, idempotencyKey, deduplicateInFlight = true } = options
  const key = buildEvaluateKey(endpoint, payload, idempotencyKey)

  if (deduplicateInFlight) {
    const existing = inFlightEvaluations.get(key)
    if (existing) {
      return existing
    }
  }

  const reqPromise = apiRequest<ServiceEvaluationResponse>(endpoint, {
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
    inFlightEvaluations.set(key, reqPromise)
  }
  return reqPromise
}

function classifyErrorStatus(status: number, code: string): ServicesAssuranceErrorKind {
  if (status === 401) return 'UNAUTHENTICATED'
  if (status === 403) return 'FORBIDDEN'
  if (status === 404) return 'NOT_FOUND'
  if (status === 409) return 'CONFLICT'
  if (status === 422) return 'VALIDATION_ERROR'
  if (status === 400) return 'BAD_REQUEST'
  if (status === 503 || status === 504 || code === 'BACKEND_UNREACHABLE' || code === 'NETWORK_TIMEOUT') {
    return 'NETWORK_ERROR'
  }
  if (status >= 500) return 'SERVER_ERROR'
  return 'UNKNOWN'
}

/**
 * Normalizes `ApiError` or unexpected rejections into a consistent UI-safe error object
 * without leaking credentials or losing backend diagnostic details.
 */
export function normalizeServicesAssuranceError(err: unknown): NormalizedServicesAssuranceError {
  if (err instanceof ApiError) {
    const kind = classifyErrorStatus(err.status, err.code)
    let userMessage = err.message
    if (kind === 'UNAUTHENTICATED') {
      userMessage = 'Your session has expired or you are signed out. Please sign in again.'
    } else if (kind === 'FORBIDDEN') {
      userMessage = err.message || 'You do not have permission to perform this Services Assurance action.'
    } else if (kind === 'NOT_FOUND') {
      userMessage = err.message || 'The requested Services Assurance record was not found in your organization.'
    } else if (kind === 'CONFLICT') {
      userMessage = err.message || 'This request conflicts with the current server state. Refresh and retry.'
    } else if (kind === 'VALIDATION_ERROR') {
      userMessage = err.message || 'One or more request parameters failed validation.'
    } else if (kind === 'NETWORK_ERROR') {
      userMessage = err.message || 'Unable to reach the Services Assurance backend. Please retry shortly.'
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
  const fallbackMsg = err instanceof Error ? err.message : 'Unexpected Services Assurance error.'
  return {
    kind: 'UNKNOWN',
    status: 0,
    code: 'UNKNOWN_ERROR',
    message: fallbackMsg,
    userMessage: fallbackMsg,
    endpoint: SERVICES_ASSURANCE_BASE_PATH,
  }
}

// ── 11 Endpoint Functions ─────────────────────────────────────────────────────

export function listServiceRules(
  params?: ListServiceRulesParams,
  options?: ServiceRequestOptions
): Promise<ApiResponse<ServiceRuleDefinition[]>> {
  return apiRequest<ServiceRuleDefinition[]>(SERVICES_ASSURANCE_ENDPOINTS.rules, {
    method: 'GET',
    query: { category: params?.category },
    signal: options?.signal,
  })
}

export function evaluateWorkOrder(
  workOrderId: string,
  payload?: EvaluateServiceAssuranceRequest,
  options?: EvaluateRequestOptions
): Promise<ApiResponse<ServiceEvaluationResponse>> {
  return postEvaluation(SERVICES_ASSURANCE_ENDPOINTS.evaluateWorkOrder(workOrderId), payload, options)
}

export function evaluateEntrySheet(
  entrySheetId: string,
  payload?: EvaluateServiceAssuranceRequest,
  options?: EvaluateRequestOptions
): Promise<ApiResponse<ServiceEvaluationResponse>> {
  return postEvaluation(SERVICES_ASSURANCE_ENDPOINTS.evaluateEntrySheet(entrySheetId), payload, options)
}

export function evaluateServiceInvoice(
  invoiceId: string,
  payload?: EvaluateServiceAssuranceRequest,
  options?: EvaluateRequestOptions
): Promise<ApiResponse<ServiceEvaluationResponse>> {
  return postEvaluation(SERVICES_ASSURANCE_ENDPOINTS.evaluateInvoice(invoiceId), payload, options)
}

export function listServiceEvaluations(
  params?: ListServiceEvaluationsParams,
  options?: ServiceRequestOptions
): Promise<ApiResponse<ServicesAssurancePaginatedResponse<ServiceEvaluationHistoryItem>>> {
  return apiRequest<ServicesAssurancePaginatedResponse<ServiceEvaluationHistoryItem>>(
    SERVICES_ASSURANCE_ENDPOINTS.evaluations,
    {
      method: 'GET',
      query: {
        work_order_id: params?.workOrderId,
        service_entry_sheet_id: params?.serviceEntrySheetId,
        invoice_id: params?.invoiceId,
        evaluation_scope: params?.evaluationScope,
        limit: params?.limit,
        offset: params?.offset,
      },
      signal: options?.signal,
    }
  )
}

export function getServiceEvaluation(
  evaluationId: string,
  options?: ServiceRequestOptions
): Promise<ApiResponse<ServiceEvaluationResponse>> {
  return apiRequest<ServiceEvaluationResponse>(
    SERVICES_ASSURANCE_ENDPOINTS.evaluationDetail(evaluationId),
    {
      method: 'GET',
      signal: options?.signal,
    }
  )
}

export function getServiceEvaluationFindings(
  evaluationId: string,
  params?: ListServiceFindingsParams,
  options?: ServiceRequestOptions
): Promise<ApiResponse<ServiceRuleFinding[]>> {
  return apiRequest<ServiceRuleFinding[]>(
    SERVICES_ASSURANCE_ENDPOINTS.evaluationFindings(evaluationId),
    {
      method: 'GET',
      query: { status: params?.status },
      signal: options?.signal,
    }
  )
}

export function getServiceEvaluationExposure(
  evaluationId: string,
  options?: ServiceRequestOptions
): Promise<ApiResponse<ServiceEvaluationExposureResponse>> {
  return apiRequest<ServiceEvaluationExposureResponse>(
    SERVICES_ASSURANCE_ENDPOINTS.evaluationExposure(evaluationId),
    {
      method: 'GET',
      signal: options?.signal,
    }
  )
}

export function getServiceEvaluationSla(
  evaluationId: string,
  options?: ServiceRequestOptions
): Promise<ApiResponse<ServiceEvaluationSlaResponse>> {
  return apiRequest<ServiceEvaluationSlaResponse>(
    SERVICES_ASSURANCE_ENDPOINTS.evaluationSla(evaluationId),
    {
      method: 'GET',
      signal: options?.signal,
    }
  )
}

export function getServiceEvaluationTrace(
  evaluationId: string,
  options?: ServiceRequestOptions
): Promise<ApiResponse<ServiceEvaluationTraceResponse>> {
  return apiRequest<ServiceEvaluationTraceResponse>(
    SERVICES_ASSURANCE_ENDPOINTS.evaluationTrace(evaluationId),
    {
      method: 'GET',
      signal: options?.signal,
    }
  )
}

export function getServiceEvaluationEvidence(
  evaluationId: string,
  options?: ServiceRequestOptions
): Promise<ApiResponse<ServiceEvaluationEvidenceResponse>> {
  return apiRequest<ServiceEvaluationEvidenceResponse>(
    SERVICES_ASSURANCE_ENDPOINTS.evaluationEvidence(evaluationId),
    {
      method: 'GET',
      signal: options?.signal,
    }
  )
}

export const servicesAssuranceApi = {
  listRules: listServiceRules,
  evaluateWorkOrder,
  evaluateEntrySheet,
  evaluateInvoice: evaluateServiceInvoice,
  listEvaluations: listServiceEvaluations,
  getEvaluation: getServiceEvaluation,
  getEvaluationFindings: getServiceEvaluationFindings,
  getEvaluationExposure: getServiceEvaluationExposure,
  getEvaluationSla: getServiceEvaluationSla,
  getEvaluationTrace: getServiceEvaluationTrace,
  getEvaluationEvidence: getServiceEvaluationEvidence,
  normalizeError: normalizeServicesAssuranceError,
} as const
