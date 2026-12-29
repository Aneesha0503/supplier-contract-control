import { apiRequest } from '@/services/apiClient'

export interface ConnectorCapabilityDTO {
  connector_code: string
  display_name: string
  connector_kind: string
  connector_version: string
  supported_entity_types: string[]
  supported_file_formats: string[]
  supported_schema_versions: string[]
}

export interface IngestionJobDTO {
  job_id: string
  tenant_id: string
  connector_code: string
  entity_type: string
  mode: string
  state: string
  created_by_name: string
  created_at_utc: string
  updated_at_utc: string
  attempt_count: number
  max_retries: number
  records_retrieved: number
  records_normalized: number
  records_duplicate: number
  documents_processed: number
  validation_failures: number
  quarantined_files: number
  last_error_message?: string | null
}

export interface IngestionCheckpointDTO {
  connector_code: string
  entity_type: string
  last_cursor_token?: string | null
  last_successful_retrieval_utc?: string | null
  consecutive_failures: number
}

export const ingestionOrchestrationApi = {
  listCapabilities(signal?: AbortSignal) {
    return apiRequest<ConnectorCapabilityDTO[]>('/integrations/ingestion/capabilities', { signal })
  },
  listJobs(signal?: AbortSignal) {
    return apiRequest<IngestionJobDTO[]>('/integrations/ingestion/jobs', { signal })
  },
  listCheckpoints(signal?: AbortSignal) {
    return apiRequest<IngestionCheckpointDTO[]>('/integrations/ingestion/checkpoints', { signal })
  },
  createJob(payload: { connector_code: string; entity_type: string; mode?: string }) {
    return apiRequest<IngestionJobDTO>('/integrations/ingestion/jobs', {
      method: 'POST',
      body: { ...payload, mode: payload.mode ?? 'MANUAL_SYNC', queue_immediately: true },
    })
  },
  cancelJob(jobId: string) {
    return apiRequest<IngestionJobDTO>(
      `/integrations/ingestion/jobs/${encodeURIComponent(jobId)}/cancel`,
      { method: 'POST' }
    )
  },
  retryJob(jobId: string) {
    return apiRequest<IngestionJobDTO>(
      `/integrations/ingestion/jobs/${encodeURIComponent(jobId)}/retry`,
      { method: 'POST' }
    )
  },
}
