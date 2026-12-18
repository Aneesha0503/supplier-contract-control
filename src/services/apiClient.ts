import { mockRepository } from '@/mocks/mockRepository'
import { ApiError, type ApiErrorDetail, type ApiMeta, type ApiResponse } from '@/types/api'

const CONNECTION_STORAGE_KEY = 'scc_backend_connection_v1'
const AUTH_SESSION_STORAGE_KEY = 'scc_fastapi_auth_session_v1'

export interface StoredBackendConnection {
  apiBaseUrl: string
  useMockData: boolean
}

export interface FastApiAuthUser {
  id: string
  name: string
  initials: string
  title: string
  email: string
  role: string
  roleLabel: string
  organizationId: string
  permissions: string[]
}

export interface FastApiAuthSession {
  accessToken: string
  tokenType: string
  expiresIn: number
  issuedAt: string
  user: FastApiAuthUser
}

interface RequestOptions<T> {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE'
  body?: unknown
  signal?: AbortSignal
  query?: Record<string, string | number | boolean | undefined>
  idempotencyKey?: string
  mockHandler?: () => T
}

export function getStoredBackendConnection(): StoredBackendConnection {
  const defaults = mockRepository.getSettings()
  try {
    const raw = window.localStorage.getItem(CONNECTION_STORAGE_KEY)
    if (!raw) {
      return { apiBaseUrl: defaults.apiBaseUrl, useMockData: defaults.useMockData }
    }
    const parsed = JSON.parse(raw) as Partial<StoredBackendConnection>
    return {
      apiBaseUrl: parsed.apiBaseUrl || defaults.apiBaseUrl,
      useMockData: typeof parsed.useMockData === 'boolean' ? parsed.useMockData : defaults.useMockData,
    }
  } catch {
    return { apiBaseUrl: defaults.apiBaseUrl, useMockData: defaults.useMockData }
  }
}

export function setStoredBackendConnection(conn: StoredBackendConnection): void {
  try {
    window.localStorage.setItem(CONNECTION_STORAGE_KEY, JSON.stringify(conn))
  } catch {
    // Ignore storage quota errors
  }
  const current = mockRepository.getSettings()
  mockRepository.updateSettings({
    ...current,
    apiBaseUrl: conn.apiBaseUrl,
    useMockData: conn.useMockData,
  })
}

export function getStoredAuthSession(): FastApiAuthSession | null {
  try {
    const raw = window.localStorage.getItem(AUTH_SESSION_STORAGE_KEY)
    if (!raw) return null
    return JSON.parse(raw) as FastApiAuthSession
  } catch {
    return null
  }
}

export function setStoredAuthSession(session: FastApiAuthSession): void {
  try {
    window.localStorage.setItem(AUTH_SESSION_STORAGE_KEY, JSON.stringify(session))
  } catch {
    // Ignore storage quota errors
  }
}

export function clearStoredAuthSession(): void {
  try {
    window.localStorage.removeItem(AUTH_SESSION_STORAGE_KEY)
  } catch {
    // Ignore storage errors
  }
}

function buildUrl(baseUrl: string, endpoint: string, query?: RequestOptions<unknown>['query']): string {
  const normalizedBase = baseUrl.replace(/\/+$/, '')
  const normalizedPath = endpoint.startsWith('/') ? endpoint : `/${endpoint}`
  const url = new URL(`${normalizedBase}${normalizedPath}`)

  if (query) {
    Object.entries(query).forEach(([key, value]) => {
      if (value !== undefined && value !== '' && value !== 'ALL') {
        url.searchParams.set(key, String(value))
      }
    })
  }
  return url.toString()
}

function createMeta(source: ApiMeta['source']): ApiMeta {
  return {
    requestId: `req_${Math.random().toString(36).slice(2, 10)}`,
    timestamp: new Date().toISOString(),
    source,
  }
}

function generateIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return `idem_${Date.now()}_${Math.random().toString(36).slice(2, 10)}`
}

async function delay(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    const timer = window.setTimeout(resolve, ms)
    if (signal) {
      signal.addEventListener(
        'abort',
        () => {
          window.clearTimeout(timer)
          reject(new DOMException('Request aborted', 'AbortError'))
        },
        { once: true }
      )
    }
  })
}

/**
 * Central API client structured for the Python FastAPI backend (/api/v1/...).
 * - In FastAPI Live Mode, performs real HTTP calls with JWT Bearer & Idempotency-Key headers
 *   and NEVER silently falls back to mock data on failure.
 * - In Mock Repository Mode, delegates to the stateful local mock repository for standalone demos.
 */
