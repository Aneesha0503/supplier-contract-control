export interface ApiErrorDetail {
  field?: string
  message: string
  code?: string
}

export class ApiError extends Error {
  public readonly status: number
  public readonly code: string
  public readonly endpoint: string
  public readonly details?: ApiErrorDetail[]

  constructor(params: {
    message: string
    status: number
    code: string
    endpoint: string
    details?: ApiErrorDetail[]
  }) {
    super(params.message)
    this.name = 'ApiError'
    this.status = params.status
    this.code = params.code
    this.endpoint = params.endpoint
    this.details = params.details
  }
}

export interface ApiMeta {
  requestId: string
  timestamp: string
  source: 'fastapi' | 'mock-repository'
}

export interface ApiResponse<T> {
  data: T
  meta: ApiMeta
}

export interface PaginatedResponse<T> {
  items: T[]
  total: number
  page: number
  pageSize: number
  meta: ApiMeta
}

export type DataSourceMode = 'mock' | 'live'

export interface BackendConnectionConfig {
  mode: DataSourceMode
  baseUrl: string
  timeoutMs: number
}
