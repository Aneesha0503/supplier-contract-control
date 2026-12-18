import { apiRequest } from './apiClient'
import { integrationsApi } from './integrationsApi'
import type { ExternalMasterMappingRecord } from '@/types/integrations'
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
  QuarantineIssueType,
  TenantOrganization,
  UpdateConnectorConfigPayload,
} from '@/types/enterprise'
import type { DocumentIngestionJob } from '@/types/extensions'

interface BackendSourceSystem {
  id: string
  systemCode: string
  name: string
  domainType: string
  vendorType: string
  integrationMode: string
  isSimulated: boolean
  connectionStatus: string
  syncSchedule: string | null
  lastSyncAt: string | null
  lastErrorCode: string | null
}

function mapIssueType(code: string): QuarantineIssueType {
  if (code.includes('SUPPLIER') || code.includes('IDENTITY')) return 'Unmatched Supplier'
  if (code.includes('CONFLICT') || code.includes('DUPLICATE')) return 'Duplicate Transaction'
  if (code.includes('CURRENCY') || code.includes('UOM')) return 'Conflicting Amount'
  return 'Missing Mandatory Field'
}

export const enterpriseService = {
  async listEnterpriseConnectors(signal?: AbortSignal): Promise<
    ApiResponse<{
      connectors: EnterpriseConnector[]
      emails: IngestedEmailEvidence[]
    }>
  > {
    const sourcesRes = await apiRequest<BackendSourceSystem[]>('/integrations/sources', {
      method: 'GET',
      signal,
    })
    const connectors: EnterpriseConnector[] = sourcesRes.data.map((s) => {
      const sim = Boolean(s.isSimulated)
      return {
        id: s.id,
        connectorCode: s.systemCode,
        providerName: s.name,
        category:
          s.domainType === 'ERP'
            ? 'ERP'
            : s.domainType === 'EMAIL'
              ? 'Email'
              : s.domainType === 'DMS' || s.domainType === 'CLM'
                ? 'Cloud Storage'
                : 'Procurement & Operations',
        domain: s.domainType,
        isSimulated: sim,
        status:
          s.connectionStatus === 'CONNECTED'
            ? sim
              ? 'Simulated — Connected'
              : 'Connected'
            : s.connectionStatus === 'CREDENTIAL_EXPIRED'
              ? 'Simulated — Credential Expired'
              : s.connectionStatus === 'DEGRADED'
                ? 'Simulated — Degraded'
                : 'Disconnected',
        authMethod:
          s.integrationMode === 'WEBHOOK' ? 'API Key + HMAC Signature' : 'OAuth 2.0 Client Credentials',
        permissionScope: `${s.domainType} Read-Only`,
        endpointUrl: s.systemCode,
        syncMode: s.integrationMode === 'WEBHOOK' ? 'Event Webhook + Incremental' : 'Scheduled Pull',
        syncSchedule: s.syncSchedule ?? 'On Demand',
        lastSyncAt: s.lastSyncAt,
        credentialExpiresAt: null,
        recordsSyncedLastRun: 0,
        selectedPlants: [],
        selectedSupplierCount: 0,
        dataEntities: [s.domainType],
        lastError: s.lastErrorCode ?? undefined,
      }
    })
    return {
      data: {
        connectors,
        emails: [],
      },
      meta: sourcesRes.meta,
    }
  },

  async updateConnectorConfig(
    payload: UpdateConnectorConfigPayload
  ): Promise<ApiResponse<EnterpriseConnector>> {
    return apiRequest<EnterpriseConnector>(`/integrations/sources/${payload.id}`, {
      method: 'PATCH',
      body: {
        syncSchedule: payload.syncSchedule,
      },
    })
  },

  async reconnectConnector(id: string): Promise<ApiResponse<EnterpriseConnector>> {
    return apiRequest<EnterpriseConnector>(`/integrations/sources/${id}`, {
      method: 'PATCH',
      body: { connectionStatus: 'CONNECTED', lastErrorCode: null },
    })
  },

  async disconnectConnector(id: string): Promise<ApiResponse<EnterpriseConnector>> {
    return apiRequest<EnterpriseConnector>(`/integrations/sources/${id}`, {
      method: 'PATCH',
      body: { connectionStatus: 'DISCONNECTED' },
    })
  },

  async routeEmailAttachmentToIngestion(emailId: string): Promise<ApiResponse<DocumentIngestionJob>> {
    return apiRequest<DocumentIngestionJob>(`/integrations/emails/${emailId}/ingest`, {
      method: 'POST',
    })
  },

  async getDataMappingCenter(signal?: AbortSignal): Promise<
    ApiResponse<{
      fieldMappings: FieldMappingRule[]
      versions: MappingVersionEntry[]
      quarantined: QuarantinedRecord[]
      masterMappings: ExternalMasterMappingRecord[]
    }>
  > {
    const [qRes, mRes] = await Promise.all([
      integrationsApi.listQuarantine({}, { signal }),
      integrationsApi.listMasterMappings({}, { signal }),
    ])
    const quarantined: QuarantinedRecord[] = qRes.data.map((q) => ({
      id: q.id,
      quarantineCode: q.quarantineReasonCode,
      sourceSystem: q.sourceSystemId,
      externalRef: q.externalRecordId,
      entityType:
        q.sourceEntityType === 'PURCHASE_ORDER'
          ? 'Purchase Order'
          : q.sourceEntityType === 'GOODS_RECEIPT'
            ? 'Goods Receipt'
            : (q.sourceEntityType as QuarantinedRecord['entityType']),
      issueType: mapIssueType(q.quarantineReasonCode),
      rawSupplierName: '',
      rawExternalVendorId: q.externalRecordId,
      plant: 'Global',
      amountUsd: 0,
      detectedAt: q.createdAt,
      details: q.reasonDetail,
      status:
        q.resolutionStatus === 'REPROCESSED'
          ? 'Reprocessed'
          : q.resolutionStatus === 'SUPPRESSED'
            ? 'Suppressed Duplicate'
            : q.resolutionStatus === 'MAPPED_PENDING_REPLAY'
              ? 'Resolved — Mapped'
              : 'Quarantined',
    }))
    return {
      data: {
        fieldMappings: [],
        versions: [],
        quarantined,
        masterMappings: mRes.data,
      },
      meta: qRes.meta,
    }
  },

  async resolveQuarantinedRecord(
    id: string,
    action: 'map' | 'suppress' | 'reprocess',
    supplierId?: string
  ): Promise<ApiResponse<QuarantinedRecord>> {
    if (action === 'reprocess') {
      return apiRequest<QuarantinedRecord>('/integrations/quarantine/replay', {
        method: 'POST',
        body: { recordIds: [id], maxRecords: 1 },
      })
    }
    return apiRequest<QuarantinedRecord>(`/integrations/quarantine/${id}/resolve`, {
      method: 'POST',
      body: {
        action: action === 'suppress' ? 'SUPPRESS' : 'MAP_PENDING_REPLAY',
        resolvedSupplierId: supplierId || null,
        resolutionNote: `Resolved via UI (${action})`,
      },
    })
  },

  async importMappedExcel(payload: ExcelImportPayload): Promise<ApiResponse<DocumentIngestionJob>> {
    return apiRequest<DocumentIngestionJob>('/documents/excel-import', {
      method: 'POST',
      body: payload,
    })
  },

  async getGovernanceDirectory(signal?: AbortSignal): Promise<
    ApiResponse<{
      organizations: TenantOrganization[]
      delegations: DelegationRecord[]
      approvalHistory: ApprovalHistoryRecord[]
    }>
  > {
    const res = await apiRequest<
      Array<
        Partial<TenantOrganization> & {
          id: string
          code: string
          name: string
          defaultCurrency: string
          defaultTimezone: string
          retentionYears: number
          legalEntities?: TenantOrganization['legalEntities']
        }
      >
    >('/admin/organizations', {
      method: 'GET',
      signal,
    })
    const rawOrgs = Array.isArray(res.data) ? res.data : []
    const organizations: TenantOrganization[] = rawOrgs.map((org) => ({
      id: org.id,
      code: org.code,
      name: org.name,
      industry: org.industry ?? 'Manufacturing Enterprise',
      headquarters: org.headquarters ?? org.legalEntities?.[0]?.country ?? 'Multi-Site Operations',
      defaultCurrency: org.defaultCurrency,
      defaultTimezone: org.defaultTimezone,
      retentionYears: org.retentionYears,
      legalEntities: org.legalEntities ?? [],
    }))
    return {
      data: {
        organizations,
        delegations: [],
        approvalHistory: [],
      },
      meta: res.meta,
    }
  },

  async addDelegation(
    payload: Omit<DelegationRecord, 'id' | 'status'>
  ): Promise<ApiResponse<DelegationRecord>> {
    return apiRequest<DelegationRecord>('/workflows/delegations', {
      method: 'POST',
      body: payload,
    })
  },
}
