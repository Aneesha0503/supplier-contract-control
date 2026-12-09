import { computeTasksInboxSummary } from '@/domain/assuranceMetrics'
import { mockRepository } from '@/mocks/mockRepository'
import {
  apiRequest,
  getStoredBackendConnection,
  setStoredBackendConnection,
} from './apiClient'
import type { ApiResponse } from '@/types/api'
import type { InboxTaskItem, InboxTaskStatus } from '@/types/extensions'
import type { DocumentVersionRecord } from '@/types/completeness'
import type {
  ApprovalStatus,
  ApprovalWorkflowItem,
  AuditLogEntry,
  PlatformSettings,
  RepositoryDocument,
} from '@/types/governance'

export const governanceService = {
  async listDocuments(signal?: AbortSignal): Promise<ApiResponse<RepositoryDocument[]>> {
    return apiRequest<RepositoryDocument[]>('/documents', {
      method: 'GET',
      signal,
      mockHandler: () => mockRepository.getDocuments(),
    })
  },

  async getDocumentVersions(
    documentId: string,
    signal?: AbortSignal
  ): Promise<ApiResponse<DocumentVersionRecord[]>> {
    return apiRequest<DocumentVersionRecord[]>(`/documents/${documentId}/versions`, {
      method: 'GET',
      signal,
      mockHandler: () => mockRepository.getDocumentVersions(documentId),
    })
  },

  async listApprovals(signal?: AbortSignal): Promise<ApiResponse<ApprovalWorkflowItem[]>> {
    return apiRequest<ApprovalWorkflowItem[]>('/workflows/approvals', {
      method: 'GET',
      signal,
      mockHandler: () => mockRepository.getApprovals(),
    })
  },

  async decideApproval(
    id: string,
    status: ApprovalStatus,
    actorName = 'Catherine Alvarez'
  ): Promise<ApiResponse<ApprovalWorkflowItem>> {
    return apiRequest<ApprovalWorkflowItem>(`/workflows/approvals/${id}`, {
      method: 'PATCH',
      body: { status, actorName },
      mockHandler: () => mockRepository.updateApprovalStatus(id, status, actorName),
    })
  },

  async listAuditLogs(signal?: AbortSignal): Promise<ApiResponse<AuditLogEntry[]>> {
    return apiRequest<AuditLogEntry[]>('/audit-trail', {
      method: 'GET',
      signal,
      mockHandler: () => mockRepository.getAuditLogs(),
    })
  },

  async getSettings(signal?: AbortSignal): Promise<ApiResponse<PlatformSettings>> {
    const conn = getStoredBackendConnection()
    return apiRequest<PlatformSettings>('/settings', {
      method: 'GET',
      signal,
      mockHandler: () => ({
        ...mockRepository.getSettings(),
        apiBaseUrl: conn.apiBaseUrl,
        useMockData: conn.useMockData,
      }),
    })
  },

  async saveSettings(payload: PlatformSettings): Promise<ApiResponse<PlatformSettings>> {
    setStoredBackendConnection({
      apiBaseUrl: payload.apiBaseUrl,
      useMockData: payload.useMockData,
    })
    return apiRequest<PlatformSettings>('/settings', {
      method: 'PUT',
      body: payload,
      mockHandler: () => mockRepository.updateSettings(payload),
    })
  },

  async getTasksInbox(signal?: AbortSignal): Promise<
    ApiResponse<{
      approvals: ApprovalWorkflowItem[]
      tasks: InboxTaskItem[]
      summary: ReturnType<typeof computeTasksInboxSummary>
    }>
  > {
    return apiRequest('/workflows/inbox', {
      method: 'GET',
      signal,
      mockHandler: () => {
        const approvals = mockRepository.getApprovals()
        const tasks = mockRepository.getInboxTasks()
        return {
          approvals,
          tasks,
          summary: computeTasksInboxSummary(approvals, tasks),
        }
      },
    })
  },

  async updateInboxTaskStatus(
    taskId: string,
    status: InboxTaskStatus
  ): Promise<ApiResponse<InboxTaskItem>> {
    return apiRequest<InboxTaskItem>(`/workflows/tasks/${taskId}`, {
      method: 'PATCH',
      body: { status },
      mockHandler: () => mockRepository.updateInboxTaskStatus(taskId, status),
    })
  },
}
