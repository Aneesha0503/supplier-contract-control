import type { computeTasksInboxSummary } from '@/domain/assuranceMetrics'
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
    })
  },

  async getDocumentVersions(
    documentId: string,
    signal?: AbortSignal
  ): Promise<ApiResponse<DocumentVersionRecord[]>> {
    return apiRequest<DocumentVersionRecord[]>(`/documents/${documentId}/versions`, {
      method: 'GET',
      signal,
    })
  },

  async registerDocument(payload: {
    documentCode: string
    fileName: string
    category: string
    supplierId: string
    contractId?: string | null
    plant?: string
    fileSizeKb?: number
    version?: string
    sha256Digest?: string | null
    storageKey?: string | null
  }): Promise<ApiResponse<RepositoryDocument>> {
    return apiRequest<RepositoryDocument>('/documents', {
      method: 'POST',
      body: payload,
    })
  },

  async listApprovals(signal?: AbortSignal): Promise<ApiResponse<ApprovalWorkflowItem[]>> {
    return apiRequest<ApprovalWorkflowItem[]>('/workflows/approvals', {
      method: 'GET',
      signal,
    })
  },

  async decideApproval(
    id: string,
    status: ApprovalStatus,
    actorName = ''
  ): Promise<ApiResponse<ApprovalWorkflowItem>> {
    return apiRequest<ApprovalWorkflowItem>(`/workflows/approvals/${id}`, {
      method: 'PATCH',
      body: { status, actorName },
    })
  },

  async listAuditLogs(signal?: AbortSignal): Promise<ApiResponse<AuditLogEntry[]>> {
    return apiRequest<AuditLogEntry[]>('/audit-trail', {
      method: 'GET',
      signal,
    })
  },

  async getSettings(signal?: AbortSignal): Promise<ApiResponse<PlatformSettings>> {
    const conn = getStoredBackendConnection()
    const res = await apiRequest<PlatformSettings>('/settings', {
      method: 'GET',
      signal,
    })
    return {
      ...res,
      data: {
        ...res.data,
        apiBaseUrl: conn.apiBaseUrl,
        useMockData: false,
      },
    }
  },

  async saveSettings(payload: PlatformSettings): Promise<ApiResponse<PlatformSettings>> {
    setStoredBackendConnection({
      apiBaseUrl: payload.apiBaseUrl,
      useMockData: false,
    })
    return apiRequest<PlatformSettings>('/settings', {
      method: 'PUT',
      body: { ...payload, useMockData: false },
    })
  },

  async getTasksInbox(signal?: AbortSignal): Promise<
    ApiResponse<{
      approvals: ApprovalWorkflowItem[]
      tasks: InboxTaskItem[]
      summary: ReturnType<typeof computeTasksInboxSummary>
    }>
  > {
    return apiRequest<{
      approvals: ApprovalWorkflowItem[]
      tasks: InboxTaskItem[]
      summary: ReturnType<typeof computeTasksInboxSummary>
    }>('/workflows/inbox', {
      method: 'GET',
      signal,
    })
  },

  async updateInboxTaskStatus(
    taskId: string,
    status: InboxTaskStatus
  ): Promise<ApiResponse<InboxTaskItem>> {
    return apiRequest<InboxTaskItem>(`/workflows/tasks/${taskId}`, {
      method: 'PATCH',
      body: { status },
    })
  },
}
