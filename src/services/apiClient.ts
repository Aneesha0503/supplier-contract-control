import { mockRepository } from '@/mocks/mockRepository'
import { ApiError, type ApiMeta, type ApiResponse } from '@/types/api'

interface RequestOptions<T> {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE'
  body?: unknown
  signal?: AbortSignal
  query?: Record<string, string | number | boolean | undefined>
  mockHandler?: () => T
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
 * Central API client structured for a Python FastAPI backend (/api/v1/...).
 * - In FastAPI Live Mode, performs real HTTP calls and surfaces real errors without faking success.
 * - In Mock Repository Mode, delegates to the stateful local mock repository so UI workflows remain testable standalone.
 */
export async function apiRequest<T>(
  endpoint: string,
  options: RequestOptions<T> = {}
): Promise<ApiResponse<T>> {
  const { method = 'GET', body, signal, query, mockHandler } = options
  const settings = mockRepository.getSettings()

  if (settings.useMockData) {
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

  const url = buildUrl(settings.apiBaseUrl, endpoint, query)
  const controller = new AbortController()
  const timeout = window.setTimeout(() => controller.abort(), 12000)

  const onExternalAbort = () => controller.abort()
  signal?.addEventListener('abort', onExternalAbort, { once: true })

  try {
    const response = await fetch(url, {
      method,
      headers: {
        Accept: 'application/json',
        ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
      },
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    })

    if (!response.ok) {
      let message = `FastAPI request failed with HTTP ${response.status}`
      try {
        const errorJson = (await response.json()) as { detail?: string; message?: string }
        if (errorJson.detail) message = errorJson.detail
        else if (errorJson.message) message = errorJson.message
      } catch {
        // Ignore non-JSON error body
      }
      throw new ApiError({
        message,
        status: response.status,
        code: `HTTP_${response.status}`,
        endpoint,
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
      message: `Unable to reach FastAPI backend at ${settings.apiBaseUrl}. Verify the backend server is running and CORS is enabled.`,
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
