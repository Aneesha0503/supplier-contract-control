import type { computeIngestionQueueSummary } from '@/domain/assuranceMetrics'
import { apiRequest } from './apiClient'
import type { ApiResponse } from '@/types/api'
import type {
  DocumentIngestionJob,
  StageDocumentUploadPayload,
} from '@/types/extensions'

export interface IngestionQueueDto {
  jobs: DocumentIngestionJob[]
  summary: ReturnType<typeof computeIngestionQueueSummary>
}

export const ingestionService = {
  async listQueue(signal?: AbortSignal): Promise<ApiResponse<IngestionQueueDto>> {
    return apiRequest<IngestionQueueDto>('/documents/ingestion-queue', {
      method: 'GET',
      signal,
    })
  },

  async stageUpload(
    payload: StageDocumentUploadPayload
  ): Promise<ApiResponse<DocumentIngestionJob>> {
    return apiRequest<DocumentIngestionJob>('/documents/ingestion-queue', {
      method: 'POST',
      body: payload,
    })
  },

  async retryJob(jobId: string): Promise<ApiResponse<DocumentIngestionJob>> {
    return apiRequest<DocumentIngestionJob>(`/documents/ingestion-queue/${jobId}/retry`, {
      method: 'POST',
    })
  },

  async verifyField(
    jobId: string,
    fieldId: string,
    verified: boolean
  ): Promise<ApiResponse<DocumentIngestionJob>> {
    return apiRequest<DocumentIngestionJob>(
      `/documents/ingestion-queue/${jobId}/fields/${fieldId}`,
      {
        method: 'PATCH',
        body: { verified },
      }
    )
  },
}
