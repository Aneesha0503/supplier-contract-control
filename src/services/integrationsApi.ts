/**
 * Task 2D.3.7 — Typed API Client for the Enterprise Integration Gateway (`/api/v1/integrations`).
 *
 * Covers all 24 endpoints in `backend/app/api/v1/integrations.py`:
 * - Uses `apiRequest` from `./apiClient` exclusively (JWT Bearer, `Idempotency-Key`, tenant scope).
 * - Never swallows HTTP errors or converts 404 into an empty array.
 * - Never accesses browser storage or falls back to mock repositories.
 * - Coalesces identical concurrent in-flight sync/retry/worker/replay actions to prevent duplicate
 *   submissions from rapid UI clicks.
 */
import { ApiError, type ApiResponse } from '@/types/api'
import type {
  CorrelationLinkRecord,
  CreateCorrelationLinkRequest,
  CreateExternalMasterMappingRequest,
  CreateSourceSystemRequest,
  DisputeCorrelationLinkRequest,
  EventProcessingOutcome,
  ExternalMasterMappingPatchRequest,
  ExternalMasterMappingRecord,
  IngestionBatchRecord,
  IngestionEventEnvelopeRequest,
  IngestionEventRecord,
  IntegrationsErrorKind,
  IntegrationsHealthResponse,
  ListBatchesParams,
  ListCorrelationLinksParams,
  ListEventsParams,
  ListMasterMappingsParams,
  ListQuarantineParams,
  ListUnifiedMappingsParams,
  NormalizedIntegrationsError,
  QuarantinedRecordDto,
  QuarantineReplayRequest,
  QuarantineReplayResponse,
  QuarantineResolveRequest,
  SourceSyncCheckpointRecord,
  SourceSystemRecord,
  SupplierMappingPatchRequest,
  SupplierMappingRecord,
  SyncFixtureRequest,
  SyncFixtureResponse,
  UnifiedMappingsResponse,
  UpdateSourceSystemRequest,
  VerifyCorrelationLinkRequest,
  WorkerProcessRequest,
  WorkerProcessResponse,
  ConnectionTestResult,
  ConnectorCatalogItem,
  CreateSourceConnectionRequest,
  DraftConnectionTestRequest,
  SourceConnectionRecord,
  UpdateSourceConnectionRequest,
} from '@/types/integrations'
import { apiRequest } from './apiClient'

export const INTEGRATIONS_BASE_PATH = '/integrations'

export const INTEGRATIONS_ENDPOINTS = {
  sources: `${INTEGRATIONS_BASE_PATH}/sources`,
  sourceDetail: (sourceId: string) =>
    `${INTEGRATIONS_BASE_PATH}/sources/${encodeURIComponent(sourceId)}`,
  sourceCheckpoints: (sourceId: string) =>
    `${INTEGRATIONS_BASE_PATH}/sources/${encodeURIComponent(sourceId)}/checkpoints`,
  syncFixtures: (sourceId: string) =>
    `${INTEGRATIONS_BASE_PATH}/sources/${encodeURIComponent(sourceId)}/sync-fixtures`,
  health: `${INTEGRATIONS_BASE_PATH}/health`,
  events: `${INTEGRATIONS_BASE_PATH}/events`,
  eventDetail: (eventId: string) =>
    `${INTEGRATIONS_BASE_PATH}/events/${encodeURIComponent(eventId)}`,
  retryEvent: (eventId: string) =>
    `${INTEGRATIONS_BASE_PATH}/events/${encodeURIComponent(eventId)}/retry`,
  workerProcess: `${INTEGRATIONS_BASE_PATH}/worker/process`,
  batches: `${INTEGRATIONS_BASE_PATH}/batches`,
  batchDetail: (batchId: string) =>
    `${INTEGRATIONS_BASE_PATH}/batches/${encodeURIComponent(batchId)}`,
  supplierMappings: `${INTEGRATIONS_BASE_PATH}/mappings`,
  supplierMappingDetail: (mappingId: string) =>
    `${INTEGRATIONS_BASE_PATH}/mappings/${encodeURIComponent(mappingId)}`,
  masterMappings: `${INTEGRATIONS_BASE_PATH}/master-mappings`,
  masterMappingDetail: (mappingId: string) =>
    `${INTEGRATIONS_BASE_PATH}/master-mappings/${encodeURIComponent(mappingId)}`,
  unifiedMappings: `${INTEGRATIONS_BASE_PATH}/mappings/unified`,
  quarantine: `${INTEGRATIONS_BASE_PATH}/quarantine`,
  quarantineDetail: (recordId: string) =>
    `${INTEGRATIONS_BASE_PATH}/quarantine/${encodeURIComponent(recordId)}`,
  resolveQuarantine: (recordId: string) =>
    `${INTEGRATIONS_BASE_PATH}/quarantine/${encodeURIComponent(recordId)}/resolve`,
  replayQuarantine: `${INTEGRATIONS_BASE_PATH}/quarantine/replay`,
  correlationLinks: `${INTEGRATIONS_BASE_PATH}/correlation-links`,
  correlationIntegrityCheck: `${INTEGRATIONS_BASE_PATH}/correlation-links/integrity-check`,
  verifyCorrelationLink: (linkId: string) =>
    `${INTEGRATIONS_BASE_PATH}/correlation-links/${encodeURIComponent(linkId)}/verify`,
  disputeCorrelationLink: (linkId: string) =>
    `${INTEGRATIONS_BASE_PATH}/correlation-links/${encodeURIComponent(linkId)}/dispute`,
  connectionsCatalog: `${INTEGRATIONS_BASE_PATH}/connections/catalog`,
  connections: `${INTEGRATIONS_BASE_PATH}/connections`,
  connectionDetail: (connectionId: string) =>
    `${INTEGRATIONS_BASE_PATH}/connections/${encodeURIComponent(connectionId)}`,
  connectionDeactivate: (connectionId: string) =>
    `${INTEGRATIONS_BASE_PATH}/connections/${encodeURIComponent(connectionId)}/deactivate`,
  connectionTest: (connectionId: string) =>
    `${INTEGRATIONS_BASE_PATH}/connections/${encodeURIComponent(connectionId)}/test`,
  connectionTestDraft: `${INTEGRATIONS_BASE_PATH}/connections/test-draft`,
} as const