export async function apiRequest<T>(
  endpoint: string,
  options: RequestOptions<T> = {}
): Promise<ApiResponse<T>> {
  const { method = 'GET', body, signal, query, idempotencyKey, mockHandler } = options
  const conn = getStoredBackendConnection()

  if (conn.useMockData) {
    if (!mockHandler) {
      throw new ApiError({
        message: `Endpoint ${method} ${endpoint} requires an active FastAPI backend connection.`,
        status: 501,
        code: 'BACKEND_REQUIRED',
        endpoint,
      })
    }

    await delay(140, signal)
    try {
      const data = mockHandler()
      return {
        data,
        meta: createMeta('mock-repository'),
      }
    } catch (err) {
      throw new ApiError({
        message: err instanceof Error ? err.message : 'Mock repository operation failed',
        status: 400,
        code: 'MOCK_REPOSITORY_ERROR',
        endpoint,
      })
    }
  }

  const url = buildUrl(conn.apiBaseUrl, endpoint, query)
  const controller = new AbortController()
  const timeout = window.setTimeout(() => controller.abort(), 12000)

  const onExternalAbort = () => controller.abort()
  signal?.addEventListener('abort', onExternalAbort, { once: true })

  const session = getStoredAuthSession()
  const headers: Record<string, string> = {
    Accept: 'application/json',
  }
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
  }
  if (session?.accessToken) {
    headers['Authorization'] = `Bearer ${session.accessToken}`
  }
  if (method === 'POST') {
    headers['Idempotency-Key'] = idempotencyKey || generateIdempotencyKey()
  }

  try {
    const response = await fetch(url, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    })

    if (!response.ok) {
      let message = `FastAPI request failed with HTTP ${response.status}`
      let code = `HTTP_${response.status}`
      let details: ApiErrorDetail[] | undefined
      try {
        const errorJson = (await response.json()) as {
          detail?: string
          message?: string
          code?: string
          details?: ApiErrorDetail[]
        }
        if (errorJson.detail) message = errorJson.detail
        else if (errorJson.message) message = errorJson.message
        if (errorJson.code) code = errorJson.code
        if (errorJson.details) details = errorJson.details
      } catch {
        // Ignore non-JSON error body
      }
      throw new ApiError({
        message,
        status: response.status,
        code,
        endpoint,
        details,
      })
    }

    const json = (await response.json()) as T | ApiResponse<T>
    if (json && typeof json === 'object' && 'data' in json && 'meta' in json) {
      return json as ApiResponse<T>
    }
    return {
      data: json as T,
      meta: createMeta('fastapi'),
    }
  } catch (err) {
    if (err instanceof ApiError) throw err
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new ApiError({
        message: `Request timed out connecting to FastAPI at ${url}`,
        status: 504,
        code: 'NETWORK_TIMEOUT',
        endpoint,
      })
    }
    throw new ApiError({
      message: `Unable to reach FastAPI backend at ${conn.apiBaseUrl}. Verify the backend server is running and CORS is enabled.`,
      status: 503,
      code: 'BACKEND_UNREACHABLE',
      endpoint,
    })
  } finally {
    window.clearTimeout(timeout)
    signal?.removeEventListener('abort', onExternalAbort)
  }
}

/**
 * Authenticates directly against FastAPI POST /auth/login and stores the returned JWT session.
 */
export async function loginFastApi(
  baseUrl: string,
  email: string,
  password: string
): Promise<FastApiAuthSession> {
  const url = buildUrl(baseUrl, '/auth/login')
  const response = await fetch(url, {
    method: 'POST',
    headers: {
      Accept: 'application/json',
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ email, password }),
  })

  if (!response.ok) {
    let message = `Authentication failed (HTTP ${response.status})`
    let code = `HTTP_${response.status}`
    try {
      const errorJson = (await response.json()) as { detail?: string; code?: string }
      if (errorJson.detail) message = errorJson.detail
      if (errorJson.code) code = errorJson.code
    } catch {
      // Ignore non-JSON error
    }
    throw new ApiError({
      message,
      status: response.status,
      code,
      endpoint: '/auth/login',
    })
  }

  const envelope = (await response.json()) as ApiResponse<{
    accessToken: string
    tokenType: string
    expiresIn: number
    user: FastApiAuthUser
  }>

  const session: FastApiAuthSession = {
    accessToken: envelope.data.accessToken,
    tokenType: envelope.data.tokenType,
    expiresIn: envelope.data.expiresIn,
    issuedAt: new Date().toISOString(),
    user: envelope.data.user,
  }
  setStoredAuthSession(session)
  return session
}

/**
 * Revokes the active JWT server-side via POST /auth/logout before clearing local browser storage.
 */
export async function logoutFastApi(baseUrl: string): Promise<void> {
  const session = getStoredAuthSession()
  if (session?.accessToken) {
    try {
      const url = buildUrl(baseUrl, '/auth/logout')
      await fetch(url, {
        method: 'POST',
        headers: {
          Accept: 'application/json',
          Authorization: `Bearer ${session.accessToken}`,
        },
      })
    } catch {
      // Clear local session even if backend is unreachable
    }
  }
  clearStoredAuthSession()
}

/**
 * Directly checks FastAPI /health endpoint without ever fabricating a success response.
 */
export async function checkFastApiHealth(baseUrl: string): Promise<{
  ok: boolean
  status: number
  latencyMs: number
  message: string
}> {
  const started = performance.now()
  const url = buildUrl(baseUrl, '/health')
  try {
    const res = await fetch(url, {
      method: 'GET',
      headers: { Accept: 'application/json' },
    })
    const latencyMs = Math.round(performance.now() - started)
    if (!res.ok) {
      return {
        ok: false,
        status: res.status,
        latencyMs,
        message: `Backend responded with HTTP ${res.status} at ${url}`,
      }
    }
    return {
      ok: true,
      status: res.status,
      latencyMs,
      message: `Connected to FastAPI backend (${res.status} OK in ${latencyMs} ms)`,
    }
  } catch {
    const latencyMs = Math.round(performance.now() - started)
    return {
      ok: false,
      status: 0,
      latencyMs,
      message: `Connection refused or unreachable at ${url}. Start the FastAPI server before enabling Live API mode.`,
    }
  }
}
