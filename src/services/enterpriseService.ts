import { mockRepository } from '@/mocks/mockRepository'
import { apiRequest } from './apiClient'
import type { ApiResponse } from '@/types/api'
import type {
  ApprovalHistoryRecord,
  DelegationRecord,
  EnterpriseConnector,
  ExcelImportPayload,
  FieldMappingRule,
  IngestedEmailEvidence,
  MappingVersionEntry,
  QuarantinedRecord,
  TenantOrganization,
  UpdateConnectorConfigPayload,
} from '@/types/enterprise'
import type { DocumentIngestionJob } from '@/types/extensions'

export const enterpriseService = {
  async listEnterpriseConnectors(signal?: AbortSignal): Promise<
    ApiResponse<{
      connectors: EnterpriseConnector[]
      emails: IngestedEmailEvidence[]
    }>
  > {
    return apiRequest('/integrations/catalogue', {
      method: 'GET',
      signal,
      mockHandler: () => ({
        connectors: mockRepository.getEnterpriseConnectors(),
        emails: mockRepository.getIngestedEmails(),
      }),
    })
  },

  async updateConnectorConfig(
    payload: UpdateConnectorConfigPayload
  ): Promise<ApiResponse<EnterpriseConnector>> {
    return apiRequest<EnterpriseConnector>(`/integrations/catalogue/${payload.id}`, {
      method: 'PATCH',
      body: payload,
      mockHandler: () => mockRepository.updateEnterpriseConnector(payload),
    })
  },

  async reconnectConnector(id: string): Promise<ApiResponse<EnterpriseConnector>> {
    return apiRequest<EnterpriseConnector>(`/integrations/catalogue/${id}/reconnect`, {
      method: 'POST',
      mockHandler: () => mockRepository.reconnectEnterpriseConnector(id),
    })
  },

  async disconnectConnector(id: string): Promise<ApiResponse<EnterpriseConnector>> {
    return apiRequest<EnterpriseConnector>(`/integrations/catalogue/${id}/disconnect`, {
      method: 'POST',
      mockHandler: () => mockRepository.disconnectEnterpriseConnector(id),
    })
  },

  async routeEmailAttachmentToIngestion(emailId: string): Promise<ApiResponse<DocumentIngestionJob>> {
    return apiRequest<DocumentIngestionJob>(`/integrations/emails/${emailId}/ingest`, {
      method: 'POST',
      mockHandler: () => mockRepository.routeEmailToIngestion(emailId),
    })
  },

  async getDataMappingCenter(signal?: AbortSignal): Promise<
    ApiResponse<{
      fieldMappings: FieldMappingRule[]
      versions: MappingVersionEntry[]
      quarantined: QuarantinedRecord[]
    }>
  > {
    return apiRequest('/data-mapping/overview', {
      method: 'GET',
      signal,
      mockHandler: () => ({
        fieldMappings: mockRepository.getFieldMappings(),
        versions: mockRepository.getMappingVersions(),
        quarantined: mockRepository.getQuarantinedRecords(),
      }),
    })
  },

  async resolveQuarantinedRecord(
    id: string,
    action: 'map' | 'suppress' | 'reprocess',
    supplierId?: string
  ): Promise<ApiResponse<QuarantinedRecord>> {
    return apiRequest<QuarantinedRecord>(`/data-mapping/quarantine/${id}/resolve`, {
      method: 'POST',
      body: { action, supplierId },
      mockHandler: () => mockRepository.resolveQuarantinedRecord(id, action, supplierId),
    })
  },

  async importMappedExcel(payload: ExcelImportPayload): Promise<ApiResponse<DocumentIngestionJob>> {
    return apiRequest<DocumentIngestionJob>('/documents/excel-import', {
      method: 'POST',
      body: payload,
      mockHandler: () => mockRepository.importExcelWorkbook(payload),
    })
  },

  async getGovernanceDirectory(signal?: AbortSignal): Promise<
    ApiResponse<{
      organizations: TenantOrganization[]
      delegations: DelegationRecord[]
      approvalHistory: ApprovalHistoryRecord[]
    }>
  > {
    return apiRequest('/admin/organizations', {
      method: 'GET',
      signal,
      mockHandler: () => ({
        organizations: mockRepository.getOrganizations(),
        delegations: mockRepository.getDelegations(),
        approvalHistory: mockRepository.getApprovalHistory(),
      }),
    })
  },

  async addDelegation(
    payload: Omit<DelegationRecord, 'id' | 'status'>
  ): Promise<ApiResponse<DelegationRecord>> {
    return apiRequest<DelegationRecord>('/workflows/delegations', {
      method: 'POST',
      body: payload,
      mockHandler: () => mockRepository.addDelegation(payload),
    })
  },
}