export interface IntegrationRequestOptions {
  signal?: AbortSignal
  idempotencyKey?: string
  deduplicateInFlight?: boolean
}

const inFlightActions = new Map<string, Promise<ApiResponse<unknown>>>()

export function _clearInFlightIntegrationActions(): void {
  inFlightActions.clear()
}

function coalescePost<T>(
  key: string,
  endpoint: string,
  body?: unknown,
  options: IntegrationRequestOptions = {}
): Promise<ApiResponse<T>> {
  const { signal, idempotencyKey, deduplicateInFlight = true } = options
  if (deduplicateInFlight) {
    const existing = inFlightActions.get(key) as Promise<ApiResponse<T>> | undefined
    if (existing) return existing
  }
  const promise = apiRequest<T>(endpoint, {
    method: 'POST',
    body,
    signal,
    idempotencyKey,
  }).finally(() => {
    if (inFlightActions.get(key) === promise) {
      inFlightActions.delete(key)
    }
  })
  if (deduplicateInFlight) {
    inFlightActions.set(key, promise as Promise<ApiResponse<unknown>>)
  }
  return promise
}

function classifyError(status: number, code: string): IntegrationsErrorKind {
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

export function normalizeIntegrationsError(err: unknown): NormalizedIntegrationsError {
  if (err instanceof ApiError) {
    const kind = classifyError(err.status, err.code)
    let userMessage = err.message
    if (kind === 'UNAUTHENTICATED') {
      userMessage = 'Your session has expired or you are signed out. Please sign in again.'
    } else if (kind === 'FORBIDDEN') {
      userMessage = err.message || 'You do not have permission to perform this integration action.'
    } else if (kind === 'NOT_FOUND') {
      userMessage = err.message || 'The requested integration resource was not found.'
    } else if (kind === 'CONFLICT') {
      userMessage = err.message || 'Request conflicts with existing server state.'
    } else if (kind === 'VALIDATION_ERROR') {
      userMessage = err.message || 'Request payload failed validation.'
    } else if (kind === 'NETWORK_ERROR') {
      userMessage = err.message || 'Unable to reach the Integration Gateway backend.'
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
  const msg = err instanceof Error ? err.message : 'Unexpected Integration Gateway error.'
  return {
    kind: 'UNKNOWN',
    status: 0,
    code: 'UNKNOWN_ERROR',
    message: msg,
    userMessage: msg,
    endpoint: INTEGRATIONS_BASE_PATH,
  }
}

export const integrationsApi = {
  listSources(options?: IntegrationRequestOptions): Promise<ApiResponse<SourceSystemRecord[]>> {
    return apiRequest<SourceSystemRecord[]>(INTEGRATIONS_ENDPOINTS.sources, {
      method: 'GET',
      signal: options?.signal,
    })
  },

  createSource(
    payload: CreateSourceSystemRequest,
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<SourceSystemRecord>> {
    return coalescePost<SourceSystemRecord>(
      `create-source:${payload.systemCode.trim().toUpperCase()}`,
      INTEGRATIONS_ENDPOINTS.sources,
      payload,
      options
    )
  },

  updateSource(
    sourceId: string,
    payload: UpdateSourceSystemRequest,
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<SourceSystemRecord>> {
    return apiRequest<SourceSystemRecord>(INTEGRATIONS_ENDPOINTS.sourceDetail(sourceId), {
      method: 'PATCH',
      body: payload,
      signal: options?.signal,
    })
  },

  getHealth(options?: IntegrationRequestOptions): Promise<ApiResponse<IntegrationsHealthResponse>> {
    return apiRequest<IntegrationsHealthResponse>(INTEGRATIONS_ENDPOINTS.health, {
      method: 'GET',
      signal: options?.signal,
    })
  },

  ingestEvent(
    payload: IngestionEventEnvelopeRequest,
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<IngestionEventRecord>> {
    return coalescePost<IngestionEventRecord>(
      `ingest:${payload.sourceSystemId}:${payload.externalEventId}`,
      INTEGRATIONS_ENDPOINTS.events,
      payload,
      options
    )
  },

  listEvents(
    params?: ListEventsParams,
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<IngestionEventRecord[]>> {
    return apiRequest<IngestionEventRecord[]>(INTEGRATIONS_ENDPOINTS.events, {
      method: 'GET',
      query: {
        status: params?.status === 'ALL' ? undefined : params?.status,
        source_system_id: params?.sourceSystemId,
        trace_id: params?.traceId,
        limit: params?.limit,
      },
      signal: options?.signal,
    })
  },

  getEvent(
    eventId: string,
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<IngestionEventRecord>> {
    return apiRequest<IngestionEventRecord>(INTEGRATIONS_ENDPOINTS.eventDetail(eventId), {
      method: 'GET',
      signal: options?.signal,
    })
  },

  retryEvent(
    eventId: string,
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<EventProcessingOutcome>> {
    return coalescePost<EventProcessingOutcome>(
      `retry:${eventId}`,
      INTEGRATIONS_ENDPOINTS.retryEvent(eventId),
      undefined,
      options
    )
  },

  syncFixtures(
    sourceId: string,
    payload: SyncFixtureRequest = {},
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<SyncFixtureResponse>> {
    const scenario = payload.scenario ?? 'full_happy_path'
    return coalescePost<SyncFixtureResponse>(
      `sync:${sourceId}:${scenario}`,
      INTEGRATIONS_ENDPOINTS.syncFixtures(sourceId),
      {
        scenario,
        processImmediately: payload.processImmediately ?? true,
        maxEvents: payload.maxEvents ?? 50,
      },
      options
    )
  },

  processWorkerQueue(
    payload: WorkerProcessRequest = {},
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<WorkerProcessResponse>> {
    return coalescePost<WorkerProcessResponse>(
      'worker:process',
      INTEGRATIONS_ENDPOINTS.workerProcess,
      {
        maxEvents: payload.maxEvents ?? 25,
        leaseSeconds: payload.leaseSeconds ?? 60,
      },
      options
    )
  },

  listBatches(
    params?: ListBatchesParams,
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<IngestionBatchRecord[]>> {
    return apiRequest<IngestionBatchRecord[]>(INTEGRATIONS_ENDPOINTS.batches, {
      method: 'GET',
      query: {
        source_system_id: params?.sourceSystemId,
        limit: params?.limit,
      },
      signal: options?.signal,
    })
  },

  getBatch(
    batchId: string,
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<IngestionBatchRecord>> {
    return apiRequest<IngestionBatchRecord>(INTEGRATIONS_ENDPOINTS.batchDetail(batchId), {
      method: 'GET',
      signal: options?.signal,
    })
  },

  listCheckpoints(
    sourceId: string,
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<SourceSyncCheckpointRecord[]>> {
    return apiRequest<SourceSyncCheckpointRecord[]>(
      INTEGRATIONS_ENDPOINTS.sourceCheckpoints(sourceId),
      {
        method: 'GET',
        signal: options?.signal,
      }
    )
  },

  listMasterMappings(
    params?: ListMasterMappingsParams,
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<ExternalMasterMappingRecord[]>> {
    return apiRequest<ExternalMasterMappingRecord[]>(INTEGRATIONS_ENDPOINTS.masterMappings, {
      method: 'GET',
      query: {
        entity_type: params?.entityType === 'ALL' ? undefined : params?.entityType,
      },
      signal: options?.signal,
    })
  },

  createMasterMapping(
    payload: CreateExternalMasterMappingRequest,
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<ExternalMasterMappingRecord>> {
    return apiRequest<ExternalMasterMappingRecord>(INTEGRATIONS_ENDPOINTS.masterMappings, {
      method: 'POST',
      body: payload,
      signal: options?.signal,
      idempotencyKey: options?.idempotencyKey,
    })
  },

  patchMasterMapping(
    mappingId: string,
    payload: ExternalMasterMappingPatchRequest,
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<ExternalMasterMappingRecord>> {
    return apiRequest<ExternalMasterMappingRecord>(INTEGRATIONS_ENDPOINTS.masterMappingDetail(mappingId), {
      method: 'PATCH',
      body: payload,
      signal: options?.signal,
    })
  },

  listSupplierMappings(
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<SupplierMappingRecord[]>> {
    return apiRequest<SupplierMappingRecord[]>(INTEGRATIONS_ENDPOINTS.supplierMappings, {
      method: 'GET',
      signal: options?.signal,
    })
  },

  patchSupplierMapping(
    mappingId: string,
    payload: SupplierMappingPatchRequest,
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<SupplierMappingRecord>> {
    return apiRequest<SupplierMappingRecord>(INTEGRATIONS_ENDPOINTS.supplierMappingDetail(mappingId), {
      method: 'PATCH',
      body: payload,
      signal: options?.signal,
    })
  },

  listUnifiedMappings(
    params?: ListUnifiedMappingsParams,
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<UnifiedMappingsResponse>> {
    return apiRequest<UnifiedMappingsResponse>(INTEGRATIONS_ENDPOINTS.unifiedMappings, {
      method: 'GET',
      query: {
        entity_type: params?.entityType === 'ALL' ? undefined : params?.entityType,
        source_system_id: params?.sourceSystemId === 'ALL' ? undefined : params?.sourceSystemId,
        mapping_status: params?.mappingStatus === 'ALL' ? undefined : params?.mappingStatus,
        verified: params?.verified,
        supplier_id: params?.supplierId,
        limit: params?.limit,
        offset: params?.offset,
      },
      signal: options?.signal,
    })
  },

  listQuarantine(
    params?: ListQuarantineParams,
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<QuarantinedRecordDto[]>> {
    return apiRequest<QuarantinedRecordDto[]>(INTEGRATIONS_ENDPOINTS.quarantine, {
      method: 'GET',
      query: {
        status: params?.status === 'ALL' ? undefined : params?.status,
        source_system_id: params?.sourceSystemId,
        limit: params?.limit,
      },
      signal: options?.signal,
    })
  },

  getQuarantine(
    recordId: string,
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<QuarantinedRecordDto>> {
    return apiRequest<QuarantinedRecordDto>(INTEGRATIONS_ENDPOINTS.quarantineDetail(recordId), {
      method: 'GET',
      signal: options?.signal,
    })
  },

  resolveQuarantine(
    recordId: string,
    payload: QuarantineResolveRequest,
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<QuarantinedRecordDto>> {
    return apiRequest<QuarantinedRecordDto>(INTEGRATIONS_ENDPOINTS.resolveQuarantine(recordId), {
      method: 'POST',
      body: payload,
      signal: options?.signal,
      idempotencyKey: options?.idempotencyKey,
    })
  },

  replayQuarantine(
    payload: QuarantineReplayRequest = {},
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<QuarantineReplayResponse>> {
    const key = `replay:${(payload.recordIds ?? []).join(',')}`
    return coalescePost<QuarantineReplayResponse>(
      key,
      INTEGRATIONS_ENDPOINTS.replayQuarantine,
      payload,
      options
    )
  },

  listCorrelationLinks(
    params?: ListCorrelationLinksParams,
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<CorrelationLinkRecord[]>> {
    return apiRequest<CorrelationLinkRecord[]>(INTEGRATIONS_ENDPOINTS.correlationLinks, {
      method: 'GET',
      query: {
        anchor_po_id: params?.anchorPoId,
        anchor_contract_id: params?.anchorContractId,
        anchor_work_order_id: params?.anchorWorkOrderId,
        verification_status:
          params?.verificationStatus === 'ALL' ? undefined : params?.verificationStatus,
        limit: params?.limit,
      },
      signal: options?.signal,
    })
  },

  checkCorrelationIntegrity(
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<Record<string, unknown>>> {
    return apiRequest<Record<string, unknown>>(INTEGRATIONS_ENDPOINTS.correlationIntegrityCheck, {
      method: 'GET',
      signal: options?.signal,
    })
  },

  createCorrelationLink(
    payload: CreateCorrelationLinkRequest,
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<CorrelationLinkRecord>> {
    return apiRequest<CorrelationLinkRecord>(INTEGRATIONS_ENDPOINTS.correlationLinks, {
      method: 'POST',
      body: payload,
      signal: options?.signal,
      idempotencyKey: options?.idempotencyKey,
    })
  },

  verifyCorrelationLink(
    linkId: string,
    payload: VerifyCorrelationLinkRequest = {},
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<CorrelationLinkRecord>> {
    return apiRequest<CorrelationLinkRecord>(INTEGRATIONS_ENDPOINTS.verifyCorrelationLink(linkId), {
      method: 'POST',
      body: payload,
      signal: options?.signal,
      idempotencyKey: options?.idempotencyKey,
    })
  },

  disputeCorrelationLink(
    linkId: string,
    payload: DisputeCorrelationLinkRequest,
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<CorrelationLinkRecord>> {
    return apiRequest<CorrelationLinkRecord>(INTEGRATIONS_ENDPOINTS.disputeCorrelationLink(linkId), {
      method: 'POST',
      body: payload,
      signal: options?.signal,
      idempotencyKey: options?.idempotencyKey,
    })
  },

  // ── Phase 1, Task 3: UI-Driven Connection Management (No Ingestion) ────────
  listConnectorCatalog(
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<ConnectorCatalogItem[]>> {
    return apiRequest<ConnectorCatalogItem[]>(INTEGRATIONS_ENDPOINTS.connectionsCatalog, {
      method: 'GET',
      signal: options?.signal,
    })
  },

  listConnections(
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<SourceConnectionRecord[]>> {
    return apiRequest<SourceConnectionRecord[]>(INTEGRATIONS_ENDPOINTS.connections, {
      method: 'GET',
      signal: options?.signal,
    })
  },

  getConnection(
    connectionId: string,
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<SourceConnectionRecord>> {
    return apiRequest<SourceConnectionRecord>(INTEGRATIONS_ENDPOINTS.connectionDetail(connectionId), {
      method: 'GET',
      signal: options?.signal,
    })
  },

  createConnection(
    payload: CreateSourceConnectionRequest,
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<SourceConnectionRecord>> {
    return apiRequest<SourceConnectionRecord>(INTEGRATIONS_ENDPOINTS.connections, {
      method: 'POST',
      body: payload,
      signal: options?.signal,
    })
  },

  updateConnection(
    connectionId: string,
    payload: UpdateSourceConnectionRequest,
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<SourceConnectionRecord>> {
    return apiRequest<SourceConnectionRecord>(INTEGRATIONS_ENDPOINTS.connectionDetail(connectionId), {
      method: 'PATCH',
      body: payload,
      signal: options?.signal,
    })
  },

  deactivateConnection(
    connectionId: string,
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<SourceConnectionRecord>> {
    return apiRequest<SourceConnectionRecord>(
      INTEGRATIONS_ENDPOINTS.connectionDeactivate(connectionId),
      {
        method: 'POST',
        signal: options?.signal,
      }
    )
  },

  testConnection(
    connectionId: string,
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<ConnectionTestResult>> {
    return coalescePost<ConnectionTestResult>(
      `test-connection:${connectionId}`,
      INTEGRATIONS_ENDPOINTS.connectionTest(connectionId),
      undefined,
      options
    )
  },

  testDraftConnection(
    payload: DraftConnectionTestRequest,
    options?: IntegrationRequestOptions
  ): Promise<ApiResponse<ConnectionTestResult>> {
    return apiRequest<ConnectionTestResult>(INTEGRATIONS_ENDPOINTS.connectionTestDraft, {
      method: 'POST',
      body: payload,
      signal: options?.signal,
    })
  },
} as const
