import { computeIngestionQueueSummary } from '@/domain/assuranceMetrics'
import { mockRepository } from '@/mocks/mockRepository'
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
      mockHandler: () => {
        const jobs = mockRepository.getIngestionJobs()
        return {
          jobs,
          summary: computeIngestionQueueSummary(jobs),
        }
      },
    })
  },

  async stageUpload(
    payload: StageDocumentUploadPayload
  ): Promise<ApiResponse<DocumentIngestionJob>> {
    return apiRequest<DocumentIngestionJob>('/documents/ingestion-queue', {
      method: 'POST',
      body: payload,
      mockHandler: () => mockRepository.stageDocumentUpload(payload),
    })
  },

  async retryJob(jobId: string): Promise<ApiResponse<DocumentIngestionJob>> {
    return apiRequest<DocumentIngestionJob>(`/documents/ingestion-queue/${jobId}/retry`, {
      method: 'POST',
      mockHandler: () => mockRepository.retryIngestionJob(jobId),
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
        mockHandler: () => mockRepository.verifyExtractedField(jobId, fieldId, verified),
      }
    )
  },
}
